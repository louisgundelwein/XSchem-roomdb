"""Construct a filesystem from pinned runtime files, vetted inputs and disposable case output."""
import atexit
from functools import cache
from pathlib import Path
import shutil
import subprocess
import tempfile


@cache
def vetted_tree(root: Path) -> Path:
    """Snapshot a public input tree without repository metadata or escaping symbolic links."""
    root = root.resolve(strict=True)
    for path in root.rglob('*'):
        if '.git' in path.relative_to(root).parts:
            continue
        if path.is_symlink() and not path.resolve().is_relative_to(root):
            raise ValueError(f'Input symlink escapes vetted tree: {path}')
    temporary = tempfile.TemporaryDirectory(prefix='xschem-vetted-')
    atexit.register(temporary.cleanup)
    snapshot = Path(temporary.name) / 'input'
    shutil.copytree(root, snapshot, symlinks=True, ignore=shutil.ignore_patterns('.git'))
    return snapshot


@cache
def public_sources(root: Path, members: tuple[str, ...]) -> Path:
    """Expose tracked public checkout files only, excluding unrelated siblings and ignored files."""
    if not members:
        raise ValueError('An explicit public checkout inventory is required')
    temporary = tempfile.TemporaryDirectory(prefix='xschem-public-')
    atexit.register(temporary.cleanup)
    snapshot = Path(temporary.name)
    allowed = [(root / member).resolve(strict=True) for member in members]
    if any(path == root or not path.is_relative_to(root) for path in allowed):
        raise ValueError('Public checkout escapes source root')
    for member in members:
        checkout = root / member
        result = subprocess.run(['/usr/bin/git', '-c', 'core.fsmonitor=false', '-C', str(checkout),
                                 'ls-files', '--cached', '-t', '-z'], check=True, capture_output=True,
                                env={'PATH': '/usr/bin', 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null'})
        for entry in result.stdout.decode().split('\0'):
            if not entry:
                continue
            status, name = entry.split(' ', 1)
            source = checkout / name
            # Sparse checkouts intentionally omit skip-worktree entries. All materialized inputs stay.
            if status == 'S' and not source.exists() and not source.is_symlink():
                continue
            if not any(source.resolve().is_relative_to(path) for path in allowed):
                raise ValueError(f'Public input escapes vetted checkouts: {source}')
            target = snapshot / member / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if source.is_symlink():
                target.symlink_to(source.readlink())
            else:
                shutil.copy2(source, target)
    # The corpus's one documented cross-checkout symbol alias; no other root entries are exposed.
    alias = root / 'ihp-sg13g2'
    if alias.is_symlink():
        if alias.readlink() != Path('PDK/ihp-sg13g2') or 'PDK' not in members:
            raise ValueError('Unexpected public symbol alias')
        (snapshot / 'ihp-sg13g2').symlink_to('PDK/ihp-sg13g2')
    return snapshot


@cache
def runtime_tree(files: tuple[str, ...]) -> Path:
    """Copy the explicit inventory once, avoiding thousands of per-file bubblewrap mounts."""
    temporary = tempfile.TemporaryDirectory(prefix='xschem-runtime-')
    atexit.register(temporary.cleanup)
    root = Path(temporary.name)
    for name in files:
        source = Path(name).resolve(strict=True)
        target = root / name.lstrip('/')
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        shutil.copymode(source, target)
    return root


def command(argv, runtime: dict, sources: Path, inputs: list[Path], work: Path,
            cwd: Path, overlay=None, *, checkouts: tuple[str, ...]) -> list[str]:
    """Only `work` is writable; no host root, home, credentials, network or inherited env."""
    work = work.resolve(strict=True)
    sources = sources.resolve(strict=True)
    if work == sources or work.is_relative_to(sources) or sources.is_relative_to(work):
        raise ValueError('Disposable output and public sources must be separate trees')
    wrapped = ['bwrap', '--unshare-all', '--die-with-parent', '--new-session', '--clearenv',
               '--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp',
               '--symlink', 'usr/bin', '/bin']
    files = set(runtime['files'])
    files.update('/usr/bin/' + name for name in runtime['commands'])
    files.update(item['path'] for item in runtime['commands'].values())
    files.update(path for tree in runtime['trees'].values() for path in tree)
    # These directories contain only inventoried files, never entire host directories.
    runtime_root = runtime_tree(tuple(sorted(files)))
    for name in ('usr', 'lib', 'lib64', 'etc'):
        tree = runtime_root / name
        if tree.exists():
            wrapped += ['--ro-bind', str(tree), '/' + name]
    for name in ('lib', 'lib64'):
        if not (runtime_root / name).exists():
            wrapped += ['--symlink', 'usr/' + name, '/' + name]
    for name in sorted(files):
        if Path(name).parts[1] not in ('usr', 'lib', 'lib64', 'etc'):
            wrapped += ['--ro-bind', str(runtime_root / name.lstrip('/')), name]
    wrapped += ['--ro-bind', str(public_sources(sources, checkouts)), str(sources)]
    for path in inputs:
        path = path.absolute()
        if path.is_relative_to(sources) or path.is_relative_to(work):
            continue
        source = vetted_tree(path) if path.is_dir() else path.resolve(strict=True)
        wrapped += ['--ro-bind', str(source), str(path)]
    wrapped += ['--bind', str(work), str(work)]
    if overlay:
        wrapped += ['--ro-bind', str(overlay[0]), str(overlay[1])]
    return wrapped + ['--chdir', str(cwd), '--', *map(str, argv)]
