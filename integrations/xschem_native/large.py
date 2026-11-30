#!/usr/bin/env python3
"""Large-design check: schematics with N resistors (two labelled wire stubs each) are converted
to .room, opened in Xschem, edited and saved twice in one session; the netlist right before the
second save must equal the netlist a new Xschem writes from the saved file, and each save must stay
within a loose time limit that grows linearly with the design. The first save turns
the compact view into block form, so the reopen also covers large block-form files. Extra
.room files given with --existing (e.g. saved by earlier builds) go through the same edit.
"""
import argparse
import os
import re
from pathlib import Path
import shutil
import sys
import time

from structural import netlist, run

HERE = Path(__file__).parent


def save_limit_ms(instances):
    """Loose limit for one save: linear in the design (about 3 s at 20000 resistors, a save that
    grows with the square of the design took 23 s there)."""
    return 2000 + 0.4 * instances

EDIT = '''proc must_save {} {
  xschem save
  if {[info exists ::room_native_error]} { error $::room_native_error }
}
if {[catch {
  if {[info exists ::room_native_error]} { error $::room_native_error }
  set start [clock milliseconds]
  xschem wire 90000 90000 90100 90000
  must_save
  set first [expr {[clock milliseconds] - $start}]
  xschem wire 90000 90500 90100 90500
  xschem netlist $::env(PROTO_BEFORE)
  set start [clock milliseconds]
  must_save
  puts "SAVED instances=[xschem get instances] wires=[xschem get wires] save1=${first}ms save2=[expr {[clock milliseconds] - $start}]ms"
} message]} {
  puts stderr "ERR $message"
  exit 1
}
exit 0
'''


def schematic(n):
    lines = ['v {xschem version=3.4.8RC file_version=1.2}', 'G {}', 'K {}', 'V {}', 'S {}', 'E {}']
    for i in range(n):
        x, y = (i % 50) * 100, (i // 50) * 200
        lines.append('C {res.sym} %d %d 0 0 {name=R%d value=1k}' % (x, y, i))
        lines.append('N %d %d %d %d {lab=a%d}' % (x, y - 30, x, y - 60, i))
        lines.append('N %d %d %d %d {lab=b%d}' % (x, y + 30, x, y + 60, i))
    return '\n'.join(lines) + '\n'


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--root', type=Path, default=Path('/home/louis/Code/ihp-xschem-proto'))
    p.add_argument('--variant', default='free', help='uses install/<variant> and build/<variant>')
    p.add_argument('--sizes', type=int, nargs='*', default=[1000, 5000, 20000], help='resistor counts')
    p.add_argument('--existing', type=Path, nargs='*', default=[], help='.room files to edit as well (copied)')
    args = p.parse_args()
    root = args.root.resolve()
    install = root / 'install' / args.variant
    room = install / 'room'
    work = root / 'build' / args.variant / ('large-' + str(time.time_ns()))
    (work / 'tmp').mkdir(parents=True)
    # The converter reads symbols from Xschem's library path, as Xschem does.
    library = f'{install}/xschem/share/xschem/xschem_library/devices'
    env = dict(os.environ, HOME=str(work), TMPDIR=str(work / 'tmp'), XSCHEM_LIBRARY_PATH=library)
    probe = work / 'room_probe'
    run(['g++', '-std=c++17', '-O1', f'-I{room}/include/ROOM/src', f'-I{room}/include/ROOM/utils',
         f'-I{room}/include/ROOM/generated', HERE / 'room_probe.cpp', '-o', probe,
         room / 'lib/libroom_utils.a', room / 'lib/libroom.a', '-lcapnp', '-lkj', '-lcrypto', '-lz'], env, work)
    rc = work / 'xschemrc'
    rc.write_text(f'''set XSCHEM_LIBRARY_PATH {{{library}}}
set XSCHEM_TMP_DIR {{{work}/tmp}}
set xschem_execute_scripts no
set autotrim_wires 0
''')
    binary = install / 'xschem/bin/xschem'
    gui = ['xvfb-run', '-a', binary, '-r', '--rcfile', rc, '--preinit', 'set xschem_execute_scripts no']
    cases = []
    for n in args.sizes:
        case = work / f'r{n}'
        case.mkdir()
        (case / f'r{n}.sch').write_text(schematic(n))
        run([probe, 'make', case / f'r{n}.sch', case / f'r{n}.room'], env, case)
        cases.append((f'{n} resistors, {2 * n} wires', case / f'r{n}.room'))
    for i, existing in enumerate(args.existing):
        case = work / f'existing{i}'
        case.mkdir()
        shutil.copy(existing, case / existing.name)
        cases.append((f'existing {existing}', case / existing.name))
    for label, document in cases:
        case = document.parent
        (case / 'after').mkdir()
        (case / 'edit.tcl').write_text(EDIT)
        before = case / 'before.spice'
        out = run(gui + ['--script', case / 'edit.tcl', document], dict(env, PROTO_BEFORE=str(before)), case)
        saved = next(line for line in out.splitlines() if line.startswith('SAVED'))
        instances = int(re.search(r'instances=(\d+)', saved).group(1))
        slowest = max(int(ms) for ms in re.findall(r'save\d=(\d+)ms', saved))
        if slowest > save_limit_ms(instances):
            raise RuntimeError(f'{label}: a save took {slowest} ms, limit {save_limit_ms(instances):.0f} ms; see {case}')
        run([binary, '-x', '-r', '--rcfile', rc, '-n', '-s', '-q', '-o', case / 'after', document], env, case, check=False)
        after = case / 'after' / (document.stem + '.spice')
        if not after.exists():
            raise RuntimeError(f'{label}: saved file does not reopen; see {case}')
        if netlist(before) != netlist(after):
            raise RuntimeError(f'{label}: netlist differs after reopen; see {case}')
        print(f'PASS {label}: two saves, reopen netlist identical ({len(netlist(before))} lines); {saved[6:]}')
    print(f'{len(cases)}/{len(cases)} PASS; artifacts: {work}')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('FAIL:', error, file=sys.stderr)
        sys.exit(1)
