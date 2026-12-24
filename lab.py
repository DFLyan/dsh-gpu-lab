"""Single JSON request/response worker. Never launches or signals GPU jobs."""
import concurrent.futures
import fcntl
import hashlib
import json
import os
import re
import runpy
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

DB = Path.home() / '.local/share/dsh-gpu-lab/plans.sqlite3'
PROBE = Path(__file__).with_name('probe.py')
SAFE_ID = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}')


class Invalid(ValueError):
    """Only constant, public error messages should use this exception."""


def require(ok, message):
    if not ok:
        raise Invalid(message)


def config_path():
    custom = os.environ.get('DSH_GPU_LAB_CONFIG')
    return Path(custom).expanduser() if custom else Path.home() / '.config/dsh-gpu-lab/config.json'


def validate_hosts(items):
    require(isinstance(items, list) and 1 <= len(items) <= 32, '请配置 1–32 个节点')
    hosts, targets = {}, set()
    for item in items:
        require(isinstance(item, dict) and set(item) <= {'id', 'name', 'ssh', 'roots'}, '主机配置格式无效')
        vm, target, roots = item.get('id'), item.get('ssh'), item.get('roots', [])
        name = item.get('name', '')
        require(isinstance(name, str) and len(name) <= 80 and name.isprintable(), '节点名称无效')
        require(isinstance(vm, str) and SAFE_ID.fullmatch(vm) and vm not in hosts, '主机 ID 无效或重复')
        if 'ssh' in item:
            require(isinstance(target, str) and SAFE_ID.fullmatch(target), 'SSH 别名无效')
        identity = target.lower() if target else None
        require(identity not in targets, '同一主机不可配置多次')
        targets.add(identity)
        require(isinstance(roots, list) and all(
            isinstance(p, str) and p.startswith('/') and not p.startswith('//') and p.isprintable()
            and '..' not in Path(p).parts and Path(p) != Path('/') for p in roots
        ), 'roots 必须是绝对目录数组，不能包含根目录')
        hosts[vm] = dict(item, roots=roots, name=name.strip())
    return hosts


def unique_keys(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), '配置含重复键，请手动检查')
    return obj


def read_nodes(path, editing=False):
    if editing:
        require(not path.is_symlink() and not path.parent.is_symlink(), '不允许编辑链接配置')
    try:
        raw = path.read_bytes()
        obj = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_keys)
        revision = hashlib.sha256(raw).hexdigest()
    except FileNotFoundError:
        require(editing or not os.environ.get('DSH_GPU_LAB_CONFIG'), '找不到 GPU Lab 配置')
        obj, revision = {'hosts': [{'id': 'local'}]}, 'missing'
    except (OSError, ValueError):
        raise Invalid('无法读取 GPU Lab 配置，请检查 JSON 和 hosts') from None
    require(isinstance(obj, dict) and 'hosts' in obj, '缺少 hosts 配置')
    if editing:
        require(set(obj) == {'hosts'}, '配置含未知字段，请手动维护')
    return revision, validate_hosts(obj['hosts'])


def config():
    return read_nodes(config_path())[1]


def save_nodes(args, tasks, excluded=()):
    # store() holds the queue write transaction. Lock the stable directory inode
    # as well: different profiles can share a config file but not the same DB.
    hosts = validate_hosts(args.get('hosts'))
    path = config_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        revision, old = read_nodes(path, editing=True)
        require(args.get('revision') == revision, '节点配置已变更，请刷新后重试')
        for vm in excluded:
            require(vm in old and vm in hosts and old[vm].get('ssh') == hosts[vm].get('ssh'),
                    '节点有 GPU 排除设置，请先解除再删除、改 ID 或更换 SSH 目标')
        for task in tasks.values():
            if task['status'] in ('pending', 'queued') or task['until']:
                vm = task['vm']
                require(vm in old and vm in hosts and old[vm].get('ssh') == hosts[vm].get('ssh'),
                        '节点有待确认、排队或预留计划，不能删除、改 ID 或更换 SSH 目标')
        items = list(hosts.values())
        raw = (json.dumps({'hosts': items}, ensure_ascii=False, indent=2) + '\n').encode()
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            try:
                tmp.write(raw)
                tmp.flush()
                os.fsync(tmp.fileno())
                require(read_nodes(path, editing=True)[0] == revision, '节点配置已变更，请刷新后重试')
                os.replace(tmp.name, path)
                os.fsync(directory)
            finally:
                Path(tmp.name).unlink(missing_ok=True)
        return dict(revision=hashlib.sha256(raw).hexdigest(), hosts=items)
    finally:
        os.close(directory)


def machine(item):
    vm = item['id']
    args = [sys.executable, '-IB', '-']
    if 'ssh' in item:
        args = ['ssh', '-oBatchMode=yes', '-oStrictHostKeyChecking=yes', '-oConnectTimeout=4',
                '-oUpdateHostKeys=no', '-oClearAllForwardings=yes', '-oForwardAgent=no',
                '-T', item['ssh'], 'python3 -IB -']
    try:
        # Data goes over stdin, not in the SSH command string.
        source = ('ROOTS = ' + ascii(item['roots']) + '\n').encode() + PROBE.read_bytes()
        started = time.monotonic()
        data = json.loads(subprocess.check_output(args, input=source, timeout=14, stderr=subprocess.DEVNULL))
        if 'failure' in data or not data['cards']:
            raise RuntimeError
        if time.monotonic() - started > 10:
            data['warnings'].append('采集耗时过长')
        return dict(data, host=vm, vm=vm)
    except Exception as exc:
        reason = ('SSH / ' if 'ssh' in item else '') + 'Python / nvidia-smi'
        return dict(vm=vm, host=vm, cards=[], jobs=[], relay=None, at=0,
                    warnings=[f'采集失败 · {reason} · {type(exc).__name__}'])


def conflict(task, tasks, machine_data, ttl=10, excluded=()):
    reasons = []
    now = time.time()
    ids = set(task['gpus'])
    blocked = sorted(ids.intersection(excluded))
    if blocked:
        reasons.append('已排除 GPU ' + ', '.join(map(str, blocked)))
    if abs(now - machine_data.get('at', 0)) > 10 or machine_data['warnings']:
        reasons.append('采集异常或过期，拒绝预留')
    if not ids.issubset({c['i'] for c in machine_data['cards']}):
        reasons.append('GPU 不存在或不可见')
    for card in machine_data['cards']:
        if card['i'] in ids and (card['pids'] or card['locked'] or card['used'] > 10 or card['util']):
            reasons.append(f"GPU {card['i']} 非空闲")
    if machine_data.get('relay') and ids.intersection(machine_data['relay']['gpus']):
        reasons.append('已有接续脚本等待')
    for dep in task['depends']:
        if tasks[dep]['status'] != 'done':
            reasons.append('依赖未完成 ' + dep)
    for other in tasks.values():
        if other['id'] == task['id'] or other['vm'] != task['vm'] or not ids.intersection(other['gpus']):
            continue
        ahead = (other['created'], other['id']) < (task['created'], task['id'])
        scheduled = now < other['start'] <= now + max(ttl, task['minutes'] or 60) * 60
        waiting = other['start'] <= now and ahead and task['id'] not in other['depends']
        # A blocked multi-GPU request cannot hold the other cards via FIFO,
        # but changing policy never revokes a lease already granted.
        eligible = other['status'] == 'queued' and not set(excluded).intersection(other['gpus'])
        if other['until'] > now or (eligible and (scheduled or waiting)):
            reasons.append('与 ' + other['id'] + ' 的预留或队列冲突')
    if task['start'] > now:
        reasons.append('未到计划开始时间')
    return reasons


def edit_task(task, args, tasks, hosts):
    for key in ('name', 'vm', 'gpus', 'depends', 'start', 'minutes', 'status'):
        if key in args:
            task[key] = args[key]
    name = task.get('name')
    require(isinstance(name, str) and 0 < len(name.strip()) <= 160 and name.isprintable(), '名称无效')
    require(task.get('vm') in hosts, '主机未配置')
    gpus = task.get('gpus')
    require(isinstance(gpus, list) and gpus and all(type(i) is int and i >= 0 for i in gpus)
            and len(gpus) == len(set(gpus)), '请指定不重复的 GPU 编号')
    require(task['status'] in ('pending', 'queued') and type(task['start']) is int
            and 0 <= task['start'] < 4102444800 and type(task['minutes']) is int
            and 0 <= task['minutes'] <= 525600, '状态或排期无效')
    require(isinstance(task['depends'], list) and len(task['depends']) <= 50, '依赖格式无效')
    todo, seen = list(task['depends']), set()
    while todo:
        key = todo.pop()
        require(isinstance(key, str) and key in tasks and key != task['id'], '依赖不存在或形成循环')
        if key not in seen:
            seen.add(key)
            todo.extend(tasks[key]['depends'])
    task['until'] = 0


def validate_exclusions(value, nodes=None):
    require(isinstance(value, dict) and len(value) <= 32, 'invalid_policy')
    result = {}
    for vm, ids in value.items():
        require(isinstance(vm, str) and SAFE_ID.fullmatch(vm) and (nodes is None or vm in nodes), 'invalid_policy')
        require(isinstance(ids, list) and len(ids) <= 256
                and all(type(i) is int and 0 <= i <= 65535 for i in ids)
                and len(ids) == len(set(ids)), 'invalid_policy')
        if ids:
            result[vm] = sorted(ids)
    return result


def read_policy(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='gpu_policy'").fetchone():
        return dict(revision='0', excluded={})
    row = db.execute('SELECT revision, excluded FROM gpu_policy WHERE singleton=1').fetchone()
    require(row and isinstance(row[0], str) and re.fullmatch('[0-9a-f]{32}', row[0]), 'invalid_policy')
    return dict(revision=row[0], excluded=validate_exclusions(json.loads(row[1], object_pairs_hook=unique_keys)))


def store(args, session, hosts, configured=None, policy_out=None):
    action = args['action']
    readonly = action in ('query', 'snapshot', 'check')
    if action == 'policy_save':
        require(session == 'view' and set(args) == {'action', 'revision', 'excluded'}
                and isinstance(args['revision'], str) and re.fullmatch('0|[0-9a-f]{32}', args['revision']), 'invalid_policy')
    if readonly and not DB.exists():
        require(action != 'check', '找不到计划')
        if policy_out is not None:
            policy_out.update(revision='0', excluded={})
        return []
    if not readonly:
        DB.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(not DB.parent.is_symlink() and not DB.is_symlink(), '数据库路径不安全')
    db = sqlite3.connect(str(DB), timeout=6)
    try:
        if not readonly:
            # An invalid first edit must not leave an empty DB with no schema.
            db.execute('CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, body TEXT NOT NULL)')
        db.execute('BEGIN' if readonly else 'BEGIN IMMEDIATE')
        policy = read_policy(db)
        if action == 'policy_save':
            require(args['revision'] == policy['revision'], 'policy_conflict')
            nodes = config()
            previous = policy['excluded']
            excluded = validate_exclusions(args['excluded'], set(nodes) | set(previous))
            # A hand-edited config can hide a node. Preserve or reduce its
            # existing exclusions without accepting new devices for that ID.
            for vm in excluded.keys() - nodes.keys():
                require(set(excluded[vm]) <= set(previous[vm]), 'invalid_policy')
            revision = uuid.uuid4().hex
            db.execute('CREATE TABLE IF NOT EXISTS gpu_policy (singleton INTEGER PRIMARY KEY CHECK(singleton=1), '
                       'revision TEXT NOT NULL, excluded TEXT NOT NULL)')
            db.execute('INSERT OR REPLACE INTO gpu_policy VALUES (1, ?, ?)', (revision, json.dumps(excluded)))
            db.commit()
            return dict(revision=revision, excluded=excluded)
        if policy_out is not None:
            policy_out.update(policy)

        def annotated(row):
            hit = sorted(set(row['gpus']).intersection(policy['excluded'].get(row['vm'], ())))
            return dict(row, excludedGpus=hit) if hit and row['status'] in ('pending', 'queued') else row

        tasks = {k: json.loads(v) for k, v in db.execute('SELECT id,body FROM tasks ORDER BY rowid DESC')}
        now = int(time.time())
        for task in tasks.values():
            if task['until'] <= now:
                task['until'] = 0
        if action == 'nodes_save':
            require(session == 'view', '仅允许通过界面维护节点')
            result = save_nodes(args, tasks, policy['excluded'])
            db.commit()
            return result
        if action in ('register', 'update', 'reserve') and configured is not None:
            require(configured == config(), '节点配置已变更，请重试')
        if action in ('snapshot', 'query'):
            return [annotated(t) for t in tasks.values() if not args.get('id') or args['id'] == t['id']]
        require(isinstance(session, str) and session, '需要会话身份')
        if action == 'register':
            task = dict(id=uuid.uuid4().hex[:12], session=session, created=time.time(), depends=[],
                        status='pending', until=0, start=0, minutes=0)
        else:
            task = tasks.get(args.get('id'))
            require(task and task['status'] in ('pending', 'queued'), '计划不存在或已结束')
        old_status = task['status']
        other_lease = task['until'] > now and task.get('editor') != session
        if action in ('check', 'reserve'):
            ttl = args.get('ttl', 10)
            require(type(ttl) is int and 1 <= ttl <= 60, '预留期限 1–60 分钟')
            require(task['vm'] in hosts, '主机已变更，请重新检查')
            reasons = conflict(task, tasks, hosts[task['vm']], ttl, policy['excluded'].get(task['vm'], ()))
            if other_lease:
                reasons.append('已有其他会话预留该计划')
            if action == 'check' or reasons:
                return dict(id=task['id'], clear=not reasons, conflicts=reasons, reserved=False)
            require(task['status'] == 'queued', '只允许预留已确认排队的计划')
            task['until'] = now + ttl * 60
        elif action in ('register', 'update', 'complete', 'cancel'):
            require(not other_lease, '已有其他会话预留该计划')
            if action in ('register', 'update'):
                edit_task(task, args, tasks, configured if configured is not None else hosts)
            else:
                task.update(status='done' if action == 'complete' else 'cancelled', until=0)
        else:
            raise Invalid('操作不支持')
        if action in ('register', 'reserve') or (action == 'update' and old_status != task['status']):
            call = args.get('_callId')
            task['origin'] = dict(action=action, session=session, at=time.time(),
                                  callId=call if isinstance(call, str) and 0 < len(call) <= 512 else '')
        task.update(updated=now, editor=session)
        db.execute('INSERT OR REPLACE INTO tasks VALUES (?,?)', (task['id'], json.dumps(task)))
        db.commit()
        return annotated(task)
    finally:
        db.close()


def attach_titles(hosts, tasks):
    plans = {t['id']: t for t in tasks if t['status'] == 'queued'}
    running = set()
    for host in hosts.values():
        # Each single-GPU arm must independently identify the same plan. Never
        # infer the missing arms from occupancy, or persist observed runtime state.
        host['jobs'] = [job for job in host['jobs'] if job.get('ownAccount') is True]
        hints = {id(job): job.pop('plan_hint', None) for job in host['jobs']}
        for job in host['jobs']:
            job.pop('plan_id', None)
            plan = plans.get(hints[id(job)])
            if not plan or plan['vm'] != host['vm']:
                continue
            if 'at' in host and (not host.get('cards') or abs(time.time()-host['at']) > 30):
                continue
            devices = set(job['gpus'])
            if len(devices) == 1 and job.get('arm') and len(plan['gpus']) > 1:
                peers = [r for r in host['jobs'] if hints[id(r)] == plan['id']]
                if (all(r.get('arm') and len(r['gpus']) == 1 and r['name'] == job['name'] for r in peers)
                        and len({r['arm'] for r in peers}) == len({r['gpus'][0] for r in peers}) == len(peers)):
                    devices = {r['gpus'][0] for r in peers}
            if devices and set(plan['gpus']) == devices:
                job.setdefault('summary', plan['name'])
                job['plan_id'] = plan['id']
                running.add(plan['id'])
    # Running is an observation, not a transition in the reservation state machine.
    return [dict(t, status='running') if t['status']=='queued' and t['id'] in running else t for t in tasks]


def research_data(request=None, tasks=None):
    reader = runpy.run_path(str(Path(__file__).with_name('research.py')))['read_research']
    sync = runpy.run_path(str(Path(__file__).with_name('research_sync.py')))
    journal = config_path().with_name('research.json')
    root = Path(os.getenv('DSH_GPU_LAB_RECORDS') or journal.with_name('records')).expanduser().absolute()
    # Never share an import between different configured source roots or journals.
    key = hashlib.sha256(os.fsencode(journal.absolute()) + b'\0' + os.fsencode(root)).hexdigest()[:20]
    state = DB.with_name('research-' + key + '.json')
    # A late installation can reuse the project's existing curated journal.
    base = reader(journal if os.path.lexists(journal) else root/'reports/gpu_lab_research.json')
    if request is None:
        return sync['load_synced'](base, state)
    if base.get('error'):
        raise Invalid('unavailable')
    state.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        return sync['sync_research'](base, root, state, tasks, request)
    except ValueError as exc:
        raise Invalid(str(exc) if str(exc) in ('busy', 'invalid', 'conflict') else 'unavailable') from None


def research_snapshot():
    try:
        return research_data()
    except Exception:
        return dict(projects=[], error=True)


def run(args, session):
    if args['action'] == 'research_sync':
        require(session == 'view' and isinstance(args.get('request'), dict), 'invalid')
        tasks = store({'action':'query'}, session, {})
        return dict(tasks=tasks, research=research_data(args['request'], tasks))
    action = args['action']
    if action in ('nodes_get', 'nodes_save'):
        require(session == 'view', '仅允许通过界面维护节点')
        if action == 'nodes_get':
            revision, hosts = read_nodes(config_path(), editing=True)
            return dict(revision=revision, hosts=list(hosts.values()))
        return store(args, session, {})
    configured = config() if action in ('snapshot', 'check', 'reserve', 'register', 'update') else {}
    hosts = {}
    if action == 'snapshot':
        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
            hosts = {m['vm']: m for m in pool.map(machine, configured.values())}
            for vm, host in hosts.items():
                host['name'] = configured[vm]['name']
    elif action in ('check', 'reserve'):
        rows = store({'action': 'query', 'id': args.get('id')}, session, {})
        require(args.get('id') and rows and rows[0]['vm'] in configured, '计划或主机不存在')
        vm = rows[0]['vm']
        hosts[vm] = machine(configured[vm])
    policy = {}
    tasks = store(args, session, hosts, configured, policy)
    if action == 'query' and args.get('_includePolicy') is True:
        return dict(tasks=tasks[:100], total=len(tasks), excluded=policy['excluded'])
    if action == 'snapshot':
        for vm, host in hosts.items():
            excluded = set(policy['excluded'].get(vm, ()))
            for card in host['cards']:
                card['excluded'] = card['i'] in excluded
        tasks = attach_titles(hosts, tasks)
        return dict(hosts=list(hosts.values()), tasks=tasks, policy=policy, research=research_snapshot(), at=int(time.time()))
    return tasks


if __name__ == '__main__':
    os.umask(0o077)
    try:
        request = json.load(sys.stdin)
        print(json.dumps(run(request, request.pop('_session')), ensure_ascii=False, allow_nan=False))
    except Invalid as exc:
        print(json.dumps({'error': str(exc)}))
    except Exception as exc:
        print(json.dumps({'error': 'GPU Lab: ' + type(exc).__name__}))
