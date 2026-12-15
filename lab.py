"""Single JSON request/response worker. Never launches or signals GPU jobs."""
import concurrent.futures
import json
import os
import re
import sqlite3
import subprocess
import sys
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


def config():
    custom = os.environ.get('DSH_GPU_LAB_CONFIG')
    path = Path(custom).expanduser() if custom else Path.home() / '.config/dsh-gpu-lab/config.json'
    if not custom and not path.exists():
        return {'local': {'id': 'local', 'roots': []}}
    try:
        items = json.loads(path.read_text(encoding='utf-8'))['hosts']
    except (OSError, ValueError, KeyError, TypeError):
        raise Invalid('无法读取 GPU Lab 配置，请检查 JSON 和 hosts') from None
    require(isinstance(items, list) and items, 'hosts 必须为非空数组')
    hosts, targets = {}, set()
    for item in items:
        require(isinstance(item, dict) and set(item) <= {'id', 'ssh', 'roots'}, '主机配置格式无效')
        vm, target, roots = item.get('id'), item.get('ssh'), item.get('roots', [])
        require(isinstance(vm, str) and SAFE_ID.fullmatch(vm) and vm not in hosts, '主机 ID 无效或重复')
        if 'ssh' in item:
            require(isinstance(target, str) and SAFE_ID.fullmatch(target), 'SSH 别名无效')
        require(target not in targets, '同一主机不可配置多次')
        targets.add(target)
        require(isinstance(roots, list) and all(
            isinstance(p, str) and p.startswith('/') and not p.startswith('//') and '\x00' not in p
            and '..' not in Path(p).parts and Path(p) != Path('/') for p in roots
        ), 'roots 必须是绝对目录数组，不能包含根目录')
        hosts[vm] = dict(item, roots=roots)
    return hosts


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


def conflict(task, tasks, machine_data, ttl=10):
    reasons = []
    now = time.time()
    ids = set(task['gpus'])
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
        if other['until'] > now or (other['status'] == 'queued' and (scheduled or waiting)):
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


def store(args, session, hosts, configured=None):
    action = args['action']
    readonly = action in ('query', 'snapshot', 'check')
    if readonly and not DB.exists():
        require(action != 'check', '找不到计划')
        return []
    if not readonly:
        DB.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(not DB.parent.is_symlink() and not DB.is_symlink(), '数据库路径不安全')
    db = sqlite3.connect(str(DB), timeout=6)
    try:
        db.execute('BEGIN' if readonly else 'BEGIN IMMEDIATE')
        if not readonly:
            db.execute('CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, body TEXT NOT NULL)')
        tasks = {k: json.loads(v) for k, v in db.execute('SELECT id,body FROM tasks ORDER BY rowid DESC')}
        now = int(time.time())
        for task in tasks.values():
            if task['until'] <= now:
                task['until'] = 0
        if action in ('snapshot', 'query'):
            return [t for t in tasks.values() if not args.get('id') or args['id'] == t['id']]
        require(isinstance(session, str) and session, '需要会话身份')
        if action == 'register':
            task = dict(id=uuid.uuid4().hex[:12], session=session, created=time.time(), depends=[],
                        status='pending', until=0, start=0, minutes=0)
        else:
            task = tasks.get(args.get('id'))
            require(task and task['status'] in ('pending', 'queued'), '计划不存在或已结束')
        other_lease = task['until'] > now and task.get('editor') != session
        if action in ('check', 'reserve'):
            ttl = args.get('ttl', 10)
            require(type(ttl) is int and 1 <= ttl <= 60, '预留期限 1–60 分钟')
            require(task['vm'] in hosts, '主机已变更，请重新检查')
            reasons = conflict(task, tasks, hosts[task['vm']], ttl)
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
        task.update(updated=now, editor=session)
        db.execute('INSERT OR REPLACE INTO tasks VALUES (?,?)', (task['id'], json.dumps(task)))
        db.commit()
        return task
    finally:
        db.close()


def attach_titles(hosts, tasks):
    plans = {t['id']: t for t in tasks if t['status'] == 'queued'}
    for host in hosts.values():
        for job in host['jobs']:
            plan = plans.get(job.pop('plan_hint', None))
            if (plan and plan['vm'] == host['vm'] and set(plan['gpus']) == set(job['gpus'])
                    and not job.get('summary')):
                job.update(summary=plan['name'], plan_id=plan['id'])


def run(args, session):
    action = args['action']
    configured = config() if action in ('snapshot', 'check', 'reserve', 'register', 'update') else {}
    hosts = {}
    if action == 'snapshot':
        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
            hosts = {m['vm']: m for m in pool.map(machine, configured.values())}
    elif action in ('check', 'reserve'):
        rows = store({'action': 'query', 'id': args.get('id')}, session, {})
        require(args.get('id') and rows and rows[0]['vm'] in configured, '计划或主机不存在')
        vm = rows[0]['vm']
        hosts[vm] = machine(configured[vm])
    tasks = store(args, session, hosts, configured)
    if action == 'snapshot':
        attach_titles(hosts, tasks)
        return dict(hosts=list(hosts.values()), tasks=tasks, at=int(time.time()))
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
