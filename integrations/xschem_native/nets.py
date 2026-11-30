#!/usr/bin/env python3
"""Net identity through Xschem edits of a .room file.

Ids and signal types follow instance pins and wires, never points where an old wire ended; nets
no edit touches stay unchanged; saved net names are the ones Xschem resolves; a clipboard id file
that cannot be written refuses the save; made-up names stay unique. Fixtures: fixtures/two_rails.sch
(R1 and R2 between a VDD and an OUT rail), fixtures/three_rails.sch (the same plus a loose VDD wire
(300,-100)-(450,-100) and an unlabelled R3) and the cmos_inv example.
"""
import argparse
import os
from pathlib import Path
import sys
import time

from structural import run

# Move R2's top pin from VDD to OUT: delete its VDD stub, draw a detour to OUT's wire end.
REWIRE = '''xschem select_inside 295 -105 305 -25
xschem delete
xschem wire 300 -30 450 -30
xschem wire 450 -30 450 100
xschem wire 450 100 300 100
xschem save'''
# Delete VDD with its label and wires (R1 and R2 stay); used by the steal and revive cases.
DELETE_VDD = 'xschem select_inside -400 -200 400 -29\nxschem delete\n'
# The loose VDD wire, moved or cut and pasted 200 down onto OUT's end.
LOOSE = 'xschem select_inside 299 -101 451 -99\n'
MOVE_LOOSE = LOOSE + 'xschem move_objects 0 200\nxschem save'
CUT_PASTE_LOOSE = LOOSE + 'xschem cut\nxschem paste 0 200\nxschem save'
CLIPBOARD_LOST = '''set ids $::USER_CONF_DIR/.clipboard.sch.room_ids
file delete -force $ids
file mkdir $ids
xschem select instance R1
xschem cut
xschem paste 0 0
set refused [catch {xschem save} diagnostic]
file delete -force $ids
if {!$refused || ![string match "*ids were lost*" $diagnostic]} { error "save accepted or wrong reason: $diagnostic" }
puts "REFUSED: $diagnostic"'''
WRAPPER = '''if {[catch {
%s
} message]} {
  puts stderr "ERR $message"
  exit 1
}
exit 0
'''


def nets(probe, path, env, cwd):
    result = []
    for line in run([probe, 'nets', path], env, cwd).splitlines():
        words = line.split()
        result.append({'id': int(words[1]), 'name': words[2], 'type': words[3],
                       'points': {tuple(map(int, p.split(','))) for p in words[4:]}})
    return result


def at(all_nets, x, y):
    found = [n for n in all_nets if (x, y) in n['points'] and n['name'] != 'EXT']
    if len(found) != 1:
        raise RuntimeError(f'expected one net at ({x}, {y}), found {found}')
    return found[0]


def named(all_nets, name):
    return next(n for n in all_nets if n['name'] == name)


def require(value, message):
    if not value:
        raise RuntimeError(message)


def check_rewire(before, after):
    vdd, out = named(before, 'VDD'), named(before, 'OUT')
    require(at(after, 0, 30)['id'] == out['id'] and at(after, 0, 30)['type'] == out['type'], f'OUT changed: {at(after, 0, 30)}')
    require(at(after, 300, -30)['id'] == out['id'], 'R2 top pin is not on OUT')
    require(at(after, 0, -30)['id'] == vdd['id'] and at(after, 0, -30)['type'] == 'power', f'VDD changed: {at(after, 0, -30)}')


def check_steal(before, after):
    out = at(after, 0, -30)
    require(out['id'] == named(before, 'OUT')['id'] and out['type'] == 'signal', f'OUT took VDD id or type: {out}')


def check_dangle(before, after):
    stub = at(after, 360, -30)
    require(stub['id'] not in {n['id'] for n in before} and stub['type'] == 'signal', f'stub took an old id or type: {stub}')
    vdd = at(after, 0, -30)
    require(vdd['id'] == named(before, 'VDD')['id'] and vdd['type'] == 'power', f'VDD changed: {vdd}')


def check_revive(before, after):
    stub = at(after, 0, -60)
    require(stub['id'] != named(before, 'VDD')['id'] and stub['type'] == 'signal', f'deleted VDD came back: {stub}')


def check_unrelated(before, after):
    require(all(n in after for n in before), 'a net changed: ' + str([n for n in before if n not in after]))


def check_moved_wire(before, after):
    out = at(after, 450, 100)
    require(out['id'] == named(before, 'OUT')['id'] and out['type'] == named(before, 'OUT')['type'], f'OUT changed: {out}')
    vdd = at(after, 0, -30)
    require(vdd['id'] == named(before, 'VDD')['id'] and vdd['type'] == 'power', f'VDD changed: {vdd}')


def check_moved_all(before, after):
    for name, (x, y) in {'VDD': (1000, -30), 'OUT': (1000, 30)}.items():
        moved, old = at(after, x, y), named(before, name)
        require((moved['id'], moved['type']) == (old['id'], old['type']), f'{name} lost id or type: {moved}')


def check_unique_names(before, after):
    names = [n['name'] for n in after]
    require(len(names) == len(set(names)), f'duplicate names: {sorted(names)}')
    require(at(after, 0, -30)['id'] == named(before, 'VDD')['id'], f'rail lost VDD id: {at(after, 0, -30)}')


def check_join_name(before, after):
    joined = at(after, 240, -230)
    require(joined['name'] == 'D' and joined['id'] == at(before, 180, -230)['id'], f'joined net: {joined}')


# name, fixture, (probe edit args), Tcl edit, check(before, after) or None for a refused save
CASES = [
    ('pin moved from VDD (power) to OUT', 'two', [('settype', 'VDD', 'power')], REWIRE, check_rewire),
    ('pin moved from VDD (power) to OUT (ground)', 'two', [('settype', 'VDD', 'power'), ('settype', 'OUT', 'ground')],
     REWIRE, check_rewire),
    ('VDD deleted, its pin tied to OUT', 'two', [('settype', 'VDD', 'power')],
     DELETE_VDD + 'xschem wire 0 -30 -200 -30\nxschem wire -200 -30 -200 100\nxschem save', check_steal),
    ('stub left on a pin taken off VDD', 'two', [('settype', 'VDD', 'power')],
     'xschem select_inside 295 -105 305 -25\nxschem delete\nxschem wire 300 -30 360 -30\nxschem save', check_dangle),
    ('stub on a pin of VDD deleted earlier', 'two', [('settype', 'VDD', 'power')],
     DELETE_VDD + 'xschem save\nxschem wire 0 -30 0 -60\nxschem save', check_revive),
    ("unrelated wire next to another tool's net on a junction", 'two', [('addnet', 'EXT', 'clock', '0,100')],
     'xschem wire 600 -600 650 -600\nxschem save', check_unrelated),
    ('loose VDD wire moved onto OUT', 'three', [('settype', 'VDD', 'power')], MOVE_LOOSE, check_moved_wire),
    ('loose VDD wire moved onto OUT (ground)', 'three', [('settype', 'VDD', 'power'), ('settype', 'OUT', 'ground')],
     MOVE_LOOSE, check_moved_wire),
    ('loose VDD wire cut and pasted onto OUT', 'three', [('settype', 'VDD', 'power')], CUT_PASTE_LOOSE, check_moved_wire),
    ('everything moved', 'three', [('settype', 'VDD', 'power'), ('settype', 'OUT', 'ground')],
     'xschem select_all\nxschem move_objects 1000 0\nxschem save', check_moved_all),
    ('VDD label deleted: made-up names stay unique', 'three', [], 'xschem select_inside -201 -101 1 -99\nxschem delete\nxschem save',
     check_unique_names),
    ('join D and #net2 without netlisting', 'cmos', [], 'xschem wire 180 -230 240 -230\nxschem save', check_join_name),
    ('clipboard id file cannot be written', 'cmos', [], CLIPBOARD_LOST, None),
]


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--root', type=Path, default=Path('/home/louis/Code/ihp-xschem-proto'))
    p.add_argument('--variant', default='free', help='uses install/<variant> and build/<variant>')
    args = p.parse_args()
    root = args.root.resolve()
    install = root / 'install' / args.variant
    room = install / 'room'
    work = root / 'build' / args.variant / ('nets-' + str(time.time_ns()))
    (work / 'tmp').mkdir(parents=True)
    # The converter reads symbols from Xschem's library path, as Xschem does.
    library = f'{install}/xschem/share/xschem/xschem_library/devices'
    env = dict(os.environ, HOME=str(work), TMPDIR=str(work / 'tmp'), XSCHEM_LIBRARY_PATH=library)
    probe = work / 'room_probe'
    run(['g++', '-std=c++17', '-O1', f'-I{room}/include/ROOM/src', f'-I{room}/include/ROOM/utils',
         f'-I{room}/include/ROOM/generated', Path(__file__).with_name('room_probe.cpp'), '-o', probe,
         room / 'lib/libroom_utils.a', room / 'lib/libroom.a', '-lcapnp', '-lkj', '-lcrypto', '-lz'], env, work)
    sources = {'two': Path(__file__).with_name('fixtures') / 'two_rails.sch',
               'three': Path(__file__).with_name('fixtures') / 'three_rails.sch',
               'cmos': root / 'XSchem-roomdb/xschem-src/xschem_library/examples/cmos_inv.sch'}
    rc = work / 'xschemrc'
    rc.write_text(f'''set XSCHEM_LIBRARY_PATH {{{library}}}
set XSCHEM_TMP_DIR {{{work}/tmp}}
set xschem_execute_scripts no
set autotrim_wires 0
set keep_symbols 1
''')
    xschem = ['xvfb-run', '-a', install / 'xschem/bin/xschem', '-r', '--rcfile', rc, '--preinit', 'set xschem_execute_scripts no']
    passed = 0
    for index, (name, fixture, edits, body, check) in enumerate(CASES, 1):
        document = work / f'{index:02d}.room'
        run([probe, 'make', sources[fixture], document], env, work)
        for edit in edits:
            run([probe, edit[0], document, *edit[1:]], env, work)
        before, original = nets(probe, document, env, work), document.read_bytes()
        script = work / f'{index:02d}.tcl'
        script.write_text(WRAPPER % body)
        status, out = run(xschem + ['--script', script, document], env, work, check=False)
        try:
            require(status == 0, 'Xschem: ' + ' '.join(line for line in out.splitlines() if 'ERR' in line)[:300])
            if check:
                check(before, nets(probe, document, env, work))
                print(f'PASS {name}')
            else:
                require(document.read_bytes() == original, 'refused save changed the file')
                print(f'PASS {name}: file byte-identical; ' + next(line for line in out.splitlines() if line.startswith('REFUSED'))[:120])
            passed += 1
        except RuntimeError as error:
            print(f'FAIL {name}: {error}')
    print(f'{passed}/{len(CASES)} PASS; artifacts: {work}')
    if passed != len(CASES):
        sys.exit(1)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('FAIL:', error, file=sys.stderr)
        sys.exit(1)
