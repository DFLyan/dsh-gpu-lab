"""Offline tests. No host GPU, live database or SSH session is used."""
import concurrent.futures
import json
import os
import runpy
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent


def verify(home):
    lab = runpy.run_path(str(HERE / 'lab.py'))
    config, run = lab['config'], lab['run']
    assert lab['DB'].is_relative_to(home) and list(config()) == ['local']
    path = home / 'custom.json'
    os.environ['DSH_GPU_LAB_CONFIG'] = str(path)
    for bad in [{'id': 'x', 'ssh': '-oProxyCommand=x'}, {'id': 'x', 'ssh': 'user@x'},
                {'id': 'x', 'roots': ['/']}, {'id': 'x', 'roots': ['../data']}]:
        path.write_text(json.dumps({'hosts': [bad]}))
        try:
            config()
        except lab['Invalid']:
            continue
        raise AssertionError('invalid config accepted')
    roots = home / 'runs'
    nodes = [{'id': 'local', 'roots': [str(roots)]}, {'id': 'node2', 'ssh': 'gpu-box'},
             {'id': 'node3', 'ssh': 'n-3'}]
    path.write_text(json.dumps({'hosts': nodes}))
    cards = [dict(i=i, pids=[], locked=False, used=1, util=0) for i in range(12)]
    data = dict(at=time.time(), warnings=[], cards=cards, jobs=[])

    def call(action, session='s', **args):
        return run(dict(action=action, **args), session)

    def simulate(args, input, **kwargs):
        compile(input, '<probe>', 'exec')
        if args[0] == 'ssh':
            assert args[-2] in ('gpu-box', 'n-3') and '-oStrictHostKeyChecking=yes' in args
        return json.dumps(data).encode()

    with patch('subprocess.check_output', side_effect=simulate):
        assert [m['vm'] for m in call('snapshot')['hosts']] == list(config())
        a = call('register', name='a', vm='node2', gpus=[0, 10], status='queued')['id']
        b = call('register', name='b', vm='node2', gpus=[10, 11], status='queued', depends=[a])['id']
        assert not call('check', id=b)['clear']
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda s: call('reserve', s, id=a, ttl=1), 'ABCD'))
        assert sum(bool(r.get('until')) for r in results) == 1
        with patch('time.time', return_value=time.time() + 65):
            assert not call('query', id=a)[0]['until']
            call('complete', id=a)
        assert call('check', id=b)['clear']
        cards[11]['locked'] = True
        assert not call('reserve', id=b)['reserved']
        call('update', id=b, gpus=[99])
        assert not call('check', id=b)['clear']
        call('update', id=b, gpus=[3])
        data['warnings'] = ['unknown']
        assert not call('reserve', id=b)['reserved']
        data['warnings'] = []
        assert call('reserve', id=b)['until'] and not call('cancel', id=b)['until']

    proc = home / 'proc'
    probe = runpy.run_path(str(HERE / 'probe.py'))['probe']
    folder = roots / 'output/checkpoint-2'
    folder.mkdir(parents=True)
    (folder / 'trainer_state.json').write_text('{"global_step":2,"max_steps":10,"log_history":[{"loss":0.6}]}')
    log = roots / 'train.log'
    log.write_text('SECRET | 3/10 [00:06<00:14, 2.00s/it]')
    (proc / '42').mkdir(parents=True)
    (proc / '42/cmdline').write_bytes(b'torchrun\0')
    (proc / 'uptime').write_text('1000.00 0.00')
    for pid in ('51', '52'):
        base = proc / pid
        (base / 'fd').mkdir(parents=True)
        ticks = (800 if pid == '52' else 900) * os.sysconf('SC_CLK_TCK')
        (base / 'stat').write_text(f'{pid} (python) worker) S 42 ' + '0 ' * 17 + str(ticks))
        (base / 'cmdline').write_bytes(f'python\0train.py\0--token=SECRET\0--output_dir={folder.parent}\0'.encode())
        (base / 'fd/1').symlink_to(log)

    def fake_cmd(*args):
        if args[0] == 'lslocks':
            return '/run/lock/gpu-11.lock'
        if 'compute-apps' in args[1]:
            return 'u1,51\nu2,52'
        return '0,u1,Test,5,100,75,40\n11,u2,Test,10,100,95,50'

    with patch.dict(probe.__globals__, PROC=proc, ROOTS=[str(roots)], cmd=fake_cmd):
        result = probe()
        assert 'SECRET' not in json.dumps(result) and str(home) not in json.dumps(result)
        job, = result['jobs']
        assert 200 <= result['at'] - job['started_at'] <= 201
        (proc / 'uptime').write_text('')
        assert 'started_at' not in probe()['jobs'][0]
        (proc / 'uptime').write_text('1000.00 0.00')
        assert job['gpus'] == [0, 11] and job['step'] == 3 and job['saved'] == 2
        assert job['loss'] == '0.6' and job['eta'] - result['at'] in (13, 14)
        assert result['cards'][1]['locked']
        label = folder.parent / 'gpu-lab.json'
        label.write_text('{"summary":"Validation run"}')
        assert probe()['jobs'][0]['summary'] == 'Validation run'
        label.write_text('invalid')
        assert 'summary' not in probe()['jobs'][0]
        plan = dict(id='123456789abc', status='queued', vm='local', gpus=[11,0], name='Vision baseline')
        sample = {'local': dict(vm='local', jobs=[job])}
        lab['attach_titles'](sample, [plan])
        assert 'summary' not in job  # same GPU set alone is not evidence
        for vm, expected in [('other',None), ('local','Vision baseline')]:
            probe.__globals__['describe_run'](job, None, roots / ('gpu-lab-' + plan['id']))
            lab['attach_titles'](sample, [dict(plan,vm=vm)])
            assert job.get('summary') == expected
        os.utime(log, (1, 1))
        assert 'eta' not in probe()['jobs'][0]
        outside = home / 'outside.log'
        outside.write_text('| 5/10 [00:10<00:10, 2.00s/it]')
        log.unlink()
        log.symlink_to(outside)
        assert not probe()['jobs'][0]['log']
        probe.__globals__['ROOTS'] = []
        assert probe()['jobs'][0]['step'] is None


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, HOME=tmp, DSH_GPU_LAB_CONFIG=''):
        verify(Path(tmp))
    print('Offline checks passed: config, probes, privacy, ETA, locks, queue, contention and expiry')
