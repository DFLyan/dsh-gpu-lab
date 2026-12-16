"""Offline SSH worker tests. Only temporary homes, mocks and local pipe fixtures."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


WORKER = Path(__file__).resolve().parents[1] / 'ssh_nodes.py'
SPEC = importlib.util.spec_from_file_location('ssh_nodes', WORKER)
nodes = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(nodes)


class TestSSHNodes(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.root = self.home / '.ssh'
        self.root.mkdir()
        self.config = self.root / 'config'

    def invoke(self, data):
        res = subprocess.run([sys.executable, '-IB', str(WORKER)],
                             env={'HOME': str(self.home), 'PATH': str(self.home)},
                             input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             check=True, timeout=5)
        self.assertFalse(res.stderr)
        return json.loads(res.stdout)

    def test_stdin(self):
        self.assertEqual(self.invoke(b'{"action":"aliases"}'), {'aliases': []})
        self.assertEqual(self.invoke(b'{'), {'error': 'invalid_request'})
        self.assertEqual(self.invoke(b' ' * 8193), {'error': 'invalid_request'})
        self.config.write_text('Host machine\n HostName 192.0.2.1\n User SECRET\n')
        self.assertEqual(self.invoke(b'{"action":"aliases"}'), {'aliases': ['machine']})
        self.assertEqual(self.invoke(b'{"action":"test","aliases":["absent"]}'), {'error': 'alias_not_found'})

    def test_literal_hosts_and_confined_includes(self):
        outside = self.home / 'outside'
        outside.mkdir()
        (outside / 'file').write_text('Host SECRET\n')
        (self.root / 'bad').symlink_to(outside)
        (self.root / 'file').symlink_to(outside / 'file')
        parts = self.root / 'parts'
        parts.mkdir()
        (parts / 'b.conf').write_text('Host b\n Include config\n')
        (parts / 'a.conf').write_text('Host a Alpha\nInclude ~/.ssh/other\n')
        (self.root / 'other').write_text('Host z\n')
        (self.root / 'a b').write_text('Host quoted\n')
        self.config.write_text(f'''# Host SECRET
Host = alpha "gpu-A" *.example !deny bad? gpu[0-3] -oops 192.0.2.1 # SECRET
  HostName SECRET
  IdentityFile ~/.ssh/SECRET
Match exec "ignored"
  ProxyCommand Host SECRET
Include=parts/*.conf
Include bad/* file ../outside/* {outside}/* b*/* "{self.root}/a b"
host=extra
Host "unfinished
''')
        with patch.object(nodes.subprocess, 'Popen', side_effect=AssertionError('no SSH during import')):
            self.assertEqual(nodes.read_aliases(self.home), ['alpha', 'gpu-A', 'a', 'z', 'b', 'quoted', 'extra'])

    def test_config_limits(self):
        self.config.write_bytes(b'#' * (nodes.MAX_FILE + 1))
        with self.assertRaisesRegex(nodes.Rejected, 'config_limit'):
            nodes.read_aliases(self.home)
        self.config.write_text('Include cfg0\n')
        for i in range(10):
            (self.root / f'cfg{i}').write_text(f'Include cfg{i+1}\n')
        with self.assertRaisesRegex(nodes.Rejected, 'config_limit'):
            nodes.read_aliases(self.home)

    def test_only_selected_existing_aliases(self):
        self.config.write_text('Host one two\n')
        with patch.object(nodes, 'capture') as capture:
            for selection in [[], 'one', ['two'] * 9, ['two', 'two'], ['one', 'absent'], ['-V'],
                              ['-oProxyCommand=x'], ['one;exit'], ['one\ntwo'], [None], ['a@b'], ['*']]:
                with self.assertRaises(nodes.Rejected):
                    nodes.run({'action': 'test', 'aliases': selection}, self.home)
            capture.assert_not_called()
            capture.return_value = (0, b'node-01\nNVIDIA Test\nNVIDIA Test\nNVIDIA Test-B\n')
            outcome = nodes.run({'action': 'test', 'aliases': ['two']}, self.home)
            self.assertEqual(outcome['results'], [dict(alias='two', host='node-01', ok=True, error='',
                gpus=[dict(name='NVIDIA Test', count=2), dict(name='NVIDIA Test-B', count=1)])])
            capture.assert_called_once()
            argv = capture.call_args[0][0]
            self.assertEqual(argv[-3:], ['--', 'two', nodes.REMOTE_CHECK])
            for option in ('StrictHostKeyChecking=yes', 'UpdateHostKeys=no', 'ControlPath=none',
                           'CheckHostIP=no', 'ClearAllForwardings=yes', 'ForwardAgent=no',
                           'PermitLocalCommand=no', 'BatchMode=yes', 'ControlMaster=no'):
                self.assertIn('-o' + option, argv)
            self.config.write_text('Host one\n')
            with self.assertRaisesRegex(nodes.Rejected, 'alias_not_found'):
                nodes.run({'action': 'test', 'aliases': ['two']}, self.home)
            capture.assert_called_once()

    def test_errors_do_not_echo_output(self):
        self.config.write_text('Host a b c d e f g\n')
        fixtures = {'a': (255, b'SECRET'), 'b': (127, b'SECRET'), 'c': (0, b'host\n'),
                    'd': (0, b'host\nSECRET\0\n'), 'e': FileNotFoundError('SECRET'), 'f': nodes.Rejected('timeout'),
                    'g': (0, b'host\nNo devices were found\n')}

        def fake(args):
            result = fixtures[args[-2]]
            if isinstance(result, Exception):
                raise result
            return result

        with patch.object(nodes, 'capture', side_effect=fake):
            results = nodes.run({'action': 'test', 'aliases': list(fixtures)}, self.home)['results']
        self.assertEqual([r['error'] for r in results], ['ssh_failed', 'gpu_unavailable', 'no_gpu',
                                                        'invalid_response', 'ssh_unavailable', 'timeout', 'no_gpu'])
        self.assertTrue(all(not r['ok'] and not r['gpus'] and not r['host'] for r in results))
        self.assertNotIn('SECRET', json.dumps(results))

    def test_capture_bounds_with_local_fixture_only(self):
        def local(source):
            return nodes.capture([sys.executable, '-IB', '-c', source])

        self.assertEqual(local("import sys;print('SECRET',file=sys.stderr);print('ok')"), (0, b'ok\n'))
        with self.assertRaisesRegex(nodes.Rejected, 'invalid_response'):
            local("print('X'*65536)")
        with patch.object(nodes, 'TIMEOUT', 0.15), self.assertRaisesRegex(nodes.Rejected, 'timeout'):
            local('import time;time.sleep(5)')


if __name__ == '__main__':
    unittest.main()
