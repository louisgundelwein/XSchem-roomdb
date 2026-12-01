#!/usr/bin/env python3
"""Free-editing oracle for direct ROOM editing in Xschem.

For each edit scenario on a converted cmos_inv cell that also has a layout view and a
second cell: Xschem's SPICE netlist right before save must equal the netlist written by a
new Xschem process from the saved ROOM file. The layout view and the other cell must stay
byte-identical in the raw message, object ids must stay unique, and instances keep their
ids. Refused edits must leave the file unchanged and the editor dirty.
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

# name, Tcl edit, instance renames (old -> new name, same id expected)
SCENARIOS = [
    ('add resistor and wire it', '''
xschem instance res.sym 420 -230 1 0 {name=R5 value=2k}
xschem wire 370 -230 390 -230
xschem wire 450 -230 480 -230
xschem instance lab_pin.sym 480 -230 0 1 {name=l9 sig_type=std_logic lab=OUT}
''', {}),
    ('delete instance', 'xschem select instance R1\nxschem delete\n', {}),
    ('move instance with connected wires', 'xschem select instance R1\nxschem move_objects 0 40 stretch\n', {}),
    ('rotate and flip instance', 'xschem move_instance Vmeas - - 1 1\n', {}),
    ('rename instance', 'xschem setprop instance R1 name R10\n', {'R1': 'R10'}),
    ('change symbol', 'xschem replace_symbol R1 capa.sym\n', {'R1': 'C1'}),
    ('add wire', 'xschem wire 400 -300 460 -300 {lab=SPARE}\n', {}),
    ('delete wire', 'xschem select wire 0\nxschem delete\n', {}),
    ('add label that merges nets', 'xschem instance lab_pin.sym 270 -230 0 0 {name=l8 sig_type=std_logic lab=D}\n', {}),
    ('copy and paste a block', '''
xschem select instance M1
xschem select instance M2
xschem copy
xschem unselect_all
xschem paste 400 0
''', {}),
    ('cut and paste keeps the instance id', 'xschem select instance R1\nxschem cut\nxschem paste 0 0\n', {}),
    ('edit text', 'xschem setprop text 1 txt_ptr {edited @symname}\n', {}),
    ('move arc and polygon', 'xschem select arc 15 0\nxschem select poly 2 0\nxschem move_objects 20 -10\n', {}),
    ('add line and box', 'xschem set rectcolor 4\nxschem line 400 -400 500 -400\nxschem rect 400 -380 500 -340\n', {}),
    ('change parameter', 'xschem setprop instance R1 value 4.7k\n', {}),
    ('undo after save (memory undo)', '''
xschem undo_type memory
xschem instance res.sym 420 -230 1 0 {name=R6 value=3k}
xschem save
xschem select instance R1
xschem delete
xschem save
xschem undo
xschem undo
''', {}),
    ('undo after save (disk undo)', '''
xschem undo_type disk
xschem instance res.sym 420 -230 1 0 {name=R6 value=3k}
xschem save
xschem select instance R1
xschem delete
xschem save
xschem undo
xschem undo
xschem redo
''', {}),
]

REFUSALS = [
    ('schematic header property', 'xschem set schprop {** changed}\nxschem set_modify 1\n'),
]

# Refusal flows: each must leave the file byte-identical and print its own PASS line.
FLOWS = [
    ('refused save then open keeps the edits', '''
proc ask_save {args} { return yes }
xschem setprop instance R1 value 999
xschem set schprop {** header edit}
xschem set_modify 1
catch {xschem load -gui $::env(OTHER)}
if {[file tail [xschem get schname]] ne [file tail $::env(DOC)]} { error "switched to [xschem get schname]" }
if {![xschem get modified] || [xschem getprop instance R1 value] ne "999"} { error "edits discarded" }
puts "PASS refused save then Open: Open cancelled, edits and dirty flag kept"
'''),
    ('refused ctrl-s shows a dialog', '''
proc ask_save {args} { return yes }
proc alert_ {args} { set ::alerted [lindex $args 0] }
xschem set schprop {** header edit}
xschem set_modify 1
xschem callback [xschem get current_win_path] 2 100 100 115 0 0 4
update
if {![info exists ::alerted] || ![string match "*cannot be saved*" $::alerted]} { error "no dialog for refused Ctrl+S" }
if {![xschem get modified]} { error "editor lost its dirty state" }
puts "PASS refused Ctrl+S shows dialog: [string range $::alerted 0 60]..."
'''),
    ('save as is an error', '''
xschem setprop instance R1 value 1
set refused [catch {xschem saveas $::env(DOC).copy.room} diagnostic]
if {!$refused || ![string match "*Save As*" $diagnostic]} { error "saveas did not fail: $diagnostic" }
if {[file exists $::env(DOC).copy.room]} { error "saveas wrote a file" }
puts "PASS xschem saveas refusal is a Tcl error: [string range $diagnostic 0 50]..."
'''),
    ('read-only file refuses save', '''
file attributes $::env(DOC) -permissions 0444
xschem setprop instance R1 value 333
set refused [catch {xschem save} diagnostic]
file attributes $::env(DOC) -permissions 0644
if {!$refused || ![string match "*read-only*" $diagnostic]} { error "save over a read-only file: $diagnostic" }
if {![xschem get modified]} { error "editor lost its dirty state" }
puts "PASS read-only .room refuses save: [string range $diagnostic 0 40]..."
'''),
]

BAD_AT_START = '''
if {![info exists ::room_native_error]} { error "no error for the unreadable file" }
xschem wire 0 0 100 0
puts "PASS unreadable .room at start-up: [string range $::room_native_error 0 30]...; then an edit works in [xschem get current_name]"
'''

FLOW_WRAPPER = '''if {[catch {
%s
} message options]} {
  puts stderr "ERR $message"
  exit 1
}
exit 0
'''

WRAPPER = '''proc must_save {} {
  xschem save
  if {[info exists ::room_native_error]} { error $::room_native_error }
}
if {[catch {
  if {[info exists ::room_native_error]} { error $::room_native_error }
%s
  xschem netlist $::env(PROTO_BEFORE)
  must_save
} message options]} {
  puts stderr "ERR $message"
  puts stderr [dict get $options -errorinfo]
  exit 1
}
exit 0
'''

REFUSAL_WRAPPER = '''if {[catch {
%s
  if {![catch {xschem save} diagnostic]} { error "save was accepted" }
  if {![xschem get modified]} { error "editor lost its dirty state" }
  puts "REFUSED: $diagnostic"
} message options]} {
  puts stderr "ERR $message"
  exit 1
}
exit 0
'''


def run(args, env, cwd, check=True):
    result = subprocess.run([str(a) for a in args], cwd=cwd, env=env, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
    if check and result.returncode:
        print(result.stdout)
        raise RuntimeError(f'Command exited {result.returncode}: {" ".join(map(str, args[:3]))}')
    return result.stdout if check else (result.returncode, result.stdout)


def netlist(path):
    return [line for line in path.read_text().splitlines() if not line.lower().startswith('** sch_path')]


def regions(probe, path, env, cwd):
    """Hashes of everything outside schematic views, and schematic object ids."""
    hashes, instances, ids = [], {}, []
    for line in run([probe, 'regions', path], env, cwd).splitlines():
        words = line.split()
        if words[0] in ('cell', 'content'):
            hashes.append(line)
        else:
            ids.append(int(words[1]))
            if words[0] == 'instance':
                instances[words[2]] = (int(words[1]), words[3])
    return hashes, instances, ids


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--root', type=Path, default=Path('/home/louis/Code/ihp-xschem-proto'))
    p.add_argument('--variant', default='free', help='uses install/<variant> and build/<variant>')
    args = p.parse_args()
    root = args.root.resolve()
    install = root / 'install' / args.variant
    binary = install / 'xschem/bin/xschem'
    room = install / 'room'
    source = root / 'XSchem-roomdb/xschem-src/xschem_library/examples/cmos_inv.sch'
    work = root / 'build' / args.variant / ('structural-' + str(time.time_ns()))
    (work / 'tmp').mkdir(parents=True)
    # The converter reads symbols from Xschem's library path, as Xschem does.
    library = f'{install}/xschem/share/xschem/xschem_library/devices'
    env = dict(os.environ, HOME=str(work), TMPDIR=str(work / 'tmp'), XSCHEM_LIBRARY_PATH=library)
    probe = work / 'room_probe'
    run(['g++', '-std=c++17', '-O1', f'-I{room}/include/ROOM/src', f'-I{room}/include/ROOM/utils',
         f'-I{room}/include/ROOM/generated', Path(__file__).with_name('room_probe.cpp'), '-o', probe,
         room / 'lib/libroom_utils.a', room / 'lib/libroom.a', '-lcapnp', '-lkj', '-lcrypto', '-lz'], env, work)
    fixture = work / 'fixture.room'
    run([probe, 'make', source, fixture], env, work)
    rc = work / 'xschemrc'
    rc.write_text(f'''set XSCHEM_LIBRARY_PATH {{{library}}}
set XSCHEM_TMP_DIR {{{work}/tmp}}
set xschem_execute_scripts no
set autotrim_wires 0
set keep_symbols 1
''')
    xschem = ['xvfb-run', '-a', binary, '-r', '--rcfile', rc, '--preinit', 'set xschem_execute_scripts no']
    base_hashes, base_instances, _ = regions(probe, fixture, env, work)
    passed = 0
    for index, (name, body, renames) in enumerate(SCENARIOS, 1):
        case = work / f'{index:02d}'
        (case / 'after').mkdir(parents=True)
        document = case / 'cmos_inv.room'
        shutil.copy(fixture, document)
        script = case / 'edit.tcl'
        script.write_text(WRAPPER % body)
        before = case / 'before.spice'
        run(xschem + ['--script', script, document], dict(env, PROTO_BEFORE=str(before)), case)
        # A nonzero exit only reports netlist warnings (e.g. a floating wire); the file decides.
        status, _ = run(xschem + ['-n', '-s', '-q', '-o', case / 'after', document], env, case, check=False)
        a, b = netlist(before), netlist(case / 'after/cmos_inv.spice')
        if a != b:
            import difflib
            print('\n'.join(difflib.unified_diff(a, b, 'before save', 'after reopen', lineterm='')))
            raise RuntimeError(f'{name}: netlist differs after reopen')
        hashes, instances, ids = regions(probe, document, env, case)
        if hashes != base_hashes:
            raise RuntimeError(f'{name}: layout view or other cell changed')
        if len(ids) != len(set(ids)) or 0 in ids:
            raise RuntimeError(f'{name}: duplicate or missing object ids')
        for old, (oid, _) in base_instances.items():
            new = renames.get(old, old)
            if new in instances and instances[new][0] != oid:
                raise RuntimeError(f'{name}: instance {old} changed id {oid} -> {instances[new][0]}')
        added = sorted(set(instances) - set(base_instances) - set(renames.values()))
        print(f'PASS {name}: netlist before save == after reopen ({len(a)} lines); layout and other cell '
              f'byte-identical; {len(ids)} unique ids; instances keep ids; new instances {added or "none"}'
              + (f'; netlister exit {status}' if status else ''))
        passed += 1
    for name, body in REFUSALS:
        case = work / ('refuse-' + name.replace(' ', '-'))
        case.mkdir()
        document = case / 'cmos_inv.room'
        shutil.copy(fixture, document)
        script = case / 'edit.tcl'
        script.write_text(REFUSAL_WRAPPER % body)
        out = run(xschem + ['--script', script, document], env, case)
        if document.read_bytes() != fixture.read_bytes():
            raise RuntimeError(f'refused {name} changed the file')
        reason = next(line for line in out.splitlines() if line.startswith('REFUSED'))
        print(f'PASS refuse {name}: file byte-identical, editor still dirty; {reason[:160]}')
        passed += 1
    for name, body in FLOWS:
        case = work / ('flow-' + name.replace(' ', '-'))
        case.mkdir()
        document = case / 'cmos_inv.room'
        shutil.copy(fixture, document)
        shutil.copy(source, case / 'other.sch')
        script = case / 'flow.tcl'
        script.write_text(FLOW_WRAPPER % body)
        out = run(xschem + ['--script', script, document], dict(env, DOC=str(document), OTHER=str(case / 'other.sch')), case)
        if document.read_bytes() != fixture.read_bytes():
            raise RuntimeError(f'{name}: file changed')
        print(next(line for line in out.splitlines() if line.startswith('PASS')) + '; file byte-identical')
        passed += 1
    # A .room that cannot be opened at start-up: error shown, editing afterwards works, file untouched.
    case = work / 'bad-at-start'
    case.mkdir()
    document = case / 'bad.room'
    broken = fixture.read_bytes()[:2000]
    document.write_bytes(broken)
    (case / 'flow.tcl').write_text(FLOW_WRAPPER % BAD_AT_START)
    out = run(xschem + ['--script', case / 'flow.tcl', document], env, case)
    if document.read_bytes() != broken:
        raise RuntimeError('unreadable .room at start-up: file changed')
    print(next(line for line in out.splitlines() if line.startswith('PASS')) + '; file byte-identical')
    passed += 1
    print(f'{passed}/{len(SCENARIOS) + len(REFUSALS) + len(FLOWS) + 1} PASS; artifacts: {work}')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('FAIL:', error, file=sys.stderr)
        sys.exit(1)
