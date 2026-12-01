"""Behavioral checks for public-fixture fetch boundaries and the real bubblewrap filesystem."""
import json
from pathlib import Path
import re
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
fetch = runpy.run_path(str(HERE / 'fetch_public_sources.py'))
sandbox = runpy.run_path(str(HERE / 'sandbox.py'))


class FetchTests(unittest.TestCase):
    def test_all_destinations_checked_before_any_fetch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'fixtures'
            outside = Path(directory) / 'private'
            outside.mkdir()
            root.mkdir()
            (root / 'escape').symlink_to(outside, target_is_directory=True)
            for checkout in ('../private/new', str(outside / 'new'), 'escape/new', '.', ''):
                with self.subTest(checkout=checkout), patch('subprocess.run') as run:
                    manifest = {'sources': [{'checkout': 'valid'}, {'checkout': checkout}],
                                'symbol_dependencies': []}
                    with self.assertRaises(ValueError):
                        fetch['fetch'](manifest, root)
                    run.assert_not_called()
                    self.assertFalse((root / 'valid').exists())
            self.assertEqual(fetch['destination'](root, 'project/schematics'), root / 'project/schematics')

    def test_input_symlink_escape_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'public'
            root.mkdir()
            (root / 'escape').symlink_to('/etc/passwd')
            with self.assertRaises(ValueError):
                sandbox['vetted_tree'](root)


class SandboxTests(unittest.TestCase):
    def test_no_host_reads_or_writes_and_disposable_output_works(self):
        # A tiny real runtime closure keeps this check independent of ROOM or private sources.
        shell = Path('/usr/bin/sh')
        ldd = subprocess.check_output(['ldd', str(shell)], text=True)
        files = re.findall(r'(?:=>\s+|^\s*)(/\S+)\s+\(', ldd, re.MULTILINE)
        runtime = {'commands': {'sh': {'path': str(shell.resolve())}}, 'trees': {},
                   'files': {name: '' for name in files}}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sources, work = root / 'public', root / 'work'
            sources.mkdir(); work.mkdir()
            secret = root / 'private-canary'
            secret.write_text('must stay private')
            project = sources / 'project'
            project.mkdir()
            (project / 'ordinary').write_text('public fixture')
            subprocess.run(['git', 'init', '-q', str(project)], check=True)
            subprocess.run(['git', '-C', str(project), 'add', 'ordinary'], check=True)
            (project / 'ignored-secret').write_text('private')
            (sources / 'private-sibling').write_text('private')
            script = '''set -eu
[ ! -e "$1" ]
[ ! -e "$2/project/.git/config" ]
[ ! -e "$2/project/ignored-secret" ]
[ ! -e "$2/private-sibling" ]
[ ! -e /etc/passwd ]
[ ! -e "$4/.ssh" ]
[ -z "${CORPUS_SECRET+x}" ]
[ -r "$2/project/ordinary" ]
if echo changed > "$2/project/ordinary"; then exit 10; fi
if echo changed > /usr/bin/sh; then exit 11; fi
printf disposable > "$3/output"
# Network namespace has only its own loopback interface.
while IFS= read -r line; do case "$line" in *eth*|*wlan*) exit 12;; esac; done < /proc/net/dev
'''
            command = sandbox['command'](['/bin/sh', '-c', script, 'sh', str(secret), str(sources), str(work), str(Path.home())],
                                          runtime, sources, [], work, sources, checkouts=('project',))
            result = subprocess.run(command, text=True, capture_output=True,
                                    env={'PATH': '/usr/bin', 'CORPUS_SECRET': 'private'}, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((work / 'output').read_text(), 'disposable')
            self.assertEqual(secret.read_text(), 'must stay private')
            self.assertEqual((project / 'ordinary').read_text(), 'public fixture')


if __name__ == '__main__':
    unittest.main()
