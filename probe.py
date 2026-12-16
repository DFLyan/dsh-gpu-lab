"""Self-contained Linux probe, sent via stdin to each configured host."""
import csv
import json
import math
import os
import re
import stat
import subprocess
import time
from pathlib import Path

ROOTS = globals().get('ROOTS', [])
PROC = Path('/proc')


def cmd(*args):
    return subprocess.check_output(args, text=True, timeout=4, stderr=subprocess.DEVNULL)


def query(key, fields):
    lines = cmd('nvidia-smi', '--query-' + key + '=' + fields, '--format=csv,noheader,nounits')
    return csv.reader(lines.splitlines(), skipinitialspace=True)


def allowed(path):
    if not ROOTS or not path or not Path(path).is_absolute():
        return None
    resolved = Path(path).resolve()
    if any(Path(root) in resolved.parents and Path(root) != Path('/') for root in ROOTS):
        return resolved
    return None


def read_tail(path, limit=196608):
    path = allowed(path)
    if path is None or not path.is_file():
        return '', None
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or not allowed(os.readlink(f'/proc/self/fd/{fd}')):
            return '', None
        stream.seek(max(0, info.st_size - limit))
        return stream.read(limit).decode(errors='replace'), info.st_mtime


def positive(value):
    return type(value) is int and 0 < value < 2**53


def loss_text(value):
    if type(value) in (int, float) and math.isfinite(value):
        return f'{value:.7g}'
    return None


def describe_run(job, log, out):
    # Never copy arbitrary directory names, command-line arguments or log lines into titles.
    folders = [p for p in (allowed(out), allowed(log.parent) if log else None) if p]
    ids = {part[8:] for folder in folders for part in folder.parts
           if re.fullmatch(r'gpu-lab-[a-f0-9]{12}', part)}
    for folder in folders:
        try:
            raw, _ = read_tail(folder / 'gpu-lab.json', 2048)
            if not raw:
                continue
            metadata = json.loads(raw)
            key = metadata.get('plan_id')
            if isinstance(key, str) and re.fullmatch('[a-f0-9]{12}', key):
                ids.add(key)
            title = metadata.get('summary')
            if not job.get('summary') and isinstance(title, str) and title.isprintable() and 0 < len(title.strip()) <= 120:
                job['summary'] = title.strip()
        except (OSError, ValueError, AttributeError):
            continue
    if len(ids) == 1:
        job['plan_hint'] = ids.pop()


def enrich(job, log, out, warnings):
    describe_run(job, log, out)
    text, modified = read_tail(log)
    job.update(log='log' if text else '', out='output' if out else '', step=None, loss=None)
    folder = allowed(out)
    if folder and folder.is_dir():
        # Never follow checkpoint symlinks beyond an approved root.
        candidates = (p for p in folder.glob('checkpoint-*') if re.fullmatch(r'checkpoint-[0-9]{1,16}', p.name))
        latest = max(candidates, key=lambda p: int(p.name[11:]), default=folder)
        for location in (latest, folder):
            content, _ = read_tail(location / 'trainer_state.json', 4194304)
            if not content:
                continue
            state = json.loads(content)
            step, total = state.get('global_step'), state.get('max_steps')
            if positive(total):
                job['total'] = total
            if positive(step) or (type(step) is int and step == 0):
                job.update(saved=step, step=step, state='trainer_state.json')
            for row in reversed(state.get('log_history', [])):
                loss = loss_text(row.get('loss'))
                if loss is not None:
                    job['loss'] = loss
                    break
            break
        if not job['total']:
            cfg, _ = read_tail(folder / 'config.yaml')
            match = re.search(r'(?m)^\s*"?max_steps"?:\s*([0-9]{1,15})\b', cfg)
            if match:
                job['total'] = int(match[1])
    if not text:
        return
    losses = re.findall(r'''['"]loss['"]:\s*['"]?([-+\d.eE]{1,32})''', text)
    if losses:
        job['loss'] = loss_text(float(losses[-1]))
    if re.search(r'CUDA out of memory|ChildFailedError|Traceback \(most recent call last\)', text[-8192:]):
        warnings.append(job['name'] + ' 日志尾部含错误，需核查')
    bars = re.findall(r'\|\s*(\d{1,15})/(\d{1,15})\s*\[[^\]\n\r]{0,256}?,\s*([\d.]{1,20})(s/it|it/s)(?:,|\])', text)
    speed = None
    if bars:
        a, b, s, unit = bars[-1]
        step, total, rate = int(a), int(b), float(s)
        if (not job['total'] or total == job['total']) and (job['step'] or 0) <= step <= total:
            job.update(step=step, total=total)
            if rate > 0:
                speed = rate if unit == 's/it' else 1 / rate
    if time.time() - modified > max(600, 5 * (speed or 0)):
        warnings.append(job['name'] + ' 日志长时间未更新')
    elif speed and 0 < speed < 86400 and job['step'] < job['total']:
        eta = int(time.time() + speed * (job['total'] - job['step']))
        if eta < 4102444800:
            job.update(speed=round(speed, 4), eta=eta, basis='tqdm 实测速率')


def describe(pid):
    base = PROC / pid
    pp = (base / 'stat').read_text().rsplit(')', 1)[1].split()[1]
    args = (base / 'cmdline').read_bytes().decode(errors='replace').split('\0')
    parent, log, out, maximum = pid, None, None, None
    # Only emit a short executable/script label; never export argv, paths or log lines.
    label = Path(args[0]).name
    if len(args) > 1 and args[1].endswith('.py') and not args[1].startswith('-'):
        label = Path(args[1]).name
    elif len(args) > 2 and args[1] == '-m':
        label = args[2].split('.')[-1]
    if not re.fullmatch(r'[\w.-]{1,80}', label):
        label = 'GPU process'
    if int(pp) > 1:
        launcher = (PROC / pp / 'cmdline').read_bytes()
        if any(x in launcher for x in (b'torchrun', b'torch.distributed.run', b'launch.py', b'accelerate', b'deepspeed')):
            parent = pp
    if ROOTS:
        for n in ('1', '2'):
            try:
                path = os.readlink(base / 'fd' / n)
            except OSError:
                continue
            if path.endswith(('.log', '.out', '.txt')):
                log = allowed(path)
                if log:
                    break
        for arg, following in zip(args, args[1:]):
            key, sep, value = arg.partition('=')
            if not sep:
                value = following
            if key in ('paths.output_dir', '--output_dir', '--output-dir', 'trainer.output_dir') and value:
                out = allowed(Path(os.readlink(base / 'cwd')) / value if not value.startswith('/') else value)
            if key in ('trainer.max_steps', '--max_steps', '--max-steps') and re.fullmatch('[0-9]{1,15}', value):
                maximum = int(value)
    return parent, label, log, out, maximum


def add_start_times(jobs, proc):
    # Current worker group only: a launcher can survive several restarts.
    try:
        hz = os.sysconf('SC_CLK_TCK')
        boot = time.time() - float((proc / 'uptime').read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return
    for job in jobs:
        starts = []
        for pid in job['pids']:
            try:
                fields = (proc / pid / 'stat').read_bytes().rsplit(b')', 1)[1].split()
                start = int(boot + int(fields[19]) / hz)  # stat field 22
                if 0 < start <= time.time():
                    starts.append(start)
            except (OSError, ValueError, IndexError):
                continue
        if starts:
            job['started_at'] = min(starts)


def probe():
    cards, jobs, sources, warnings = {}, {}, {}, []
    for i, uuid, name, used, total, util, temp in query('gpu', 'index,uuid,name,memory.used,memory.total,utilization.gpu,temperature.gpu'):
        cards[uuid] = dict(i=int(i), name=name, used=int(used), total=int(total), util=int(util),
                           temp=int(temp) if temp.isdigit() else None, pids=[], locked=False)
    try:
        locks = cmd('lslocks', '-rn', '-o', 'PATH')
        for card in cards.values():
            card['locked'] = bool(re.search(rf"gpu-?{card['i']}\.lock$", locks, re.M))
    except Exception:
        warnings.append('物理锁状态未知')
    for uuid, pid in query('compute-apps', 'gpu_uuid,pid'):
        card = cards[uuid]
        pid = str(int(pid))
        card['pids'].append(int(pid))
        try:
            parent, label, log, out, maximum = describe(pid)
        except Exception:
            warnings.append('PID ' + pid + ' 元信息不完整')
            parent, label, log, out, maximum = pid, 'GPU process', None, None, None
        key = (parent, label)
        job = jobs.setdefault(key, dict(parent=parent, name=label, log='', out='', total=maximum, gpus=[], pids=[]))
        old_log, old_out = sources.get(key, (None, None))
        sources[key] = (old_log or log, old_out or out)
        if card['i'] not in job['gpus']:
            job['gpus'].append(card['i'])
        if pid not in job['pids']:
            job['pids'].append(pid)
    add_start_times(jobs.values(), PROC)
    for key, job in jobs.items():
        try:
            enrich(job, *sources[key], warnings)
        except Exception:
            warnings.append(job['name'] + ' 进度来源解析失败')
    return dict(cards=sorted(cards.values(), key=lambda c: c['i']), jobs=list(jobs.values()),
                warnings=warnings, relay=None, at=int(time.time()))


if __name__ == '__main__':
    try:
        print(json.dumps(probe(), allow_nan=False))
    except Exception as exc:
        print(json.dumps({'failure': type(exc).__name__, 'code': getattr(exc, 'returncode', None)}))
