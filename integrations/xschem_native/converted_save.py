#!/usr/bin/env python3
"""Converted corpus schematics stay as converted through a plain save in Xschem.

For every schematic the corpus gate found eligible (its results.json), in place and with the
library path the gate's reference run used: xschem_to_room converts it, Xschem opens the .room and
saves it without an edit, and the ROOM nets (name, type, points) must be the same before and after.
Files the converter refuses and files Xschem refuses to open as ROOM are listed with their reason.
Also counted: converted files holding nets of pins alone (one term, the converter's new nets).

  converted_save.py --root <runtime> --variant <v> --sources <pinned corpus sources>
                    --results <gate results folder> [--workers N]
"""
import argparse
import collections
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

SAVE = '''if {[catch {
if {[info exists ::room_native_error]} { error $::room_native_error }
if {![string match *.room [xschem get schname]]} { error "not opened as ROOM: [xschem get schname]" }
xschem save
if {[info exists ::room_native_error]} { error $::room_native_error }
if {[xschem get modified]} { error "still modified after save" }
} message]} { puts stderr "ERR $message"; exit 1 }
exit 0
'''


def nets(probe, path, env):
    """ROOM nets as (name, type, points) lines; ids are left out (the first save stores them)."""
    out = subprocess.run([probe, 'nets', path], env=env, capture_output=True, text=True, check=True).stdout
    return sorted(line.split(' ', 2)[2] for line in out.splitlines())


def one(ctx, number, case):
    source = ctx.sources / case['id']
    work = ctx.work / str(number)
    (work / 'tmp').mkdir(parents=True)
    library = ':'.join(case['original']['library_path'])
    env = dict(os.environ, HOME=str(work), TMPDIR=str(work / 'tmp'), XSCHEM_LIBRARY_PATH=library)
    result = {'id': case['id']}
    document = work / (source.stem + '.room')
    converted = subprocess.run([ctx.converter, source, document], cwd=source.parent, env=env, capture_output=True, text=True)
    if converted.returncode:
        result['converter'] = ' '.join(l for l in (converted.stdout + converted.stderr).splitlines() if 'rror' in l)[:400]
        return result
    before = nets(ctx.probe, document, env)
    result['pin_nets'] = sum(1 for line in before if len(line.split(' ')) == 3)  # name type point: one term
    rc = work / 'xschemrc'
    rc.write_text(f'set XSCHEM_LIBRARY_PATH {{{library}}}\nset XSCHEM_TMP_DIR {{{work}/tmp}}\n'
                  'set xschem_execute_scripts no\nset autotrim_wires 0\n')
    script = work / 'save.tcl'
    script.write_text(SAVE)
    # Xschem's user conf folder is compiled in and shared; parallel runs would race on its
    # recent_files, so each run sees a private one there.
    (work / 'user-conf').mkdir()
    saved = subprocess.run(['bwrap', '--dev-bind', '/', '/', '--bind', work / 'user-conf', ctx.user_conf, '--',
                            ctx.xschem, '-x', '-q', '-r', '--rcfile', rc, '--preinit', 'set xschem_execute_scripts no',
                            '--script', script, document], cwd=source.parent, env=env, capture_output=True, text=True,
                           timeout=300)
    if saved.returncode:
        result['open'] = ' '.join(l for l in saved.stderr.splitlines() if l.startswith('ERR'))[:400] or saved.stderr[-400:]
        return result
    after = nets(ctx.probe, document, env)
    result['unchanged'] = before == after
    if before != after:
        result['added'] = sorted(set(after) - set(before))[:10]
        result['removed'] = sorted(set(before) - set(after))[:10]
    return result


def reason(message):
    """A refusal grouped by kind: the text after the instance or point that names it."""
    for kind in ('not found', 'Tcl expression', 'generator command', 'Bus tap', 'expression', 'short', 'cross',
                 'Graph boxes', 'subcircuits are unsupported', 'Embedded symbols'):
        if kind in message:
            return kind
    return re.sub(r'\d+', 'N', message)[:90]


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--root', type=Path, required=True)
    p.add_argument('--variant', required=True)
    p.add_argument('--sources', type=Path, required=True, help='pinned corpus sources folder')
    p.add_argument('--results', type=Path, required=True, help='corpus gate results folder (results.json)')
    p.add_argument('--workers', type=int, default=8)
    args = p.parse_args()
    root = args.root.resolve()
    install = root / 'install' / args.variant
    room = install / 'room'
    if not args.sources.is_dir():
        sys.exit(f'sources folder not found: {args.sources}')
    ctx = argparse.Namespace(sources=args.sources.resolve(), converter=root / 'build' / args.variant / 'room/xschem_to_room',
                             xschem=install / 'xschem/bin/xschem', user_conf=root / 'build' / args.variant / 'user-conf',
                             work=root / 'build' / args.variant / ('converted-save-' + str(time.time_ns())))
    ctx.work.mkdir(parents=True)
    ctx.probe = ctx.work / 'room_probe'
    subprocess.run(['g++', '-std=c++17', '-O1', f'-I{room}/include/ROOM/src', f'-I{room}/include/ROOM/utils',
                    f'-I{room}/include/ROOM/generated', Path(__file__).with_name('room_probe.cpp'), '-o', ctx.probe,
                    room / 'lib/libroom_utils.a', room / 'lib/libroom.a', '-lcapnp', '-lkj', '-lcrypto', '-lz'], check=True)
    cases = [c for c in json.load(open(args.results / 'results.json'))['cases'] if c.get('status') in ('pass', 'pass_in_context')]
    with ThreadPoolExecutor(args.workers) as pool:
        results = list(pool.map(lambda nc: one(ctx, *nc), enumerate(cases)))
    (ctx.work / 'results.json').write_text(json.dumps(results, indent=1) + '\n')
    converted = [r for r in results if 'converter' not in r]
    opened = [r for r in converted if 'open' not in r]
    changed = [r for r in opened if not r['unchanged']]
    print(f'{len(results)} eligible; converted {len(converted)}; refused by the converter {len(results) - len(converted)}')
    for kind, n in collections.Counter(reason(r['converter']) for r in results if 'converter' in r).most_common():
        print(f'  converter refused ({kind}): {n}')
    print(f'converted files with nets of pins alone: {sum(1 for r in converted if r["pin_nets"])} '
          f'({sum(r["pin_nets"] for r in converted)} nets)')
    print(f'opened and saved as ROOM {len(opened)}; refused to open {len(converted) - len(opened)}; '
          f'with pin nets among the saved: {sum(1 for r in opened if r["pin_nets"])} ({sum(r["pin_nets"] for r in opened)} nets)')
    for kind, n in collections.Counter(reason(r['open']) for r in converted if 'open' in r).most_common(8):
        print(f'  open refused ({kind}): {n}')
    print(f'nets changed by a plain save: {len(changed)}')
    for r in changed[:20]:
        print(f'  {r["id"]}: added {r["added"][:3]} removed {r["removed"][:3]}')
    print(f'artifacts: {ctx.work}')
    sys.exit(1 if changed else 0)


if __name__ == '__main__':
    main()
