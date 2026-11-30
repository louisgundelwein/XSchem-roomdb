#!/usr/bin/env python3
"""The reviewer converted-save harness, with exact identities, refusals and a fresh-process reopen."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys

# -I -S deliberately excludes this directory from sys.path.
import runpy
HERE = Path(__file__).resolve().parent
gate = runpy.run_path(str(HERE / "corpus_gate.py"))
sandbox_command = gate["sandbox_command"]
normalize = runpy.run_path(str(HERE / 'save_expectations.py'))['diagnostic']
SAVE = '''if {[catch {
if {$USER_CONF_DIR ne [file join $env(HOME) .xschem]} {error "Nonisolated USER_CONF_DIR"}
if {[info exists ::room_native_error]} {error $::room_native_error}
if {![string match *.room [xschem get schname]]} {error "not opened as ROOM"}
xschem save
if {[info exists ::room_native_error]} {error $::room_native_error}
if {[xschem get modified]} {error "still modified after save"}
} message]} {puts stderr "ERR $message"; exit 1}
exit 0
'''


def command(argv, env, cwd, log, *, args):
    wrapped = sandbox_command(argv, args.runtime, args.sources,
                              [args.sharedir, Path(argv[0])], log.parent, cwd, checkouts=args.checkouts)
    position = wrapped.index('--clearenv') + 1
    wrapped[position:position] = [item for key, value in env.items() for item in ('--setenv', key, value)]
    result = subprocess.run(wrapped, cwd=cwd, env=env, capture_output=True,
                            text=True, timeout=300, errors='strict')
    log.write_text(result.stdout + result.stderr)
    if result.returncode < 0 or result.returncode >= 128:
        raise RuntimeError(f'Tool died: {log}')
    return result.returncode, result.stdout + result.stderr


def net_records(probe, document, env, work, tag, args):
    status, output = command([probe, 'nets', document], env, work, work / f'{tag}.nets.log', args=args)
    if status:
        raise RuntimeError(f'ROOM probe failed: {work}/{tag}.nets.log')
    # Keep the multiset of exact net names, types and terminals; only storage ids differ.
    return sorted(line.split(' ', 2)[2] for line in output.splitlines())


def one(args, number, case):
    work = args.output / str(number)
    (work / 'tmp').mkdir(parents=True)
    source = args.sources / case['id']
    library = ':'.join(case['original']['library_path'])
    env = dict(PATH='/usr/bin', LC_ALL='C', TZ='UTC', HOME=str(work), TMPDIR=str(work / 'tmp'),
               XSCHEM_LIBRARY_PATH=library)
    document = work / (source.stem + '.room')
    status, output = command([args.build / 'install/room/bin/xschem_to_room', source, document],
                             env, source.parent, work / 'convert.log', args=args)
    if status:
        # The CLI returns 2 for reported import errors and 4 for exceptions
        # (reportFailures). The frozen case checks the exact code and diagnostic.
        if status not in (2, 4):
            raise RuntimeError(f'Unexpected converter exit {status}: {work}/convert.log')
        errors = [l for l in output.splitlines() if l.startswith(('error:', 'warning:'))]
        if not errors:
            raise RuntimeError(f'Converter refusal without diagnostic: {work}/convert.log')
        return {'id': case['id'], 'status': 'converter_refused', 'exit_code': status,
                'diagnostic': normalize(' '.join(errors))}
    before = net_records(args.probe, document, env, work, 'before', args)
    rc, script = work / 'xschemrc', work / 'save.tcl'
    rc.write_text(f'set XSCHEM_LIBRARY_PATH {{{library}}}\nset XSCHEM_TMP_DIR {{{work}/tmp}}\n'
                  'set xschem_execute_scripts no\nset autotrim_wires 0\n')
    script.write_text(SAVE)
    xschem = args.build / 'install/xschem/bin/xschem'
    for tag in ('save', 'reopen'):
        # Each invocation starts a new editor reading the persisted .room, never native .sch.
        status, output = command([xschem, '-x', '-q', '-r', '--rcfile', rc,
                                  '--preinit', 'set xschem_execute_scripts no', '--script', script, document],
                                 env, source.parent, work / f'{tag}.log', args=args)
        if status:
            if status != 1:
                raise RuntimeError(f'Unexpected editor exit {status}: {work}/{tag}.log')
            errors = [l for l in output.splitlines() if l.startswith('ERR ')]
            return {'id': case['id'], 'status': 'open_refused' if tag == 'save' else 'reopen_failed',
                    'diagnostic': normalize(' '.join(errors))}
        after = net_records(args.probe, document, env, work, tag, args)
        if before != after:
            return {'id': case['id'], 'status': 'nets_changed', 'stage': tag,
                    'before': before, 'after': after}
    return {'id': case['id'], 'status': 'saved'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('build', 'sources', 'results', 'output'):
        parser.add_argument('--' + option, type=Path, required=True)
    parser.add_argument('--workers', type=int, default=2)
    args = parser.parse_args()
    for option in ('build', 'sources', 'results', 'output'):
        setattr(args, option, getattr(args, option).resolve())
    args.output.mkdir()
    args.probe = args.build / 'editor-results/room_probe'
    if not args.probe.is_file():
        raise RuntimeError('Run the focused editor suite first to build the independent ROOM probe')
    manifest = json.loads(gate['DEFAULT_MANIFEST'].read_text())
    args.checkouts = tuple(gate['check_sources'](manifest, args.sources))
    args.sharedir = args.build / 'install/xschem/share/xschem'
    tools = gate['Tools'](args.sources, args.build / 'install/xschem/bin/xschem',
                          args.sharedir, args.build / 'install/room/bin', 300)
    args.runtime = gate['system_runtime_hashes'](tools, ['xschem_to_room'], (args.probe,))
    reports = json.loads(args.results.read_text())['cases']
    expected = json.loads((HERE / 'room-save-expected.json').read_text())['cases']
    cases = [c for c in reports if c['status'] in ('pass', 'pass_in_context')]
    identities = [c['id'] for c in cases]
    if len(set(identities)) != len(identities) or set(identities) != set(expected):
        raise RuntimeError(f'ROOM save input set differs: missing={set(expected)-set(identities)}, '
                           f'extra={set(identities)-set(expected)}')
    with ThreadPoolExecutor(args.workers) as pool:
        results = list(pool.map(lambda item: one(args, *item), enumerate(cases)))
    failures = [r for r in results if {k: v for k, v in r.items() if k != 'id'} != expected[r['id']]]
    (args.output / 'results.json').write_text(json.dumps({'cases': results, 'failures': failures}, indent=2) + '\n')
    for failure in failures:
        print(json.dumps(failure), file=sys.stderr)
    print(f'ROOM save: {len(results)} exact identities, {len(failures)} unexpected outcomes; {args.output}')
    return int(bool(failures))


if __name__ == '__main__':
    sys.exit(main())
