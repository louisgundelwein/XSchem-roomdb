"""Fetch the pinned public fixtures into checkouts under one root, without changing existing ones.

Usage: fetch_public_sources.py [--root DIR] [--manifest public-corpus.json]
The default root is the folder holding this repository (the original sibling layout).
"""
import argparse
import json
from pathlib import Path
import subprocess


def run(*args):
    subprocess.run(args, check=True)


def fetch(manifest: dict, root: Path):
    root.mkdir(parents=True, exist_ok=True)
    for config in manifest['sources'] + manifest['symbol_dependencies']:
        target = root / config['checkout']
        if target.exists():
            actual = subprocess.check_output(['git', '-C', str(target), 'rev-parse', 'HEAD'], text=True).strip()
            if actual != config['revision']:
                raise RuntimeError(f'{target}: expected {config["revision"]}, found {actual}; existing checkout left untouched')
            continue
        run('git', 'init', '-q', str(target))
        run('git', '-C', str(target), 'remote', 'add', 'origin', config['repo'])
        run('git', '-C', str(target), 'fetch', '-q', '--depth=1', '--filter=blob:none', 'origin', config['revision'])
        if 'sparse' in config:
            # Tapeout and PDK repositories are mostly layout data; take only the schematic side.
            run('git', '-C', str(target), 'sparse-checkout', 'set', '--no-cone', *config['sparse'])
        run('git', '-C', str(target), 'checkout', '-q', '--detach', 'FETCH_HEAD')
    # CMOS5L shares device symbols via relative links to the SG13G2 sibling directory.
    link = root / 'ihp-sg13g2'
    if not link.exists() and not link.is_symlink():
        link.symlink_to('PDK/ihp-sg13g2', target_is_directory=True)
    if link.resolve() != (root / 'PDK/ihp-sg13g2').resolve():
        raise RuntimeError(f'{link}: unexpected symbol-library location; existing path left untouched')


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--manifest', type=Path, default=Path(__file__).with_name('public-corpus.json'))
    args = parser.parse_args()
    fetch(json.loads(args.manifest.read_text()), args.root.resolve())
    print(f'Pinned public fixtures and symbol libraries ready in {args.root}')


if __name__ == '__main__':
    main()
