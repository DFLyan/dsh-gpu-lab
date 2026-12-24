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


def worker_log(base, current):
    # A worker may write progress to a separate stream and leave only warnings
    # on stdout. Resolve an actual writable FD, never guess a path from rank.
    if current and current.name == 'run.log':
        return current
    candidates = set()
    try:
        with os.scandir(base / 'fd') as entries:
            for index, fd in enumerate(entries):
                if index >= 256:
                    return current  # incomplete enumeration cannot establish uniqueness
                try:
                    path = Path(os.readlink(fd.path))
                    if path.name != 'run.log' or not re.fullmatch('[A-Z]', path.parent.name) or not allowed(path):
                        continue
                    info = (base / 'fdinfo' / fd.name).read_text()
                    flags = re.search(r'(?m)^flags:\s*([0-7]+)$', info)
                    if (flags and int(flags[1], 8) & os.O_ACCMODE in (os.O_WRONLY, os.O_RDWR)
                            and path.is_file() and path.samefile(fd.path)):
                        candidates.add(path)
                except (OSError, ValueError, RuntimeError):
                    continue
    except OSError:
        return current
    return candidates.pop() if len(candidates) == 1 else current


def group_progress(text, log, job, state):
    # Read complete optimizer-group reports, not arbitrary n/N fractions or rollout bars.
    from datetime import datetime
    pattern = re.compile(r'''(?m)^(\d{4}-\d\d-\d\dT[0-9:.+-]{8,28}Z?) ([A-Z]) (\d{1,12})/(\d{1,12}) '''
                         r'''\{['"]step['"]:\s*(\d{1,12}),[^\r\n]{0,1024}?['"]loss['"]:\s*([-+\d.eE]{1,32})[,}][^\r\n]{0,1024} group_s=(\d{1,6}(?:\.\d{1,8})?)\r?\n''')
    if not log or ' group_s=' not in text:
        return None
    rows = pattern.findall(text)[-101:]
    if not rows:
        return None
    stamp, arm, a, b, reported, loss, seconds = rows[-1]
    step, total = int(a), int(b)
    meta = (state or {}).get('identity') or {}
    if (arm != log.parent.name or meta.get('arm', arm) != arm or a != reported or
            not 0 < step <= total or
            (job.get('total') and total != job['total'])):
        return None
    try:
        end, value = datetime.fromisoformat(stamp).timestamp(), float(loss)
    except (ValueError, OverflowError, OSError):
        return None
    if not -1e300 < value < 1e300 or float(seconds) <= 0:
        return None
    if end < (job.get('started_at') or 0) - 1 or not -60 <= time.time() - end <= 600:
        return None
    if step < (job.get('saved') or 0):
        # The checkpoint is committed before the matching log line is flushed.
        # Keep the confirmed identity and saved step, not the prior loss/ETA.
        if (meta.get('arm') == arm and job['saved'] - step == meta.get('updates_per_group')
                and time.time() - end <= 120):
            job['arm'] = arm
        return None
    job.update(step=step, total=total, loss=f'{value:.7g}', arm=arm)
    # A group can include several optimizer updates. Use measured elapsed time per
    # step across a contiguous suffix, dropping previous attempts after a restart.
    stride, last, start, count = meta.get('updates_per_group'), step, end, 0
    for ts, branch, n, target, counter, _, duration in reversed(rows[:-1]):
        diff = last - int(n)
        if branch != arm or target != b or n != counter or diff <= 0 or (stride and stride != diff):
            break
        try:
            t = datetime.fromisoformat(ts).timestamp()
        except (ValueError, OverflowError, OSError):
            break
        if t >= start or float(duration) <= 0 or t < (job.get('started_at') or 0) - 1:
            break
        stride, last, start, count = diff, int(n), t, count + 1
    if count >= 2:
        job['basis'] = f'{count} groups · {stride} steps/group'
        return (end - start) / (step - last)
    return None


def enrich(job, log, out, warnings):
    describe_run(job, log, out)
    text, modified = read_tail(log)
    job.update(log='log' if text else '', out='output' if out else '', step=None, loss=None)
    state = None
    folder = allowed(out)
    grouped = log and ' group_s=' in text and re.fullmatch('[A-Z]', log.parent.name)
    if not out and grouped:
        folder = allowed(log.parent)
    if folder and folder.is_dir():
        # Never follow checkpoint symlinks beyond an approved root.
        candidates = (p for p in folder.glob('checkpoint-*') if re.fullmatch(r'checkpoint-[0-9]{1,16}', p.name))
        recent = sorted(candidates, key=lambda p: int(p.name[11:]), reverse=True)[:8]
        for location in (*recent, folder):
            content, _ = read_tail(location / 'trainer_state.json', 4194304)
            if not content:
                continue
            try:
                candidate = json.loads(content)
                step, total = candidate.get('global_step'), candidate.get('max_steps')
            except (ValueError, AttributeError):
                continue
            if (type(step) is not int or not 0 <= step < 2**53 or
                    (positive(total) and step > total) or
                    (location != folder and int(location.name[11:]) != step)):
                continue
            state = candidate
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
    if modified < (job.get('started_at') or 0) - 1 or not -60 <= time.time() - modified <= 600:
        warnings.append(job['name'] + ' 日志过期或时间异常')
        return
    if re.search(r'CUDA out of memory|ChildFailedError|Traceback \(most recent call last\)', text[-8192:]):
        warnings.append(job['name'] + ' 日志尾部含错误，需核查')
    if not grouped:
        losses = re.findall(r'''['"]loss['"]:\s*['"]?([-+\d.eE]{1,32})''', text)
        if losses:
            job['loss'] = loss_text(float(losses[-1]))
    bars = train_bars(text)
    speed = group_progress(text, log, job, state)
    if grouped and 'arm' not in job:
        warnings.append(job['name'] + ' 分组日志过期或与断点不一致')
    if bars and not grouped:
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
            job.update(speed=round(speed, 4), eta=eta, basis=job.get('basis','tqdm 实测速率'))


def train_bars(text):
    # Do not present loading, validation or dataset progress as optimizer steps.
    lines = (line for line in text.splitlines() if not re.search(
        r'loading|downloading|preparing|mapping|validation|evaluat|checkpoint shards|加载|评测', line, re.I))
    return re.findall(r'\|\s*(\d{1,15})/(\d{1,15})\s*\[[^\]\n\r]{0,256}?,\s*(\d{1,12}(?:\.\d{1,8})?)(s/it|it/s)(?:,|\])', '\n'.join(lines))


def account_scope(base):
    # The probe runs on each node. Its own effective UID is the local/SSH
    # account there; /proc directory ownership may instead be root.
    try:
        line = next(row for row in (base / 'status').read_bytes().splitlines() if row.startswith(b'Uid:'))
        fields = line.split()[1:]
        if len(fields) == 4 and all(value.isdigit() for value in fields):
            return 'own' if all(int(value) == os.geteuid() for value in fields) else 'external'
    except (OSError, StopIteration, ValueError):
        pass
    return 'unknown'


def describe(pid):
    base = PROC / pid
    fields = (base / 'stat').read_bytes().rsplit(b')', 1)[1].split()
    pp, started = fields[1].decode(), int(fields[19])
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
    if int(pp) > 1 and account_scope(PROC / pp) == 'own':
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
        log = worker_log(base, log)
        for arg, following in zip(args, args[1:]):
            key, sep, value = arg.partition('=')
            if not sep:
                value = following
            if key in ('paths.output_dir', '--output_dir', '--output-dir', 'trainer.output_dir') and value:
                out = allowed(Path(os.readlink(base / 'cwd')) / value if not value.startswith('/') else value)
            if key in ('trainer.max_steps', '--max_steps', '--max-steps') and re.fullmatch('[0-9]{1,15}', value):
                maximum = int(value)
    # Discard hints and log locations if credentials changed or the PID was reused.
    if (account_scope(base) != 'own' or
            int((base / 'stat').read_bytes().rsplit(b')', 1)[1].split()[19]) != started):
        raise ValueError('process changed')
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
        scope = account_scope(PROC / pid)
        if scope != 'own':
            card[scope] = card.get(scope, 0) + 1
            continue
        try:
            parent, label, log, out, maximum = describe(pid)
        except Exception:
            card['unknown'] = card.get('unknown', 0) + 1
            continue
        key = (parent, label)
        job = jobs.setdefault(key, dict(ownAccount=True, parent=parent, name=label, log='', out='', total=maximum, gpus=[], pids=[]))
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
