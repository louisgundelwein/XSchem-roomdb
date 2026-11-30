#!/usr/bin/env python3
"""Open-equivalence check: for each flat .sch, the SPICE netlist Xschem writes from the .sch must
equal the netlist it writes from the same design converted to .room, up to one bijective renaming
of Xschem's anonymous netN names (their numbers follow object order). Designs ROOM refuses to open
(hierarchy, generators, ...) or the converter refuses (a symbol it cannot resolve) are listed with
their reason; any other failure fails the run.
Known limit: KNOWN_DIFFERENCES below.
"""
import argparse
import os
import re
from pathlib import Path
import shutil
import sys
import time

from structural import netlist, run


def canonical(path):
    """Netlist lines without sch_path; anonymous netN renamed in order of first use."""
    names = {}
    def rename(match):
        return names.setdefault(match.group(), f'net{len(names) + 1}')
    return [re.sub(r'(?<![^\s(,])net[0-9]+(?![^\s),])', rename, line) for line in netlist(path)]

HERE = Path(__file__).parent

# Accepted differences, by file name: reason, then the lines only in the .sch and only in the .room
# netlist (canonical names). A pin exactly on a wire crossing is a short Xschem reports itself; compact
# ROOM storage (optimizePaths, unordered_map) reorders wires and Xschem puts the pin on the first wire
# group by index: R9's top pin joins RA's net from .sch but RB's from .room (R9 names net1 first, so
# the change shows on RA and RB). Any other difference fails; if one becomes identical, say so.
KNOWN_DIFFERENCES = {
    'crossing_pin.sch': ('pin on a wire crossing (signal_short): compact ROOM save changes wire order',
                         ['RA net1 GND 1k', 'RB VDD net2 2k'], ['RA net2 GND 1k', 'RB VDD net1 2k']),
}


def difference(a, b):
    """Lines only in a and only in b, each in order."""
    return [l for l in a if l not in b], [l for l in b if l not in a]


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--root', type=Path, default=Path('/home/louis/Code/ihp-xschem-proto'))
    p.add_argument('--variant', default='free', help='uses install/<variant> and build/<variant>')
    p.add_argument('inputs', nargs='*', type=Path,
                   help='.sch files (default: fixtures/*.sch and xschem_library/examples/*.sch)')
    args = p.parse_args()
    root = args.root.resolve()
    install = root / 'install' / args.variant
    room = install / 'room'
    inputs = args.inputs or sorted(HERE.glob('fixtures/*.sch')) + sorted(
        (HERE / '../../xschem-src/xschem_library/examples').resolve().glob('*.sch'))
    work = root / 'build' / args.variant / ('roundtrip-' + str(time.time_ns()))
    (work / 'tmp').mkdir(parents=True)
    # The converter reads symbols from Xschem's library path, as Xschem does. Only devices are
    # installed: the examples and the libraries they use come from the source tree.
    tree = (HERE / '../../xschem-src/xschem_library').resolve()
    library = ':'.join([f'{install}/xschem/share/xschem/xschem_library/devices', str(tree / 'examples')] +
                       sorted(str(d) for d in tree.iterdir() if d.is_dir() and d.name not in ('devices', 'examples')))
    env = dict(os.environ, HOME=str(work), TMPDIR=str(work / 'tmp'), XSCHEM_LIBRARY_PATH=library)
    probe = work / 'room_probe'
    run(['g++', '-std=c++17', '-O1', f'-I{room}/include/ROOM/src', f'-I{room}/include/ROOM/utils',
         f'-I{room}/include/ROOM/generated', HERE / 'room_probe.cpp', '-o', probe,
         room / 'lib/libroom_utils.a', room / 'lib/libroom.a', '-lcapnp', '-lkj', '-lcrypto', '-lz'], env, work)
    rc = work / 'xschemrc'
    rc.write_text(f'''set XSCHEM_LIBRARY_PATH {{{library}}}
set XSCHEM_TMP_DIR {{{work}/tmp}}
set xschem_execute_scripts no
''')
    xschem = [install / 'xschem/bin/xschem', '-x', '-r', '--rcfile', rc, '-n', '-s', '-q']
    same, refused, known = 0, [], []
    for source in inputs:
        case = work / source.stem
        (case / 'sch').mkdir(parents=True)
        (case / 'room').mkdir()
        shutil.copy(source, case / source.name)
        document = case / (source.stem + '.room')
        status, out = run([probe, 'make', case / source.name, document], env, case, check=False)
        if status:
            # The converter refuses symbols it cannot resolve as Xschem would; anything else fails.
            if not re.search(r'symbol .* not found|Tcl expression|generator command|Bus tap|only Xschem can evaluate', out):
                print(out)
                raise RuntimeError(f'{source.name}: conversion failed')
            refused.append((source.name, 'converter: ' + out.strip().splitlines()[-1][:150]))
            continue
        run(xschem + ['-o', case / 'sch', case / source.name], env, case, check=False)
        status, out = run(xschem + ['-o', case / 'room', document], env, case, check=False)
        reason = next((line for line in out.splitlines() if 'ROOM' in line and ('Cannot' in line or 'require' in line)), None)
        if reason:
            refused.append((source.name, reason[:160]))
            continue
        a, b = case / 'sch' / (source.stem + '.spice'), case / 'room' / (source.stem + '.spice')
        if not a.exists() or not b.exists():
            raise RuntimeError(f'{source.name}: no netlist (sch={a.exists()} room={b.exists()}); see {case}')
        if canonical(a) != canonical(b) and source.name in KNOWN_DIFFERENCES:
            if difference(canonical(a), canonical(b)) != KNOWN_DIFFERENCES[source.name][1:]:
                import difflib
                print('\n'.join(difflib.unified_diff(canonical(a), canonical(b), '.sch', '.room', lineterm='')))
                raise RuntimeError(f'{source.name}: netlist from .room differs from .sch beyond the known difference')
            known.append(source.name)
            continue
        if canonical(a) != canonical(b):
            import difflib
            print('\n'.join(difflib.unified_diff(canonical(a), canonical(b), '.sch', '.room', lineterm='')))
            raise RuntimeError(f'{source.name}: netlist from .room differs from .sch')
        if source.name in KNOWN_DIFFERENCES:
            raise RuntimeError(f'{source.name}: listed as known difference but now identical; remove it from KNOWN_DIFFERENCES')
        print(f'PASS {source.name}: .sch and .room netlists identical ({len(netlist(a))} lines)')
        same += 1
    for name, reason in refused:
        print(f'REFUSED {name}: {reason}')
    for name in known:
        print(f'KNOWN DIFFERENCE {name}: {KNOWN_DIFFERENCES[name][0]}')
    print(f'{same} identical, {len(refused)} refused (conversion or open), {len(known)} known difference, 0 other differ; '
          f'artifacts: {work}')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('FAIL:', error, file=sys.stderr)
        sys.exit(1)
