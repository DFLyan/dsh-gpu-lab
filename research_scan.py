"""Bounded read-only evidence extraction, not an interpreter for project records."""
from contextlib import contextmanager
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import stat


_ROOT_FILES = {'WORKLOG.md', 'RUNNING_JOBS.md', 'benchmark_results_log.md',
               'experiment_registry.md', 'experiment_backlog.md'}
_DIRS = {'reports', 'plans'}
_SAMPLE = re.compile(r'^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}__\d+\.json$', re.I)
_FILE_DATE = re.compile(r'20\d{2}[-_]?\d{2}[-_]?\d{2}')
_EXCLUDE = re.compile(r'gpu[-_]lab|^research\.json$|cache|credentials?|secret|password|private|'
                      r'session|conversation|chat|messages?|prompt|tokens?|auth|dotenv|cookie|api[-_]?key', re.I)
_SENSITIVE = re.compile(r'password|passwd|api[_ -]?key|secret|private key|authorization|bearer|'
                        r'\btoken\b|[_-]token\b|cookie|credentials?|口令|密码|密钥|凭据|sk-[\w-]{10,}|'
                        r'\bssh\b|\bsudo\b|\bcurl\b|\bexport\b|-----BEGIN|\x00', re.I)
_ID = re.compile(r'(?<![a-zA-Z0-9_])([0-9a-fA-F]{12})(?![a-zA-Z0-9_])')
_LABEL = re.compile(r'(?:计划|\bplan)(?:[ _-]?(?:编号|号|ID))?[ \t:=：#`*\["\']{0,12}$', re.I)
_DATE = re.compile(r'(?<!\d)(20\d\d-\d\d-\d\d)(?!\d)')
_TOPIC = re.compile(r'(?:科研主线|研究主线|研究方向|主线|\btopic|\bresearch line)\s*[:：=]\s*([^|;；，,。`【】\[\]]{1,80})', re.I)
_TOPIC_END = re.compile(r'(?:\s+[-–—·]|计划(?:编号|号|ID)?[\s:：=#]|任务编号|进度[:：\s]|(?:实验)?结果[:：\s]|'
                        r'下一步|(?:已完成|运行中|已保存|阶段)\s*[:：]?|20\d\d-\d\d-\d\d|[0-9a-f]{12}|'
                        r'\d+\s*(?:/\s*\d+|%)|\b(?:plan(?:[ _-]?id)?|progress|results?|next|steps?|status|id)\b)', re.I)
_RESULT = re.compile(r'(?:评测结果|实验结果|结论|实测指标|结果|\bresults?|\bfindings?|\bconclusion)\s*[:：=]\s*\S', re.I)
_PENDING = re.compile(r'预计|预期|尚未|未出|暂无|未完成|待验证|待评|计划中|待定|假设|未定|未评|未判定|'
                      r'\b(?:TBD|pending|unknown|expected|planned|hypothesis|not yet|N/A|null|none)\b|[?？]', re.I)
_NEXT = re.compile(r'(?:下一步(?:方案|计划)?|后续方案|接下来|后续计划|\bnext(?: steps?)?)\s*[:：=]\s*\S', re.I)
_PATHS = re.compile(r'https?://\S+|(?<![a-zA-Z0-9./])(?:/|~/|\.\.?/|[A-Za-z]:\\)[^\s`>)]+|'
                    r'[\w.+-]+@[\w.-]+|\b(?:\d{1,3}\.){3}\d{1,3}\b|[a-zA-Z0-9_+=-]{30,}')
_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_KINDS = ('result', 'next', 'progress', 'plan')
_MAX_FILES, _MAX_ENTRIES, _MAX_BYTES = 1024, 16000, 32 << 20
_CACHE_LIMIT = 5 << 20


@contextmanager
def _directory(path):
    fd = os.open(path.anchor or '.', _DIR_FLAGS)
    try:
        for part in path.parts[bool(path.anchor):]:
            if part == '..':
                raise ValueError('invalid records root')
            child = os.open(part, _DIR_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _priority(name):
    match = _FILE_DATE.search(name)
    stamp = re.sub('[-_]', '', match[0]) if match else ''
    return stamp, name


def _entries(fd, budget, stats, suffix, prefix=''):
    # List a bounded number of names even in a directory full of unrelated assets.
    if not prefix:
        names = (sorted(_ROOT_FILES) if suffix == '.md' else []) + sorted(_DIRS, reverse=True)
    else:
        names = []
        with os.scandir(fd) as entries:
            for entry in entries:
                if not budget[0]:
                    stats['skipped'] += 1
                    break
                budget[0] -= 1
                name = entry.name
                if name.startswith('.') or _EXCLUDE.search(name) or _SAMPLE.fullmatch(name) or not name.isprintable():
                    continue
                if name.lower().endswith(suffix) or entry.is_dir(follow_symlinks=False):
                    names.append(name)
        names.sort(key=_priority, reverse=True)
    for name in names:
        source = prefix + name
        if len(source) > 210:
            stats['skipped'] += 1
            continue
        try:
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if stat.S_ISDIR(info.st_mode) and source.count('/') < 3 and (prefix or name in _DIRS):
                child = os.open(name, _DIR_FLAGS, dir_fd=fd)
                try:
                    yield from _entries(child, budget, stats, suffix, source + '/')
                finally:
                    os.close(child)
            elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and name.lower().endswith(suffix):
                yield fd, name, source, info
            elif not stat.S_ISDIR(info.st_mode) or suffix == '.md':
                stats['skipped'] += 1
        except FileNotFoundError:
            if prefix:
                stats['skipped'] += 1
        except OSError:
            stats['skipped'] += 1


def _stamp(info):
    return [info.st_mtime_ns, info.st_size, info.st_dev, info.st_ino, info.st_ctime_ns]


def _read(fd, name, stamp):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY
    with os.fdopen(os.open(name, flags, dir_fd=fd), 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or _stamp(info) != stamp:
            raise ValueError
        data = stream.read(info.st_size + 1)
        if len(data) != info.st_size or _stamp(os.fstat(stream.fileno())) != stamp:
            raise ValueError
        return data.decode('utf-8-sig')


def _clean(s):
    if not isinstance(s, str) or len(s) > 4096 or _SENSITIVE.search(s):
        return ''
    s = re.sub(r'\[([^\]]{0,200})\]\([^)]{0,2048}\)', r'\1', s)
    s = _PATHS.sub(' … ', s)
    s = ' '.join(s.split()).strip(' #*-|`')
    return s if s.isprintable() else ''


def _date(s):
    match = _DATE.search(s) if isinstance(s, str) else None
    if match:
        try:
            return date.fromisoformat(match[1]).isoformat()
        except ValueError:
            pass
    return ''


def _markdown(data, known, source):
    heading_date = fence = ''
    heading_topics = set()
    for n, line in enumerate(data.splitlines(), 1):
        line = line.strip()
        if line.startswith(('```', '~~~')):
            if not fence or line.startswith(fence):
                fence = '' if fence else line[:3]
            continue
        if fence or not line or len(line) > 4096:
            continue
        heading = line.startswith('#')
        if heading:
            heading_date, heading_topics = '', set()
        if not heading and not _ID.search(line):
            continue
        text = _clean(line)
        topics = {_TOPIC_END.split(m[1], 1)[0].strip(' #:-·') for m in _TOPIC.finditer(text)} - {''}
        if heading:
            heading_date = _date(text)
            heading_topics = topics
        ids = list(_ID.finditer(text))
        if len({m[1].lower() for m in ids}) != 1:
            continue
        key = ids[0][1].lower()
        if key not in known and not any(_LABEL.search(text[max(0, m.start()-36):m.start()]) for m in ids):
            continue
        kind = 'plan' if source.startswith('plans/') else 'progress'
        if _NEXT.search(text):
            kind = 'next'
        elif (_RESULT.search(text[:240]) or re.search(r'结项[，。；]|未晋级|未过预设继续线', text[:240])) and not _PENDING.search(text):
            kind = 'result'
        labels = sorted(topics or heading_topics)
        evidence = dict(source=f'{source}:{n}', text=text[:240], kind=kind,
                        date=_date(text) or heading_date, topic=labels[0] if labels else '')
        if len(labels) > 1:
            evidence['topicHints'] = labels[:2]
        yield key, evidence


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def _json(data, source):
    # Use only explicit plan fields in the same object. Never inherit a parent plan.
    locations = {}
    for n, line in enumerate(data.splitlines(), 1):
        for key in re.findall(r'"plan_id"\s*:\s*"([a-fA-F0-9]{12})"', line):
            locations.setdefault(key, []).append(n)
    stack = [json.loads(data, object_pairs_hook=_unique)]
    while stack:
        row = stack.pop()
        if isinstance(row, list):
            stack.extend(reversed(row))
        if not isinstance(row, dict):
            continue
        stack.extend(row[k] for k in ('runs', 'experiments', 'plans', 'reports', 'records', 'items') if k in row)
        key = row.get('plan_id')
        if not isinstance(key, str) or not _ID.fullmatch(key) or not locations.get(key):
            continue
        n = locations[key].pop(0)
        key = key.lower()
        topic = _clean(row.get('topic') or row.get('research_line'))[:80]
        for field, kind in [('result','result'), ('conclusion','result'), ('summary','progress'),
                            ('progress','progress'), ('next','next'), ('next_steps','next'), ('plan','plan')]:
            values = row.get(field)
            for value in (values[:8] if isinstance(values, list) else [values]):
                text = _clean(value)
                if not text or any(m[1].lower() != key for m in _ID.finditer(text)):
                    continue
                yield key, dict(source=f'{source}:{n}', text=text[:240],
                                kind='progress' if kind == 'result' and _PENDING.search(text) else kind,
                                date=_date(row.get('date')), topic=topic)


def _keep(groups, key, evidence):
    if key not in groups and len(groups) >= 2048:
        return
    bucket = groups.setdefault(key, {}).setdefault(evidence['kind'], [])
    if evidence not in bucket:
        bucket.append(evidence)
        bucket.sort(key=lambda x: x['date'])
        if len(bucket) > 3:
            # Retain topic conflicts even when rolling excerpts evict the original
            # label. Two distinct labels suffice to force human review.
            hints = {t for item in bucket for t in (item.get('topicHints') or [item['topic']]) if t}
            del bucket[:-3]
            if hints:
                bucket[-1] = dict(bucket[-1], topicHints=sorted(hints)[:2])


def _flat(groups):
    return {key: [item for kind in _KINDS for item in kinds.get(kind, [])] for key, kinds in groups.items()}


def scan(root: Path, tasks: list[dict], cache: dict):
    """Return all evidence (including cache hits), replacement cache, and file counters."""
    stats = dict(scanned=0, reused=0, skipped=0)
    known = {t['id'].lower() for t in tasks if isinstance(t.get('id'), str) and _ID.fullmatch(t['id'])}
    signature = hashlib.sha256(('v3:' + str(root) + ':' + ','.join(sorted(known))).encode()).hexdigest()
    previous = cache.get('files') if isinstance(cache, dict) and cache.get('signature') == signature else None
    previous = previous if isinstance(previous, dict) else {}
    files, groups = {}, {}
    remaining, capacity = _MAX_BYTES, _CACHE_LIMIT - 1024
    try:
        with _directory(Path(root)) as fd:
            entries = (e for ext in ('.md', '.json') for e in _entries(fd, [_MAX_ENTRIES], stats, ext))
            for index, (parent, name, source, info) in enumerate(entries):
                if index >= _MAX_FILES:
                    stats['skipped'] += 1
                    break
                is_json = name.lower().endswith('.json')
                if info.st_size > min(remaining, 256 << 10 if is_json else 4 << 20):
                    stats['skipped'] += 1
                    continue
                remaining -= info.st_size
                stamp = _stamp(info)
                record = previous.get(source)
                try:
                    if isinstance(record, dict) and record.get('stamp') == stamp:
                        stats['reused'] += 1
                    else:
                        data = _read(parent, name, stamp)
                        rows = _json(data, source) if is_json else _markdown(data, known, source)
                        part = {}
                        for key, evidence in rows:
                            _keep(part, key, evidence)
                        record = dict(stamp=stamp, evidence=_flat(part))
                        stats['scanned'] += 1
                    size = len(json.dumps({source: record}, ensure_ascii=False).encode())
                    if size <= capacity:
                        files[source] = record
                        capacity -= size
                    for key, items in record['evidence'].items():
                        for evidence in items:
                            _keep(groups, key, evidence)
                except (OSError, ValueError, RecursionError, OverflowError):
                    stats['skipped'] += 1
    except FileNotFoundError:
        return {}, {}, stats
    return _flat(groups), dict(signature=signature, files=files), stats
