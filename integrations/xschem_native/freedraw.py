#!/usr/bin/env python3
"""Free drawing through real Xschem, checked from outside Xschem's direct ROOM reader.

Every session is a new Xschem process (close and reopen). After each saved session:
  export  the room_to_xschem converter writes the cell as .sch; its netlist must equal the
          editor's netlist right before save (anonymous net names aside)
  names   ROOM net names group wire endpoints and connected pins (pins sharing a point, or on a
          wire) exactly like Xschem's resolved nets (a reader that merges ROOM nets by name sees
          Xschem's connectivity)
Cases add their own checks on the decoded objects (room_probe objects) and on refusals.
Fixtures: fixtures/star.sch (R1's top pin has three wires: to a VDD label, to R3, to R2; R1 and
R2 bottoms share an unlabelled net; R3 goes to a GND label), fixtures/two_rails.sch,
fixtures/supplies.sch (vdd.sym and two gnd.sym), fixtures/launcher_tb.sch (launcher.sym),
fixtures/crossing_pin.sch (R9's pin where two wires cross), fixtures/pin_on_pin.sch (pins and supply
labels touching without wires), cmos_inv. Fixtures are converted with Xschem's library path.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from structural import run

SAVE = '''
xschem netlist $::env(BEFORE)
xschem save
if {[info exists ::room_native_error]} { error $::room_native_error }
if {[xschem get modified]} { error "still modified after save" }
'''
WRAPPER = '''if {[catch {
if {[info exists ::room_native_error]} { error $::room_native_error }
%s
} message]} {
  puts stderr "ERR $message"
  exit 1
}
exit 0
'''
# Xschem's resolved net name at both ends of every wire. wire_coord skips index 0, so wire 0
# is read back from the clipboard file written by copy.
INSPECT = '''xschem netlist $::env(BEFORE)
if {[xschem get wires]} {
  xschem select wire 0
  xschem copy
  set f [open $::USER_CONF_DIR/.clipboard.sch]
  foreach line [split [read $f] \\n] { if {[string match "N *" $line]} { puts "W [lrange $line 1 4] [xschem getprop wire 0 lab]" } }
  close $f
}
for {set i 1} {$i < [xschem get wires]} {incr i} { puts "W [xschem wire_coord $i] [xschem getprop wire $i lab]" }
for {set i 0} {$i < [xschem get instances]} {incr i} {
  foreach {pin net} [lrange [xschem instance_nodemap $i] 1 end] { puts "P [lrange [xschem instance_pin_coord $i name $pin] 1 2] $i $net" }
}
'''
CONCURRENT_A = '''xschem setprop instance R1 value 111
close [open $::env(WORK)/a-ready w]
while {![file exists $::env(WORK)/b-saved]} { after 100 }
if {![catch {xschem save}]} { error "stale save accepted" }
if {![xschem get modified]} { error "editor lost its edit" }
puts REFUSED
'''


def require(value, message):
    if not value:
        raise RuntimeError(message)


def touches(wire, point):
    """Xschem's touch rule: the point lies on the segment, ends included."""
    x1, y1, x2, y2 = wire
    x, y = point
    return ((x2 - x1) * (y - y1) == (y2 - y1) * (x - x1) and min(x1, x2) <= x <= max(x1, x2)
            and min(y1, y2) <= y <= max(y1, y2))


def canonical(path):
    """Device lines sorted by name; anonymous nets renamed by first use."""
    names, out = {}, []
    lines = sorted((l for l in Path(path).read_text().splitlines() if l[:1].isalpha()), key=lambda l: l.split()[0])
    for line in lines:
        out.append(' '.join(names.setdefault(t, f'ANON{len(names)}') if re.fullmatch(r'net\d+', t) else t
                            for t in line.split()))
    return out


class Doc:
    """One .room document edited by successive Xschem processes."""

    def __init__(self, ctx, name, fixture):
        self.ctx, self.dir = ctx, ctx.work / re.sub(r'\W+', '-', name).strip('-')
        (self.dir / 'tmp').mkdir(parents=True)
        self.env = dict(ctx.env, HOME=str(self.dir), TMPDIR=str(self.dir / 'tmp'), WORK=str(self.dir))
        self.path = self.dir / 'doc.room'
        ctx.probe('make', ctx.sources[fixture], self.path)
        self.cell = 'cmos_inv' if fixture == 'cmos' else ctx.sources[fixture].stem
        self.sessions = 0
        self.export_status = 0
        self.export_diagnostics = []
        self.export_warnings = None

    def xschem(self, body, check=True):
        self.sessions += 1
        script = self.dir / f's{self.sessions}.tcl'
        script.write_text(WRAPPER % body)
        before = self.dir / f's{self.sessions}.spice'
        status, out = run(self.ctx.xschem + ['--script', script, self.path], dict(self.env, BEFORE=str(before)),
                          self.dir, check=False)
        (self.dir / f's{self.sessions}.log').write_text(out)
        if check:
            require(status == 0, 'Xschem: ' + ' '.join(l for l in out.splitlines() if 'ERR' in l)[:400])
        return status, out, before

    def save(self, edit):
        """Edit, netlist, save in one process, then run the export and names checks."""
        _, _, before = self.xschem(edit + SAVE)
        self.consistent(before)

    def object_records(self):
        out = run([self.ctx.probe_bin, 'objects', self.path], self.env, self.dir)
        return [json.loads(line) for line in out.splitlines()]

    def objects(self):
        records = self.object_records()
        objects = {tuple(r['record'].split()[:2]): r['record'] for r in records}
        require(len(objects) == len(records), 'Duplicate ROOM object ids')
        return objects

    def symbols(self):
        records = [r for r in self.object_records() if r['record'].startswith('instance ')]
        require(all(r['symbol'].endswith('.sym') for r in records), 'Missing external symbol property')
        return sorted(r['symbol'] for r in records)

    def nets(self):
        out = run([self.ctx.probe_bin, 'nets', self.path], self.env, self.dir)
        return [(l.split()[2], {tuple(map(int, p.split(','))) for p in l.split()[4:]}) for l in out.splitlines()]

    def consistent(self, before):
        exported = self.dir / f's{self.sessions}-export.sch'
        run([self.ctx.room / 'bin/room_to_xschem', self.path, self.cell, exported], self.env, self.dir)
        out_dir = self.dir / f's{self.sessions}-export'
        out_dir.mkdir()
        # statusmsg() writes ERC messages to infowindow_text, not stderr with a display.
        # --script runs after CLI netlisting; -q retains Xschem's own exit code.
        capture = out_dir / 'capture-erc.tcl'
        capture.write_text('set f [open $::env(ERC_LOG) w]\n'
                           'puts $f [xschem get infowindow_text]\nclose $f\n')
        erc_log = out_dir / 'erc.log'
        status, output = run(self.ctx.xschem + ['-n', '-s', '-q', '-o', out_dir,
                                               '--script', capture, exported],
                             dict(self.env, ERC_LOG=str(erc_log)), self.dir, check=False)
        (out_dir / 'native.log').write_text(output)
        erc = erc_log.read_text()
        diagnostics = [line for line in erc.splitlines() if line.startswith('Error:')]
        require(status == self.export_status
                and diagnostics == self.export_diagnostics,
                f'Unexpected export exit/diagnostics: {status}, {diagnostics}')
        if self.export_warnings is not None:
            warnings = [line for line in erc.splitlines() if line.startswith('Warning:')]
            require(warnings == self.export_warnings, f'Unexpected export warnings: {warnings}')
        require(canonical(out_dir / exported.with_suffix('.spice').name) == canonical(before),
                f'converter export netlist differs from the editor netlist ({out_dir})')
        _, out, _ = self.xschem(INSPECT)
        xschem_net, wires, pins = {}, [], []
        for line in out.splitlines():
            if line.startswith('W '):
                x1, y1, x2, y2, label = (line.split() + [''])[1:6]
                wires.append(tuple(int(float(v)) for v in (x1, y1, x2, y2)))
                for point in ((x1, y1), (x2, y2)):
                    xschem_net.setdefault(tuple(int(float(v)) for v in point), set()).add(label)
            elif line.startswith('P '):
                x, y, instance, node = (line.split() + [''])[1:5]
                if node not in ('', '{}'):
                    pins.append(((int(float(x)), int(float(y))), instance, node))
        room_points = {point for _, points in self.nets() for point in points}
        # A pin is connected when a pin of another instance shares its point or a wire touches it
        # (netlist.c). A pin on a wire's middle that a converted file lacks joins on the first save
        # touching that net.
        at = {}
        for point, instance, node in pins:
            at.setdefault(point, []).append((instance, node))
        for point, found in at.items():
            on_wire = any(touches(w, point) for w in wires)
            on_end = any(point in (w[:2], w[2:]) for w in wires)
            meeting = len({instance for instance, _ in found}) > 1 and not on_wire
            if meeting or on_end or (on_wire and point in room_points):
                xschem_net.setdefault(point, set()).update(node for _, node in found)
        room_net = {}
        for name, points in self.nets():
            for point in points:
                room_net.setdefault(point, set()).add(name)
        pairs = {}
        for point, labels in xschem_net.items():
            require(point in room_net, f'connected point {point} of Xschem net {labels} is in no ROOM net')
            for label in labels:
                for name in room_net[point]:
                    pairs.setdefault(('Xschem net', label), set()).add(name)
                    pairs.setdefault(('ROOM net', name), set()).add(label)
        split = {k: v for k, v in pairs.items() if len(v) > 1}
        require(not split, 'ROOM net names do not group wires like Xschem: ' +
                '; '.join(f'{kind} {name} <-> {sorted(v)}' for (kind, name), v in split.items()))


def case_create(doc):
    """Use the public Save As menu action; only the filename dialog is automated."""
    created = doc.dir / 'created.schematic.room'
    doc.env.update(CREATED=str(created), INTEGRATION=str(Path(__file__).resolve().parents[1] / 'room.tcl'),
                   ROOM_TCL=str(doc.ctx.room_tcl))
    doc.xschem('''
xschem clear force schematic
source $::env(INTEGRATION)
load $::env(ROOM_TCL) Core
rename tk_getSaveFile original_tk_getSaveFile
proc tk_getSaveFile {args} {return $::env(CREATED)}
rename tk_messageBox original_tk_messageBox
proc tk_messageBox {args} {error "unexpected dialog: $args"}
xschem instance res.sym 0 0 0 0 {name=R1 value=1k}
xschem instance vdd.sym 0 -30 0 0 {name=l1 lab=VDD}
xschem instance gnd.sym 0 30 0 0 {name=l2 lab=GND}
room_file_saveas
if {![file exists $::env(CREATED)]} {error "creation wrote no ROOM file"}
''')
    doc.path = created
    doc.cell = 'created'
    doc.save('xschem setprop instance R1 value 6.8k')
    doc.xschem('if {[xschem getprop instance R1 value] ne "6.8k"} {error "created value lost"}')
    nets = doc.nets()
    require(len(nets) == 2 and dict(nets) == {'VDD': {(0, -30)}, 'GND': {(0, 30)}},
            f'Created terminal connectivity: {nets}')
    objects = list(doc.objects().values())
    require(len([l for l in objects if l.startswith('instance ')]) == 3, 'Created instance count')
    require(sum('{name=R1}' in l and '{value=6.8k}' in l for l in objects) == 1, 'Created ROOM value')


def exact_supplies(doc):
    """Fixed fixture oracle, independent of the editor and converter's netlist."""
    expected = {'VDD': {(0, -100), (0, -30), (200, -30)},
                'GND': {(0, 30), (0, 100), (200, 30), (200, 100)}}
    nets = doc.nets()
    combined = {}
    for name, points in nets:
        existing = combined.setdefault(name, set())
        require(not existing.intersection(points), f'Duplicate terminal across {name} records: {nets}')
        existing.update(points)
    require(combined == expected, f'Exact terminal connectivity: {nets}')
    objects = list(doc.objects().values())
    require(len([l for l in objects if l.startswith('instance ')]) == 5, f'Unexpected instances: {objects}')
    require(sum('{name=R1}' in l and '{value=4.7k}' in l for l in objects) == 1,
            'ROOM did not store exactly one R1 with the edited value')


def semantic_objects(objects):
    """Ignore only redundant wire provenance added when Xschem reconstructs undo."""
    result = {}
    for key, line in objects.items():
        wire = re.fullmatch(r'(shape \d+ -?\d+,-?\d+ -?\d+,-?\d+ \{lab=([^{}]*)\})'
                            r' \{xschem.native.attributes=lab=\2\} \{xschem.native.layer=0\}', line)
        if wire:
            line = wire.group(1)
        result[key] = line
    return result


def case_lifecycle(doc):
    doc.save('xschem setprop instance R1 value 4.7k')
    exact_supplies(doc)
    doc.xschem('if {[xschem getprop instance R1 value] ne "4.7k"} {error "reopened value"}')
    baseline = doc.objects()
    # Each deletion is one undo unit. Save both the deletion and its undo in the same editor.
    for edit in ('xschem select wire 0', 'xschem select instance R1'):
        doc.save(edit + '\nxschem delete')
        require(len(doc.objects()) == len(baseline) - 1, 'Deletion left residue or removed extra objects')
        # Undo must occur in the editor that deleted, so restore the fixture for the next session.
        # A separate run below checks undo across a save, then a new-process reopen.
        doc.ctx.probe('make', doc.ctx.sources['supplies'], doc.path)
        doc.save('xschem setprop instance R1 value 4.7k')
        baseline = doc.objects()
        doc.save(edit + '\nxschem delete' + SAVE + 'xschem undo\n')
        require(semantic_objects(doc.objects()) == semantic_objects(baseline), 'Undo across save changed ids, values or left residue')
        exact_supplies(doc)


def case_refusal_recovery(doc):
    original = doc.path.read_bytes()
    # Pause in the SAME editor so Python can compare the file before allowing correction.
    script = doc.dir / 'recover.tcl'
    script.write_text(WRAPPER % (R9_GND + '''
xschem setprop instance R1 value 4.7k
xschem instance vdd.sym 600 30 0 0 {name=l8 lab=VDD}
if {![catch {xschem save} why]} {error "short accepted"}
if {![xschem get modified] || [xschem getprop instance R1 value] ne "4.7k"} {error "edit lost"}
if {![string match "*short*" $why]} {error "wrong refusal: $why"}
close [open $::env(WORK)/refused w]
set deadline [expr {[clock milliseconds] + 30000}]
while {![file exists $::env(WORK)/correct]} {
    if {[clock milliseconds] > $deadline} {error "correction timed out"}
    after 50
}
xschem select instance l8
xschem delete
''' + SAVE))
    process = subprocess.Popen([str(a) for a in doc.ctx.xschem + ['--script', script, doc.path]],
                               env=dict(doc.env, BEFORE=str(doc.dir / 'recovered.spice')),
                               cwd=doc.dir, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        deadline = time.monotonic() + 60
        while not (doc.dir / 'refused').exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(.05)
        require((doc.dir / 'refused').exists(), 'Editor did not report refusal')
        require(doc.path.read_bytes() == original, 'Refused short changed file bytes')
        (doc.dir / 'correct').touch()
        output, _ = process.communicate(timeout=60)
        (doc.dir / 'recover.log').write_text(output)
        require(process.returncode == 0, 'Correction failed: ' + output[-1500:])
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()
    doc.xschem('if {[xschem getprop instance R1 value] ne "4.7k"} {error "recovered edit lost"}')
    require(room_nets_at(doc, (600, 30)) == ['GND'], f'Recovered connectivity: {doc.nets()}')
    require(not room_nets_at(doc, (600, -30)), 'Open pin acquired a net')
    require(sum('{name=R9}' in l for l in doc.objects().values()) == 1, 'R9 duplicated or lost')
    require(not any('{name=l8}' in l for l in doc.objects().values()), 'Shorting label remains')


def case_move_stretch(doc):
    old = doc.objects()
    doc.save('xschem select instance R1\nxschem move_objects 40 0 stretch')
    moved = [k for k in old if old[k] != doc.objects().get(k)]
    require(len(moved) == 5, f'expected R1 and its 4 wires to change, got {moved}')


def case_detach(doc):
    old = doc.objects()
    _, _, before = doc.xschem('xschem select instance R1\nxschem move_objects 0 40' + SAVE)
    doc.consistent(before)
    moved = [k for k in old if old[k] != doc.objects().get(k)]
    require(moved == [k for k in old if '{name=R1}' in old[k]], f'expected only R1 to move, wires to stay; got {moved}')
    _, _, reopened = doc.xschem('xschem netlist $::env(BEFORE)')
    require(canonical(reopened) == canonical(before), 'netlist after reopen differs from the netlist before save')


def case_rotate(doc):
    doc.save('xschem move_instance R2 - - 1 0')


def case_copy_group(doc):
    old = doc.objects()
    doc.save('xschem select_inside -10 -110 210 110\nxschem copy\nxschem unselect_all\nxschem paste 0 400')
    added = sorted(re.search(r'\{name=(\w+)\}', l).group(1)[0] for k, l in doc.objects().items() if k not in old and k[0] == 'instance')
    require(added == ['R', 'R', 'l'], f'expected copies of R1, R2 and the VDD label, got {added}')


def case_delete_wired(doc):
    old = doc.objects()
    doc.save('xschem select instance R1\nxschem delete')
    gone = [l for k, l in old.items() if k not in doc.objects()]
    require(len(gone) == 1 and '{name=R1}' in gone[0], f'expected only R1 removed, got {gone}')


def case_tee(doc):
    doc.save('''xschem wire 100 100 100 200
xschem instance res.sym 100 230 0 0 {name=R4 value=4k}
xschem wire 100 260 100 300
xschem instance lab_pin.sym 100 300 0 0 {name=l5 sig_type=std_logic lab=GND}''')


def case_id_reuse(doc):
    doc.save('xschem instance res.sym 600 -230 1 0 {name=R7 value=1}')
    r7 = next(k for k, l in doc.objects().items() if '{name=R7}' in l)
    doc.save('xschem select instance R7\nxschem delete')
    doc.save('xschem instance capa.sym 700 -230 0 0 {name=C7 value=1p}')
    require(r7 not in doc.objects(), f'deleted R7 id {r7[1]} now belongs to {doc.objects().get(r7)}')


def only_r1_changes(doc, edit):
    old = doc.objects()
    doc.save(edit)
    require(doc.objects().keys() == old.keys(), 'Value edit added or removed object ids')
    changed = [f'{old[k]} -> {doc.objects().get(k)}' for k in old if '{name=R1}' not in old[k] and old[k] != doc.objects().get(k)]
    require(not changed, 'records nobody edited changed: ' + '; '.join(changed))


def case_untouched(doc):
    only_r1_changes(doc, 'xschem setprop instance R1 value 4.7k')


def case_disk_undo(doc):
    # An arc radius another tool wrote with 17 digits: Xschem's %.16g undo files would round it.
    doc.ctx.probe('setshape', doc.path, 'arc.radius', '14142.135623730952')
    only_r1_changes(doc, 'xschem undo_type disk\nxschem setprop instance R1 value 720\n'
                         'xschem move_instance R1 999 - - -\nxschem undo')


def case_gnd(doc):
    doc.save('xschem instance gnd.sym 480 -100 0 0 {name=l10 lab=GND}\nxschem wire 480 -100 480 -150')


def case_supplies(doc):
    doc.save('xschem setprop instance R1 value 2k')
    symbols = doc.symbols()
    require(symbols == ['capa.sym', 'gnd.sym', 'gnd.sym', 'res.sym', 'vdd.sym'], f'symbols changed: {symbols}')


def case_concurrent(doc):
    script = doc.dir / 'a.tcl'
    script.write_text(WRAPPER % CONCURRENT_A)
    a = subprocess.Popen([str(x) for x in doc.ctx.xschem + ['--script', script, doc.path]], env=doc.env, cwd=doc.dir,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for _ in range(300):
        if (doc.dir / 'a-ready').exists():
            break
        time.sleep(0.1)
    require((doc.dir / 'a-ready').exists(), 'first editor did not start')
    doc.save('xschem setprop instance M2 model pfoo')
    (doc.dir / 'b-saved').write_text('')
    out, _ = a.communicate(timeout=120)
    require(a.returncode == 0 and 'REFUSED' in out, 'first editor: ' + out[-300:])
    objects = '\n'.join(doc.objects().values())
    require('{model=pfoo}' in objects and '{value=111}' not in objects, 'saved file does not hold exactly the second save')


def case_role_conflict(doc):
    doc.ctx.probe('settype', doc.path, 'VDD', 'power')
    doc.ctx.probe('settype', doc.path, 'OUT', 'ground')
    _, out, before = doc.xschem('''xschem wire -200 -100 -200 100
if {![catch {xschem save} d]} { error "joining power and ground was saved" }
puts "REFUSED $d"
xschem undo
''' + SAVE)
    require('REFUSED' in out, 'no refusal')
    doc.consistent(before)
    types = run([doc.ctx.probe_bin, 'nets', doc.path], doc.env, doc.dir)
    require(re.search(r' VDD power ', types) and re.search(r' OUT ground ', types), 'signal types lost after recovery:\n' + types)


def case_launcher(doc):
    # Xschem's stock launcher.sym (in about a third of real testbenches) must open like gnd.sym.
    doc.save('xschem setprop instance R1 value 2k')
    symbols = doc.symbols()
    require(symbols == ['gnd.sym', 'launcher.sym', 'res.sym', 'vdd.sym'], f'symbols changed: {symbols}')


def case_pin_on_wire(doc):
    # Xschem connects a pin that lands on the middle of a wire; ROOM must hold that connection.
    doc.save('xschem wire 0 -60 300 -60\nxschem instance res.sym 150 -30 0 0 {name=R9 value=9k}\n'
             'xschem wire 150 0 150 40\nxschem instance gnd.sym 150 40 0 0 {name=l9 lab=GND}')
    vdd = [points for name, points in doc.nets() if name == 'VDD']
    require(any((150, -60) in points for points in vdd), f'R9 pin (150, -60) is in no VDD net: {doc.nets()}')


def case_pin_on_crossing(doc):
    doc.export_status = 10
    doc.export_diagnostics = ['Error: net to named instance pin shorted: #net2 - #net1']
    doc.export_warnings = ['Warning: open net: #net2']
    # R9's top pin lies where two wires cross. Xschem gives the pin one wire's net and keeps the other
    # wire (to RB) apart; ROOM must not join them. consistent() compares ROOM nets with Xschem's names.
    doc.save('xschem setprop instance RA value 3k')


def case_other_tool_term(doc):
    # Another tool connected to the middle of Xschem's VDD wire (no Xschem pin there). A save that
    # touches no wire must leave that net as it was.
    doc.ctx.probe('addterm', doc.path, 'VDD', '0,-60')
    before = doc.nets()
    doc.save('xschem setprop instance C1 value 2p')
    require(doc.nets() == before, f'nets changed by an edit that touched no wire:\n{before}\n{doc.nets()}')


def room_nets_at(doc, point):
    return sorted(name for name, points in doc.nets() if point in points)


def case_review_crossing_label_order(doc):
    # Label A's wire and label B's wire cross on R9's pin: a short between two named nets. The save is
    # refused with both names and the point; the file stays as it was and the editor keeps its edit.
    before = doc.path.read_bytes()
    _, out, _ = doc.xschem('xschem instance lab_pin.sym 0 -130 0 0 {name=l1 sig_type=std_logic lab=A}\n'
                           'xschem instance lab_pin.sym -100 -30 0 0 {name=l2 sig_type=std_logic lab=B}\n'
                           'xschem wire -100 -30 100 -30\nxschem wire 0 -130 0 -10\nxschem netlist $::env(BEFORE)\n'
                           'if {![catch {xschem save} d]} { error "short saved" }\n'
                           'if {![xschem get modified]} { error "editor lost its edit" }\nputs "REFUSED $d"')
    refusal = next((l for l in out.splitlines() if l.startswith('REFUSED ')), '')
    require(all(s in refusal for s in ('(0, -30)', 'nets A and B', 'short Xschem also reports')), f'refusal: {out[-400:]}')
    require(doc.path.read_bytes() == before, 'file changed by a refused save')


def case_review_label_on_crossing(doc):
    # A label placed on a crossing names both wires in Xschem: ROOM keeps two nets that both carry
    # the label's name (accepted), the label's term on one of them.
    doc.save('xschem instance lab_pin.sym 0 -30 0 0 {name=l1 sig_type=std_logic lab=X}')
    x = [points for name, points in doc.nets() if name == 'X']
    require(len(x) == 2 and sum((0, -30) in points for points in x) == 1, f'label on a crossing: {doc.nets()}')


def case_review_foreign_under_wire_end(doc):
    # Another tool's VDD term at (0,-60); VDD's wire is deleted and a new wire ends there: refused, file kept.
    doc.ctx.probe('addterm', doc.path, 'VDD', '0,-60')
    before = doc.path.read_bytes()
    status, out, _ = doc.xschem('xschem select wire 0\nxschem delete\nxschem wire -100 -60 0 -60' + SAVE, check=False)
    require(status != 0 and 'into two nets' in out and doc.path.read_bytes() == before, f'not refused: {out[-300:]}')


def case_review_foreign_under_wire_middle(doc):
    doc.export_status = 10
    doc.export_warnings = []
    doc.export_diagnostics = ['Error: undriven node: #net2']
    # Same, but the new wire passes through (0,-60): saved; the term stays with VDD's successor only.
    # A later Xschem pin at that point is refused (point in two nets), not stored twice.
    doc.ctx.probe('addterm', doc.path, 'VDD', '0,-60')
    doc.save('xschem select wire 0\nxschem delete\nxschem wire -100 -60 100 -60')
    require(len(room_nets_at(doc, (0, -60))) == 1, f'term at (0,-60): {doc.nets()}')
    before = doc.path.read_bytes()
    status, out, _ = doc.xschem('''xschem instance res.sym 0 -30 0 0 {name=R5 value=5k}
xschem netlist $::env(BEFORE)
if {![catch {xschem save} message]} {error "ambiguous pin saved"}
if {![xschem get modified]} {error "editor lost its edit"}
error $message
''', check=False)
    expected = (f'ERR Cannot save ROOM; editor edits retained: {doc.path} [supplies]: '
                'Wires would put point (0, -60000) into two nets: #net2 and #net1; '
                'another tool connects them there without a wire, so join them with a wire; '
                'editor edits retained, file unchanged')
    require(status == 1 and [l for l in out.splitlines() if l.startswith('ERR ')] == [expected],
            f'Unexpected later pin refusal: {status}, {out[-600:]}')
    require(doc.path.read_bytes() == before, 'later pin refusal changed the file')


def case_review_undo_across_save(doc):
    # Another tool's term; a wire edit saved; undo; save again; reopen: term kept, nets as Xschem.
    doc.ctx.probe('addterm', doc.path, 'VDD', '0,-60')
    first = doc.nets()
    doc.save('xschem wire 200 -30 300 -30' + SAVE + 'xschem undo\n')
    require(room_nets_at(doc, (0, -60)) == ['VDD'], f'term lost: {doc.nets()}')
    require(doc.nets() == first, f'nets after undo across save differ from the start:\n{first}\n{doc.nets()}')


def term_survives(doc, flow):
    # Another tool's VDD term at (0,-60); `flow`, then a wire edit on VDD and a save; reopen.
    doc.ctx.probe('addterm', doc.path, 'VDD', '0,-60')
    doc.save(flow + '\nxschem wire 200 -30 300 -30')
    require(room_nets_at(doc, (0, -60)) == ['VDD'], f'term not on VDD after save: {doc.nets()}')
    doc.save('xschem wire 300 -30 300 -80')
    require(room_nets_at(doc, (0, -60)) == ['VDD'], f'term not on VDD after second save: {doc.nets()}')


def case_review_reload(doc):
    term_survives(doc, 'xschem setprop instance R1 value 2k\nxschem save\nxschem reload')


def case_review_descend_symbol(doc):
    term_survives(doc, 'xschem select instance R1\nxschem descend_symbol\nxschem go_back')


def case_review_second_tab(doc):
    other = doc.dir / 'other.room'
    doc.ctx.probe('make', doc.ctx.sources['star'], other)
    term_survives(doc, f'xschem new_schematic create {{}} {other}\nxschem wire 500 500 600 500\n'
                       'xschem new_schematic switch .drw')


# Pins Xschem connects without a wire (netlist.c: pins on one point share a net; a label names it).
R9_GND = ('xschem instance res.sym 600 0 0 0 {name=R9 value=9k}\n'
          'xschem instance gnd.sym 600 30 0 0 {name=l9 lab=GND}\n')


def case_label_on_pin(doc):
    doc.save(R9_GND + 'xschem instance vdd.sym 600 -30 0 0 {name=l8 lab=VDD}')
    require(room_nets_at(doc, (600, 30)) == ['GND'] and room_nets_at(doc, (600, -30)) == ['VDD'], f'nets: {doc.nets()}')


def case_pin_on_pin(doc):
    doc.save('xschem instance res.sym 600 0 0 0 {name=R9 value=9k}\nxschem instance res.sym 600 60 0 0 {name=R10 value=1k}')
    require(len(room_nets_at(doc, (600, 30))) == 1, f'R9 and R10 touch at (600, 30): {doc.nets()}')
    require(not room_nets_at(doc, (600, -30)) and not room_nets_at(doc, (600, 90)), f'open pins got nets: {doc.nets()}')


def case_label_on_wired_pin(doc):
    # R1's top pin already has VDD wires: a VDD label there adds no second net.
    doc.save('xschem instance lab_pin.sym 0 -30 0 0 {name=l9 sig_type=std_logic lab=VDD}')
    require(room_nets_at(doc, (0, -30)) == ['VDD'] and [n for n, _ in doc.nets()].count('VDD') == 1, f'nets: {doc.nets()}')


def case_several_pins(doc):
    doc.save(R9_GND + 'xschem instance res.sym 600 60 0 0 {name=R10 value=1k}')
    gnd = [points for name, points in doc.nets() if (600, 30) in points]
    require(len(gnd) == 1 and doc.nets().count(('GND', {(600, 30)})) == 1, f'nets: {doc.nets()}')


def case_labels_short_on_pin(doc):
    before = doc.path.read_bytes()
    _, out, _ = doc.xschem(R9_GND + 'xschem instance vdd.sym 600 30 0 0 {name=l8 lab=VDD}\nxschem netlist $::env(BEFORE)\n'
                           'if {![catch {xschem save} d]} { error "short saved" }\n'
                           'if {![xschem get modified]} { error "editor lost its edit" }\nputs "REFUSED $d"')
    refusal = next((l for l in out.splitlines() if l.startswith('REFUSED ')), '')
    require(all(s in refusal for s in ('(600, 30)', 'GND', 'VDD', 'short Xschem also reports')), f'refusal: {out[-400:]}')
    require(doc.path.read_bytes() == before, 'file changed by a refused save')


def case_converted_pin_junctions(doc):
    # The converter reads the symbols: the converted file already holds the nets where pins meet
    # without a wire, so a plain save, and then a value edit, change no net.
    require(room_nets_at(doc, (0, -30)) == ['VDD'] and room_nets_at(doc, (0, 90)) == ['GND'] and
            room_nets_at(doc, (200, 30)) == ['GND'] and len(room_nets_at(doc, (0, 30))) == 1, f'converted nets: {doc.nets()}')
    converted = run([doc.ctx.probe_bin, 'nets', doc.path], doc.env, doc.dir)
    doc.save('')
    require(run([doc.ctx.probe_bin, 'nets', doc.path], doc.env, doc.dir) == converted, 'nets changed by a plain save')
    doc.save('xschem setprop instance R2 value 3k')
    require(run([doc.ctx.probe_bin, 'nets', doc.path], doc.env, doc.dir) == converted, 'nets changed by a value edit')


def case_label_moved_off_pin(doc):
    doc.save('xschem setprop instance R1 value 2k')
    doc.save('xschem move_instance l2 300 200 - -')
    require(not room_nets_at(doc, (0, 90)) and not room_nets_at(doc, (300, 200)), f'nets: {doc.nets()}')


def case_label_renamed_on_pin(doc):
    # The label's net name changes while no wire or pin moves: ROOM must follow Xschem's name.
    doc.save('xschem instance res.sym 600 0 0 0 {name=R9 value=9k}\n'
             'xschem instance lab_pin.sym 600 30 0 0 {name=l9 sig_type=std_logic lab=AAA}')
    doc.save('xschem setprop instance l9 lab BBB')
    require(room_nets_at(doc, (600, 30)) == ['BBB'], f'label renamed on a pin without wire: {doc.nets()}')


def case_label_removed_from_pins(doc):
    # gnd.sym leaves a point where two device pins still touch: the net there is no longer GND.
    doc.save('xschem instance res.sym 600 0 0 0 {name=R9 value=9k}\nxschem instance res.sym 600 60 0 0 {name=R10 value=1k}\n'
             'xschem instance gnd.sym 600 30 0 0 {name=l9 lab=GND}')
    doc.save('xschem select instance l9\nxschem delete')
    require(room_nets_at(doc, (600, 30)) not in ([], ['GND']), f'pins kept GND after its label was deleted: {doc.nets()}')


def case_other_tool_name_made_up(doc):
    # Another tool names the net where R1 and C1 touch without a wire (Xschem: a made-up name).
    # The first save stores pin nets on builds whose converter does not read symbols.
    doc.save('')
    doc.ctx.probe('renamenet', doc.path, '0,30', 'MID')
    doc.save('')
    require(room_nets_at(doc, (0, 30)) == ['MID'], f'plain save: {doc.nets()}')
    doc.save('xschem setprop instance R2 value 3k')
    require(room_nets_at(doc, (0, 30)) == ['MID'], f'value edit: {doc.nets()}')
    doc.save('xschem move_instance l2 300 200 - -')
    require(room_nets_at(doc, (0, 30)) == ['MID'], f'nets rebuilt elsewhere: {doc.nets()}')


def case_other_tool_name_on_wire(doc):
    # Another tool names the unlabelled wire net of R1 and R2's bottoms: kept like any wire net.
    doc.ctx.probe('renamenet', doc.path, '0,30', 'MID')
    doc.save('')
    require(room_nets_at(doc, (0, 30)) == ['MID'], f'plain save: {doc.nets()}')


# name, fixture, (probe edit args), case function
CASES = [
    ('create through Save as ROOM, edit, save and reopen in a new editor', 'supplies', case_create),
    ('exact values and connectivity after delete, save and undo', 'supplies', case_lifecycle),
    ('short refusal preserves bytes and edits, correction saves in same editor', 'supplies', case_refusal_recovery),
    ('move a pin with three wires (stretch)', 'star', case_move_stretch),
    ('a move that detaches a device from its wires saves and reopens identically', 'star', case_detach),
    ('rotate a wired device', 'star', case_rotate),
    ('copy and paste a wired group', 'star', case_copy_group),
    ('delete a device that has wires', 'star', case_delete_wired),
    ('T junction drawn onto an unlabelled wire', 'star', case_tee),
    ('deleted ids are not given to new objects after reopen', 'cmos', case_id_reuse),
    ('a parameter edit leaves every other record unchanged', 'cmos', case_untouched),
    ('a disk undo leaves every other record unchanged', 'cmos', case_disk_undo),
    ('placing a ground symbol (gnd.sym) saves', 'cmos', case_gnd),
    ('a converted schematic with gnd.sym and vdd.sym opens and saves', 'supplies', case_supplies),
    ("a second editor's stale save is refused; the first save stays", 'cmos', case_concurrent),
    ('power-ground join refused; undo, then the save succeeds', 'two', case_role_conflict),
    ('a converted schematic with launcher.sym opens and saves', 'launcher', case_launcher),
    ('a device pin placed on the middle of a wire joins its ROOM net', 'supplies', case_pin_on_wire),
    ('a pin where two wires cross does not join them (as Xschem)', 'crossing', case_pin_on_crossing),
    ("another tool's term on a wire's middle survives a save that touches no wire", 'supplies', case_other_tool_term),
    ('review: pin on a crossing of two labelled nets is refused', 'crossing_labels', case_review_crossing_label_order),
    ('review: label on a crossing', 'crossing_label_on', case_review_label_on_crossing),
    ("review: other tool's term under a new wire end", 'supplies', case_review_foreign_under_wire_end),
    ("review: other tool's term under a new wire middle", 'supplies', case_review_foreign_under_wire_middle),
    ('review: undo across save keeps nets', 'supplies', case_review_undo_across_save),
    ('review: reload keeps loaded pins in sync', 'supplies', case_review_reload),
    ('review: edit symbol and return keeps loaded pins in sync', 'supplies', case_review_descend_symbol),
    ('review: a second tab keeps loaded pins in sync', 'supplies', case_review_second_tab),
    ('gnd.sym and vdd.sym directly on a device pin (no wire) are ROOM nets', 'supplies', case_label_on_pin),
    ('two device pins touching (no wire) are one ROOM net', 'supplies', case_pin_on_pin),
    ('a label on a pin that has wires adds no second net', 'supplies', case_label_on_wired_pin),
    ('several pins and a label on one point (no wire) are one ROOM net', 'supplies', case_several_pins),
    ('gnd.sym and vdd.sym on one pin (a short) is refused', 'supplies', case_labels_short_on_pin),
    ('a converted file holds its pin-to-pin nets; a plain save changes no net', 'pin_on_pin', case_converted_pin_junctions),
    ('a label moved off a pin takes its net away', 'pin_on_pin', case_label_moved_off_pin),
    ('a label renamed on a pin without wire renames its ROOM net', 'supplies', case_label_renamed_on_pin),
    ('a label deleted from touching pins takes its name away', 'supplies', case_label_removed_from_pins),
    ("review G1: another tool's name on pins touching without a wire survives saves", 'pin_on_pin', case_other_tool_name_made_up),
    ("review G1: another tool's name on an unlabelled wire net survives a plain save", 'star', case_other_tool_name_on_wire),
]


def check_probe_records(ctx):
    """Check the compiled independent reader with adversarial property bytes, without an editor."""
    doc = Doc(ctx, 'probe-records', 'supplies')
    before = doc.objects()
    value = 'first\ninstance 999 fake.sym 0,0 0\r\t"quoted"\\last'
    ctx.probe('setproperty', doc.path, 'R1', 'reader.test', value)
    after = doc.objects()
    require(after.keys() == before.keys(), 'Multiline property created phantom records')
    changed = [key for key in before if before[key] != after[key]]
    require(len(changed) == 1 and '{name=R1}' in after[changed[0]], 'Wrong object changed')
    require(after[changed[0]] == before[changed[0]] + ' {reader.test=' + value + '}',
            'Probe altered property bytes')
    require(doc.symbols() == ['capa.sym', 'gnd.sym', 'gnd.sym', 'res.sym', 'vdd.sym'],
            'External symbol paths differ from the source fixture')
    print('PASS independent probe record boundaries, exact bytes and symbol properties')


class Context:
    pass


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[3])
    p.add_argument('--room-prefix', type=Path)
    p.add_argument('--room-tcl', type=Path)
    p.add_argument('--xschem-prefix', type=Path)
    p.add_argument('--work-dir', type=Path)
    p.add_argument('--variant', default='free', help='uses install/<variant> and build/<variant>')
    p.add_argument('cases', nargs='*', help='substrings of case names to run (default: all)')
    args = p.parse_args()
    ctx = Context()
    root = args.root.resolve()
    ctx.install = root / 'install' / args.variant
    room = (args.room_prefix or ctx.install / 'room').resolve()
    ctx.room = room
    ctx.room_tcl = (args.room_tcl or room / 'lib/roomtcl.so').resolve()
    ctx.xprefix = (args.xschem_prefix or ctx.install / 'xschem').resolve()
    ctx.work = (args.work_dir or root / 'build' / args.variant / ('freedraw-' + str(time.time_ns()))).resolve()
    (ctx.work / 'tmp').mkdir(parents=True)
    # One private X server for every process: concurrent `xvfb-run -a` calls race for displays.
    xvfb = subprocess.Popen(['Xvfb', '-displayfd', '1', '-screen', '0', '1280x800x24'], stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True)
    display = xvfb.stdout.readline().strip()
    require(display.isdigit(), 'Xvfb failed to allocate a display')
    try:
        # The converter (room_probe make) reads symbols from Xschem's library path, as Xschem does.
        library = str(ctx.xprefix / 'share/xschem/xschem_library/devices')
        ctx.env = dict(os.environ, HOME=str(ctx.work), TMPDIR=str(ctx.work / 'tmp'), DISPLAY=':' + display,
                       XSCHEM_LIBRARY_PATH=library)
        ctx.probe_bin = ctx.work / 'room_probe'
        run(['g++', '-std=c++17', '-O1', f'-I{room}/include/ROOM/src', f'-I{room}/include/ROOM/utils',
             f'-I{room}/include/ROOM/generated', Path(__file__).with_name('room_probe.cpp'), '-o', ctx.probe_bin,
             room / 'lib/libroom_utils.a', room / 'lib/libroom.a', '-lcapnp', '-lkj', '-lcrypto', '-lz'], ctx.env, ctx.work)
        ctx.probe = lambda *a: run([ctx.probe_bin, *a], ctx.env, ctx.work)
        fixtures = Path(__file__).with_name('fixtures')
        ctx.sources = {'star': fixtures / 'star.sch', 'two': fixtures / 'two_rails.sch', 'supplies': fixtures / 'supplies.sch',
                       'launcher': fixtures / 'launcher_tb.sch', 'crossing': fixtures / 'crossing_pin.sch',
                       'crossing_labels': fixtures / 'crossing_labels.sch', 'crossing_label_on': fixtures / 'crossing_label_on.sch',
                       'pin_on_pin': fixtures / 'pin_on_pin.sch',
                       'cmos': Path(__file__).resolve().parents[2] / 'xschem-src/xschem_library/examples/cmos_inv.sch'}
        check_probe_records(ctx)
        rc = ctx.work / 'xschemrc'
        rc.write_text('if {$USER_CONF_DIR ne [file join $env(HOME) .xschem]} {error "Nonisolated USER_CONF_DIR"}\n' + f'''set XSCHEM_LIBRARY_PATH {{{library}}}
set XSCHEM_TMP_DIR {{{ctx.work}/tmp}}
set xschem_execute_scripts no
set autotrim_wires 0
set keep_symbols 1
''')
        ctx.xschem = [ctx.xprefix / 'bin/xschem', '-r', '--rcfile', rc, '--preinit', 'set xschem_execute_scripts no']
        selected = [c for c in CASES if not args.cases or any(s in c[0] for s in args.cases)]
        require(bool(selected), 'No editor cases matched')
        passed = 0
        for name, fixture, function in selected:
            try:
                function(Doc(ctx, name, fixture))
                print(f'PASS {name}')
                passed += 1
            except RuntimeError as error:
                print(f'FAIL {name}: {str(error)[:600]}')
        print(f'{passed}/{len(selected)} PASS; artifacts: {ctx.work}')
    finally:
        xvfb.terminate()
        xvfb.wait(timeout=10)
    if passed != len(selected):
        sys.exit(1)


if __name__ == '__main__':
    main()
