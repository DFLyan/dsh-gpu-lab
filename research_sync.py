"""Merge evidence into a separate, versioned overlay. Never write the research journal."""
from contextlib import contextmanager
from copy import deepcopy
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import stat
import time


VERSION = 1
MAX_BYTES = 16 * 1024 * 1024
MAX_PLANS = 2048
ID = re.compile('[0-9a-f]{12}')
COUNT_KEYS = ('scanned', 'reused', 'skipped')


def _scan(root, tasks, cache):
    # Only execute the installed scanner, not a module from the workspace.
    return runpy.run_path(str(Path(__file__).with_name('research_scan.py')))['scan'](root, tasks, cache)


def _scan_history(root, cache):
    return runpy.run_path(str(Path(__file__).with_name('history_scan.py')))['scan_history'](root, cache)


def _history_groups(records):
    # Group by topic, never by a synthetic GPU plan. Weak mentions need their own decision.
    groups = {}
    for item in records:
        topic = _name(item['topic'])
        strong = item.get('strong') is True
        key = hashlib.sha256(_encode([topic, strong])).hexdigest()
        group = groups.setdefault(key, dict(name=topic, strong=strong, entries=[]))
        _check(item['kind'] in ('plan','result','progress','correction'))
        entry = {k:_text(item[k]) for k in ('topic','name','date','source','text','kind')}
        if entry['source'] and entry['name'] and entry not in group['entries']:
            group['entries'].append(entry)
    return groups


def _merge_history(output, data, projects, lines):
    groups = data.get('history', {})
    choices = data.get('historyChoices', {})
    _check(isinstance(groups, dict) and len(groups) <= 200)
    existing = list(projects)
    default = existing[0] if len(existing)==1 else Path(data['root']).name if not existing else None
    count = 0
    for key, group in groups.items():
        _check(re.fullmatch('[a-f0-9]{64}', key))
        topic = _name(group['name'])
        entries = group['entries']
        if not entries:
            continue
        choice = choices.get(key)
        if choice:
            project, name = _name(choice['project']), _name(choice['line'])
        elif default and group.get('strong') is True:
            project, name = default, topic
        else:
            output['pending'].append(dict(historyKey=key, name=topic, evidence=entries))
            continue
        if project not in projects:
            projects[project] = dict(name=project, updated='', lines=[])
            output['projects'].append(projects[project])
        if (project, name) not in lines:
            line = dict(name=name, question='', summary='', stage='', status='historical',
                        source='', next=[], runs=[])
            projects[project]['lines'].append(line)
            lines[project, name] = line
        line = lines[project, name]
        history = line.setdefault('history', [])
        for entry in entries:
            if entry not in history:
                history.append(entry)
                count += 1
        history.sort(key=lambda e:e['date'], reverse=True)
    output['sync']['historyCount'] = count
    for key in COUNT_KEYS:
        output['sync']['history'+key.title()] = data.get('historyStats', {}).get(key, 0)


def _check(ok, reason='invalid'):
    if not ok:
        raise ValueError(reason)


def _text(value, size=600):
    _check(isinstance(value, str) and len(value) <= size and '\x00' not in value)
    value.encode('utf-8')
    return value.strip()


def _name(value):
    value = _text(value)
    _check(value and value.isprintable())
    return value


def _encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


@contextmanager
def _directory(path, write):
    """All file operations are anchored in a non-symlinked directory."""
    flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW
    fd = os.open(path.anchor or '.', flags)
    try:
        _check(path.name not in ('', '..') and '..' not in path.parts)
        for part in path.parent.parts[bool(path.anchor):]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        if write:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError('busy') from None
        yield fd
    finally:
        os.close(fd)


def _read(fd, name):
    try:
        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return None
    _check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY,
                           dir_fd=fd), 'rb') as stream:
        info = os.fstat(stream.fileno())
        _check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.geteuid())
        raw = stream.read(MAX_BYTES + 1)
    _check(len(raw) <= MAX_BYTES, 'limit')
    data = json.loads(raw.decode())
    _check(isinstance(data, dict) and data.get('version') == VERSION)
    _check(isinstance(data['cache'], dict) and isinstance(data['rows'], dict))
    _check(len(data['rows']) <= MAX_PLANS and type(data['at']) is int)
    _check(all(type(data[k]) is int and data[k] >= 0 for k in COUNT_KEYS))
    _check(re.fullmatch('[0-9a-f]{32}', data['token']))
    return data


def _write(fd, name, data):
    raw = _encode(data)
    _check(len(raw) <= MAX_BYTES, 'limit')
    tmp = '.sync-' + secrets.token_hex(16)
    stream = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
    try:
        with os.fdopen(stream, 'wb') as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, name, src_dir_fd=fd, dst_dir_fd=fd)
        os.fsync(fd)
    finally:
        try:
            os.unlink(tmp, dir_fd=fd)
        except FileNotFoundError:
            pass


def _evidence(items):
    """Keep bounded quotations with a source; topics are only classification hints."""
    records, topics = {}, set()
    for item in items:
        kind = item['kind']
        _check(kind in ('result', 'progress', 'next', 'plan'))
        source = _text(item['source'], 1024)
        text = _text(item['text'], 4096)
        if not text or not source:
            continue
        date = _text(item.get('date', ''), 80)
        if item.get('topic'):
            topics.add(_name(item['topic']))
        key = kind, text
        if key not in records or date > records[key]['date']:
            records[key] = dict(kind=kind, text=text, date=date, source=source)
    newest = sorted(records.values(), key=lambda x: x['date'], reverse=True)
    # Avoid a stream of status messages crowding out the most recent result or plan.
    keep = {kind: 0 for kind in ('result', 'progress', 'next', 'plan')}
    selected = []
    for entry in newest:
        kind = entry['kind']
        if keep[kind] < 3:
            selected.append(entry)
            keep[kind] += 1
    return selected, topics


def _empty(base, error=False):
    sync = dict(at=0, scanned=0, reused=0, skipped=0, linked=0, revision='')
    if error:
        sync['error'] = True
    return dict(base, pending=[], sync=sync)


def _revision(base, data):
    return hashlib.sha256(data['token'].encode() + _encode(base['projects'])).hexdigest()


def _view(base, data):
    if data is None:
        return _empty(base)
    output = _empty(deepcopy(base))
    projects = {p['name']: p for p in output['projects']}
    lines, runs, created = {}, {}, set()
    for p in projects.values():
        for line in p['lines']:
            lines[p['name'], line['name']] = line
            for run in line['runs']:
                runs[run['id']] = (line, run)
    linked = 0
    for key, row in data['rows'].items():
        _check(ID.fullmatch(key))
        name = _text(row['name'])
        evidence, _ = _evidence(row['evidence'])
        if key in runs:
            # A later handwritten assignment always overrides a prior overlay assignment.
            line, run = runs[key]
        elif 'project' in row:
            project, title = _name(row['project']), _name(row['line'])
            if project not in projects:
                projects[project] = dict(name=project, updated='', lines=[])
                output['projects'].append(projects[project])
            if (project, title) not in lines:
                line = dict(name=title, question='', summary='', status='planned', source='',
                            stage='', next=[], runs=[])
                projects[project]['lines'].append(line)
                lines[project, title] = line
                created.add(id(line))
            line = lines[project, title]
            result = next((e for e in evidence if e['kind'] == 'result'), None)
            latest = result or (evidence[0] if evidence else {})
            run = dict(id=key, name=name, result=result['text'] if result else '',
                       date=latest.get('date', ''), source=latest.get('source', ''))
            line['runs'].append(run)
            runs[key] = line, run
        else:
            output['pending'].append(dict(id=key, name=name, evidence=evidence))
            continue
        linked += 1
        run['evidence'] = evidence

    _merge_history(output, data, projects, lines)
    _check(len(projects) <= 32 and len(lines) <= 256 and len(runs) <= MAX_PLANS
           and all(len(p['lines']) <= 64 for p in projects.values()), 'limit')
    for line in lines.values():
        items = sorted((e for r in line['runs'] for e in r.get('evidence', [])),
                       key=lambda x: x['date'], reverse=True)
        steps = (e['text'] for e in items if e['kind'] == 'next' and e['text'] not in line.get('next', []))
        line['autoNext'] = list(dict.fromkeys(steps))[:8]
        if id(line) not in created or not items:
            continue
        event = next((e for e in items if e['kind'] in ('progress', 'result')), None)
        finding = next((e for e in items if e['kind'] == 'result'), event or items[0])
        stage = next((e for e in items if e['kind'] == 'progress'), event or items[0])
        line.update(summary=finding['text'], source=finding['source'],
                    stage=' · '.join(filter(None, (stage['date'], stage['text'][:120]))),
                    status='active' if event else 'planned')
    output['sync'].update({k: data[k] for k in ('at', *COUNT_KEYS)},
                          revision=_revision(base, data), linked=linked)
    return output


def load_synced(base, state):
    """Read-only snapshot. An invalid overlay must never break ordinary telemetry."""
    if base.get('error'):
        return _empty(base, True)
    try:
        state = Path(state)
        with _directory(state, False) as fd:
            return _view(base, _read(fd, state.name))
    except FileNotFoundError:
        return _empty(base)
    except Exception:
        return _empty(base, True)


def _refresh(base, root, tasks, old):
    owned = {r['id'] for p in base['projects'] for line in p['lines'] for r in line['runs']}
    # Known journal IDs are also valid anchors on a new host with an empty queue.
    known = {t['id'] for t in tasks}
    evidence, cache, counts = _scan(root, tasks + [{'id': k} for k in sorted(owned-known)], old.get('cache', {}))
    _check(isinstance(cache, dict) and isinstance(evidence, dict))
    _check(all(type(counts[k]) is int and counts[k] >= 0 for k in COUNT_KEYS))
    task_map = {t['id']: t for t in tasks if ID.fullmatch(t['id'])}
    names = [p['name'] for p in base['projects']]
    default = names[0] if len(names) == 1 else root.name if not names or root.name in names else None
    rows = {}
    for key in dict.fromkeys([*task_map, *evidence, *old.get('rows', {})]):
        if not ID.fullmatch(key):
            continue
        task = task_map.get(key, {})
        if task.get('status') in ('cancelled', 'canceled'):
            continue
        previous = old.get('rows', {}).get(key, {})
        items, topics = _evidence(evidence.get(key, []))
        if not task and not items and not previous.get('confirmed'):
            continue
        name = task.get('name') or previous.get('name') or (items[0]['text'] if items else key)
        # An explicit line label in a registered title is useful even without a report.
        tag = re.match(r'^[【\[]\s*(?:主线|科研主线|topic|research line)\s*[:：]\s*([^\]】\n]{1,80})[】\]]', task.get('name',''), re.I)
        if tag and tag[1].strip() and tag[1].isprintable():
            topics.add(tag[1].strip())
        row = rows[key] = dict(name=_text(name[:600]), evidence=items)
        if key in owned:
            continue
        if previous.get('confirmed'):
            row.update(project=previous['project'], line=previous['line'], confirmed=True)
        elif default and len(topics) == 1:
            row.update(project=default, line=next(iter(topics)))
    _check(len(rows) <= MAX_PLANS, 'limit')
    history, history_cache, stats = _scan_history(root, old.get('historyCache', {}))
    return dict(version=VERSION, root=str(root), rows=rows, at=int(time.time()), cache=cache,
                history=_history_groups(history), historyCache=history_cache, historyStats=stats,
                historyChoices=old.get('historyChoices', {}),
                **{k: counts[k] for k in COUNT_KEYS})


def sync_research(base, root, state, tasks, request):
    """Scan on {}, or confirm one pending plan using the exact revision last displayed."""
    try:
        _check(not base.get('error') and isinstance(request, dict))
        state, root = Path(state), Path(root).absolute()
        with _directory(state, True) as fd:
            old = _read(fd, state.name)
            if old:
                _check(old['root'] == str(root), 'conflict')
                view = _view(base, old)
            if not request:
                data = _refresh(base, root, tasks, old or {})
            else:
                field = 'historyKey' if 'historyKey' in request else 'id'
                _check(set(request) == {field, 'project', 'line', 'revision'})
                _check(old and request['revision'] == view['sync']['revision'], 'conflict')
                key = _name(request[field])
                _check(any(r.get(field) == key for r in view['pending']))
                data = old
                choice = dict(project=_name(request['project']), line=_name(request['line']))
                if field == 'historyKey':
                    data.setdefault('historyChoices', {})[key] = choice
                else:
                    _check(not any(t['id'] == key and t.get('status') in ('cancelled', 'canceled')
                                   for t in tasks), 'conflict')
                    data['rows'][key].update(**choice, confirmed=True)
            data['token'] = secrets.token_hex(16)
            result = _view(base, data)
            _write(fd, state.name, data)
            return result
    except ValueError as exc:
        if str(exc) in ('busy', 'conflict', 'invalid', 'limit'):
            raise
        raise ValueError('invalid') from None
    except Exception:
        raise ValueError('unavailable') from None
