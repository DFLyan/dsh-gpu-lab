"""Offline GPU ownership and attribution checks. Never inspect the host's /proc."""
import os
import runpy
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
probe = runpy.run_path(str(ROOT / 'probe.py'))['probe']
attach = runpy.run_path(str(ROOT / 'lab.py'))['attach_titles']


def uid_row(uid):
    return 'Uid:\t' + '\t'.join([str(uid)] * 4) + '\n'


def mock_query(key, _fields):
    if key == 'gpu':
        return [['0', 'A', 'GPU', '512', '1024', '50', '35']]
    assert key == 'compute-apps'
    return [('A', str(pid)) for pid in range(51, 57)]


with tempfile.TemporaryDirectory() as directory:
    proc = Path(directory)
    for pid in (42, 51, 52, 53, 54, 55, 56):
        base = proc / str(pid)
        base.mkdir()
        if pid != 53:
            (base / 'status').write_text(uid_row(1002 if pid in (42, 52) else 1001))
        (base / 'stat').write_text(f'{pid} (worker) S 42 ' + '0 ' * 17 + '100')
        (base / 'cmdline').write_bytes(b'torchrun\0' if pid == 42 else b'python\0worker.py\0')
    (proc / '54/status').write_text('Uid: 1001 1001\n')
    (proc / '55/status').write_text('Uid: 1001 1002 1001 1001\n')
    read_bytes = Path.read_bytes
    reads = []

    def tracked(path):
        reads.append(path)
        if path == proc / '56/stat' and reads.count(path) == 2:
            return read_bytes(path).replace(b'100', b'200')  # PID was reused
        return read_bytes(path)

    with patch.dict(probe.__globals__, PROC=proc, query=mock_query, cmd=lambda *_: ''), \
            patch.object(os, 'geteuid', return_value=1001), patch.object(Path, 'read_bytes', tracked):
        result = probe()
        card, = result['cards']
        assert card['pids'] == list(range(51, 57))
        assert card['external'] == 2 and card['unknown'] == 3
        job, = result['jobs']
        assert job['pids'] == ['51'] and job['parent'] == '51' and job['ownAccount'] is True
        assert all(path.name == 'status' for path in reads if path.parent.name in ('42', '52', '53', '54', '55'))
        with patch.object(os, 'geteuid', return_value=1002):
            remote, = probe()['jobs']
            assert remote['pids'] == ['52'] and remote['parent'] == '42'

plan = dict(id='123456789abc', name='test', vm='node', status='queued', gpus=[0, 1])
worker = dict(name='worker', plan_hint=plan['id'], plan_id=plan['id'])
for marker in ({}, {'ownAccount': False}, {'ownAccount': 1}, {'ownAccount': 'true'}, {'ownAccount': True}):
    for jobs in ([dict(worker, gpus=[0, 1], **marker)],
                 [dict(worker, gpus=[0], arm='A', ownAccount=True), dict(worker, gpus=[1], arm='B', **marker)]):
        host = dict(vm='node', jobs=jobs)
        task, = attach({'node': host}, [plan])
        verified = marker.get('ownAccount') is True
        assert task['status'] == ('running' if verified else 'queued')
        assert len(host['jobs']) == len(jobs) - int(not verified)
        assert all(('plan_id' in row) == verified for row in host['jobs'])
        assert plan['status'] == 'queued'
print('Offline account checks passed: per-node UID, mixed occupancy, PID reuse, private metadata and plan arms')
