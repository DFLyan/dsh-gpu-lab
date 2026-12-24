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
version = json.loads((HERE / 'package.json').read_text())['version']
assert "'v" + version + "'" in (HERE / 'client.js').read_text(), 'Header version differs from package version'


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

    def rejected(fn, *args, **kwargs):
        try:
            fn(*args, **kwargs)
        except lab['Invalid']:
            return
        raise AssertionError('invalid node edit accepted')

    def get():
        return call('nodes_get', 'view')

    def save(revision, items):
        return call('nodes_save', 'view', revision=revision, hosts=items)

    rejected(call, 'nodes_get')
    rejected(call, 'nodes_save', revision=get()['revision'], hosts=nodes)
    assert get()['hosts'][1] == dict(id='node2', name='', ssh='gpu-box', roots=[])
    original = path.read_bytes()
    rev = get()['revision']
    for bad in [[], nodes + [{'id': 'extra'}], nodes + [{'id': 'extra', 'ssh': 'GPU-BOX'}],
                [dict(id='bad', name='a\nb')], [dict(id='bad', key='secret')],
                [dict(id=f'n{i}', ssh=f'n{i}') for i in range(33)]]:
        rejected(save, rev, bad)
    assert path.read_bytes() == original
    assert call('query') == []
    for raw in [b'{', b'{"hosts":[],"hosts":[{"id":"local"}]}',
                json.dumps({'hosts': nodes, 'extra': 'keep'}).encode()]:
        path.write_bytes(raw)
        rejected(get)
        rejected(save, rev, nodes)
        assert path.read_bytes() == raw
    path.write_bytes(original)

    def race(label):
        try:
            return save(rev, [dict(nodes[0], name=label), *nodes[1:]])
        except lab['Invalid']:
            return None

    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        winners = [row for row in pool.map(race, ['本机', 'Local']) if row]
    assert winners == [get()] and path.stat().st_mode & 0o777 == 0o600
    rejected(save, rev, nodes)
    rev = get()['revision']
    stale = config()
    updated = save(rev, [dict(nodes[0], name='工作站'), *nodes[1:]])
    rejected(lab['store'], dict(action='register', vm='local', gpus=[0], name='stale'), 's', {}, stale)
    rev = updated['revision']
    pending = call('register', name='new', vm='node3', gpus=[1])
    rejected(save, rev, nodes[:-1])
    call('cancel', id=pending['id'])

    def simulate(args, input, **kwargs):
        compile(input, '<probe>', 'exec')
        if args[0] == 'ssh':
            assert args[-2] in ('gpu-box', 'n-3') and '-oStrictHostKeyChecking=yes' in args
        return json.dumps(data).encode()

    with patch('subprocess.check_output', side_effect=simulate), patch.dict(run.__globals__, DB=home/'isolated.sqlite3'):
        def policy(revision, excluded, session='view'):
            return call('policy_save', session, revision=revision, excluded=excluded)

        def queue(vm, devices):
            return call('register', name='fixture', vm=vm, gpus=devices, status='queued')['id']

        assert call('snapshot')['policy'] == dict(revision='0', excluded={})
        assert call('query', _includePolicy=True) == dict(tasks=[], total=0, excluded={})
        rejected(policy, '0', {}, 'agent')
        for bad in [None, [], {'absent': []}, *({'local': item} for item in
                    ('0', [1,1], [True], [-1], [65536], [0.5], ['1'], [{}], list(range(257))))]:
            rejected(policy, '0', bad)
        assert call('snapshot')['policy']['revision'] == '0'
        lease = queue('node2', [1, 10])
        until = call('reserve', id=lease)['until']
        mixed = queue('node2', [2, 11])
        blocked = {'node2': [10, 11], 'node3': [0]}

        def compete(_):
            try:
                return policy('0', {'local': [], 'node2': [11, 10], 'node3': [0]})
            except lab['Invalid'] as exc:
                assert str(exc) == 'policy_conflict'

        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            winner, = [row for row in pool.map(compete, range(4)) if row]
        snap = call('snapshot')
        assert snap['policy'] == winner and winner['excluded'] == blocked
        for host in snap['hosts']:
            assert [card['i'] for card in host['cards'] if card['excluded']] == blocked.get(host['vm'], [])
        rejected(save, rev, nodes[:2])  # no plans on node3; policy protects its identity
        rejected(save, rev, [*nodes[:2], dict(nodes[2], ssh='other')])
        assert call('query', _includePolicy=True) == dict(tasks=call('query'), total=2, excluded=blocked)
        assert call('query', id=lease)[0]['until'] == until
        assert call('query', id=mixed)[0]['excludedGpus'] == [11]
        for task in (lease, mixed, queue('node3', [0])):
            for action in ('check', 'reserve'):
                result = call(action, id=task)
                assert result['conflicts'] and not result['clear'] and not result['reserved']
        assert not call('check', id=queue('node2', [1]))['clear']  # existing lease
        assert call('check', id=queue('node2', [2]))['clear']  # blocked FIFO head
        assert call('reserve', id=queue('local', [0, 10, 11]))['until']  # same IDs on another node
        pending = call('register', name='draft', vm='node3', gpus=[0])
        assert pending['excludedGpus'] == [0]
        assert 'excludedGpus' not in call('cancel', id=pending['id'])
        with patch.dict(run.__globals__, config=lambda: {'local': nodes[0]}):
            rejected(policy, winner['revision'], {'node2': [9]})
            reduced = policy(winner['revision'], {'node2': [10], 'node3': [0]})
            assert reduced['excluded'] == {'node2': [10], 'node3': [0]}
        assert policy(reduced['revision'], {})['excluded'] == {}
        assert all('excludedGpus' not in row for row in call('query'))
        assert call('reserve', id=mixed)['until']

    with patch('subprocess.check_output', side_effect=simulate):
        snap = call('snapshot')['hosts']
        assert [m['vm'] for m in snap] == [m['host'] for m in snap] == list(config())
        assert [m['name'] for m in snap] == ['工作站', '', '']
        a = call('register', name='a', vm='node2', gpus=[0, 10], status='queued')['id']
        rejected(save, rev, [nodes[0], nodes[2]])
        rejected(save, rev, [nodes[0], dict(nodes[1], ssh='other'), nodes[2]])
        b = call('register', name='b', vm='node2', gpus=[10, 11], status='queued', depends=[a])['id']
        assert not call('check', id=b)['clear']
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda s: call('reserve', s, id=a, ttl=1), 'ABCD'))
        assert sum(bool(r.get('until')) for r in results) == 1
        rejected(save, rev, [nodes[0]])
        rev = save(rev, [nodes[0], dict(nodes[1], name='remote'), nodes[2]])['revision']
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
        history = call('query')
        assert save(rev, [nodes[0]]) == get()
        assert call('query') == history and len(history) == 3

    proc = home / 'proc'
    probe = runpy.run_path(str(HERE / 'probe.py'))['probe']
    folder = roots / 'output/checkpoint-2'
    folder.mkdir(parents=True)
    (folder / 'trainer_state.json').write_text('{"global_step":2,"max_steps":10,"log_history":[{"loss":0.6}]}')
    log = roots / 'train.log'
    log.write_text('SECRET | 3/10 [00:06<00:14, 2.00s/it]')
    (proc / '42').mkdir(parents=True)
    status = 'Uid:\t' + '\t'.join([str(os.geteuid())] * 4) + '\n'
    (proc / '42/status').write_text(status)
    (proc / '42/cmdline').write_bytes(b'torchrun\0')
    (proc / 'uptime').write_text('1000.00 0.00')
    for pid in ('51', '52'):
        base = proc / pid
        (base / 'fd').mkdir(parents=True)
        (base / 'status').write_text(status)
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
        (proc/'51/status').write_text('Uid:\t' + '\t'.join([str(os.geteuid()+1)] * 4) + '\n')
        (proc/'52/status').write_text('')
        restricted = probe()
        assert not restricted['jobs'] and restricted['cards'][0]['external'] == restricted['cards'][1]['unknown'] == 1
        assert all(c['pids'] for c in restricted['cards'])
        for pid in ('51', '52'):
            (proc/pid/'status').write_text(status)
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
        label.write_text(json.dumps({'summary':'Custom title','plan_id':plan['id']}))
        linked = probe()['jobs'][0]
        follow = dict(plan, id='bbbbbbbbbbbb')
        live = {'local':dict(vm='local', jobs=[linked])}
        shown = lab['attach_titles'](live, [plan, follow])
        assert [t['status'] for t in shown] == ['running','queued'] and plan['status']=='queued'
        assert linked['summary']=='Custom title' and linked['plan_id']==plan['id']
        assert lab['attach_titles']({}, [plan])[0]['status']=='queued'
        label.write_text('invalid')
        for vm, expected in [('other',None), ('local','Vision baseline')]:
            probe.__globals__['describe_run'](job, None, roots / ('gpu-lab-' + plan['id']))
            lab['attach_titles'](sample, [dict(plan,vm=vm)])
            assert job.get('summary') == expected
        os.utime(log, (1, 1))
        assert 'eta' not in probe()['jobs'][0]
        from datetime import datetime
        group_file = roots / 'fit' / 'A' / 'run.log'
        checkpoint = group_file.parent / 'checkpoint-0002'
        checkpoint.mkdir(parents=True)
        (checkpoint / 'trainer_state.json').write_text('{"global_step":2,"max_steps":100,"identity":{"arm":"A","updates_per_group":2}}')
        def grouped(age=0):
            rows = []
            for n in (2,4,6):
                stamp = datetime.fromtimestamp(time.time()-age-(6-n)*5).astimezone().isoformat(timespec='seconds')
                rows.append(f"{stamp} A {n}/100 {{'step': {n}, 'loss': 1.5e-05, 'kl': 0.1}} group_s=10.0\n")
            group_file.write_text(''.join(rows)+rows[-1].replace('6/100','8/100').rstrip())
            data = dict(name='worker',total=None)
            probe.__globals__['enrich'](data,group_file,None,[])
            return data
        result = grouped()
        assert result['step']==6 and result['saved']==2 and result['total']==100 and result['arm']=='A'
        assert result['speed']==5 and result['loss']=='1.5e-05' and 'eta' in result
        stale = grouped(1000)
        assert 'eta' not in stale and stale['step']==2 and 'arm' not in stale
        resolver = probe.__globals__['worker_log']
        (base / 'fdinfo').mkdir()
        (base / 'fd/64').symlink_to(group_file)
        (base / 'fdinfo/64').write_text('flags:\t0100000\n')
        assert resolver(base, log) == log  # read-only FD is not the worker's stream
        (base / 'fdinfo/64').write_text('flags:\t0102001\n')
        assert resolver(base, log) == group_file
        other = group_file.parent.parent / 'B' / 'run.log'
        other.parent.mkdir()
        other.write_text('')
        (base / 'fd/65').symlink_to(other)
        (base / 'fdinfo/65').write_text('flags:\t0102001\n')
        assert resolver(base, log) == log  # ambiguous writers
        assert not probe.__globals__['train_bars']('Loading weights: 100%|#| 5/5 [00:03, 4.6it/s]')
        def split_sample(arms,stamp):
            jobs = [dict(ownAccount=True, name='worker', plan_hint=plan['id'], arm=arm, gpus=[gpu]) for arm,gpu in zip(arms,plan['gpus'])]
            snap = {'local':dict(vm='local',jobs=jobs,at=stamp,cards=result_cards)}
            status = lab['attach_titles'](snap,[plan])[0]['status']
            assert all('plan_hint' not in job for job in jobs)
            return status
        result_cards=[{'i':i} for i in plan['gpus']]
        for flag in (None, False, 'true'):
            foreign = dict(ownAccount=flag, plan_hint=plan['id'], gpus=plan['gpus'])
            scope = {'local': dict(vm='local', jobs=[foreign])}
            assert lab['attach_titles'](scope, [plan])[0]['status'] == 'queued' and not scope['local']['jobs']
        assert split_sample('AB',time.time())=='running'
        assert split_sample('AA',time.time())==split_sample('A',time.time())==split_sample('AB',0)=='queued'
        newer = checkpoint.parent / 'checkpoint-0008'
        newer.mkdir()
        (newer / 'trainer_state.json').write_text('{"global_step":')
        assert grouped()['saved']==2  # incomplete checkpoint cannot erase the last good state
        (newer / 'trainer_state.json').write_text('{"global_step":8,"max_steps":100}')
        assert grouped()['step']==8
        (newer / 'trainer_state.json').write_text('{"global_step":8,"max_steps":100,"identity":{"arm":"A","updates_per_group":2}}')
        saving = grouped()
        assert saving['arm']=='A' and saving['step']==8 and saving['loss'] is None and 'eta' not in saving
        outside = home / 'outside.log'
        outside.write_text('| 5/10 [00:10<00:10, 2.00s/it]')
        log.unlink()
        log.symlink_to(outside)
        assert not probe()['jobs'][0]['log']
        probe.__globals__['ROOTS'] = []
        assert probe()['jobs'][0]['step'] is None


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, HOME=tmp, DSH_GPU_LAB_CONFIG='', DSH_GPU_LAB_RECORDS=''):
        verify(Path(tmp))
    print('Offline checks passed: config, atomic node edits, probes, account isolation, privacy, ETA, locks, queue, exclusions, contention and expiry')
