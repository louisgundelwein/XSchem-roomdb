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


def destination(root: Path, checkout: str) -> Path:
    """Reject absolute paths, traversal and symlinks escaping the chosen fixture root."""
    relative = Path(checkout)
    if relative.is_absolute() or not relative.parts or '..' in relative.parts:
        raise ValueError(f'Unsafe manifest checkout: {checkout!r}')
    target = root / relative
    if target.resolve() == root or not target.resolve().is_relative_to(root):
        raise ValueError(f'Manifest checkout escapes fixture root: {checkout!r}')
    return target


def fetch(manifest: dict, root: Path):
    root = root.resolve()
    configs = manifest['sources'] + manifest['symbol_dependencies']
    targets = [destination(root, config['checkout']) for config in configs]
    # Validate the entire manifest and the compatibility link before any git/filesystem writes.
    for i, target in enumerate(targets):
        if any(target.resolve().is_relative_to(other.resolve()) or other.resolve().is_relative_to(target.resolve())
               for other in targets[:i]):
            raise ValueError(f'Overlapping manifest destinations: {target}')
    link = destination(root, 'ihp-sg13g2')
    library = destination(root, 'PDK/ihp-sg13g2')
    if (link.exists() or link.is_symlink()) and link.resolve() != library.resolve():
        raise ValueError(f'Unexpected symbol-library location: {link}')
    root.mkdir(parents=True, exist_ok=True)
    for config, target in zip(configs, targets):
        destination(root, config['checkout'])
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
