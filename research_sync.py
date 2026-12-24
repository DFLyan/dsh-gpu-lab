"""Merge evidence into a separate, versioned overlay. Never write the research journal."""
from collections import Counter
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
CLASSIFICATION_VERSION = 2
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
    # Preserve stable keys for both the strong and supporting history groups.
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


def _history_fingerprints(groups):
    # A shifted line number is not a removal. Only retain the aggregate delta,
    # never stale excerpts from deleted, inaccessible, or rotated sources.
    return Counter((e['topic'], e['name'], e['text']) for g in groups.values() for e in g['entries'])


def _catalog(base, data):
    """Stable project/line anchors, never inferred from other predictions."""
    projects = {p['name'] for p in base['projects']}
    pairs = {(p['name'], line['name']) for p in base['projects'] for line in p['lines']}
    for project, titles in data.get('manualProjects', {}).items():
        projects.add(_name(project))
        pairs.update((project, _name(t)) for t in titles)
    return projects, pairs


def _mentions(text, names):
    # Project tokens have ASCII boundaries but can touch Chinese prose.
    text = text.casefold()
    return {name for name in names if len(name) > 1 and name.casefold() in text and
            re.search((r'(?<![a-z0-9])' if name[0].isascii() else '') + re.escape(name.casefold()) +
                      (r'(?![a-z0-9])' if name[-1].isascii() else ''), text)}


def _history_targets(base, data, known):
    groups = data.get('history', {})
    choices = data.get('historyChoices', {})
    projects, _ = _catalog(base, data)
    # The records directory belongs to the journal, not whichever plan was moved last.
    names = [p['name'] for p in base['projects']]
    default = names[0] if len(names) == 1 else Path(data['root']).name if not names else None
    # Moving one batch to another project, even with the original line name,
    # must not turn that destination into proof for its sibling batch.
    independent = {(p['name'], line['name']) for p in base['projects'] for line in p['lines']}
    independent.update((r['project'], r['line']) for r in data['rows'].values()
                       if 'project' in r and (r.get('confirmed') or not r.get('method')))
    history_only = {(c['project'], c['line']) for c in choices.values()} - independent
    known = known - history_only
    strong = {g['name'].casefold() for g in groups.values() if g['strong']}
    targets = {}
    for key, group in groups.items():
        topic = _name(group['name'])
        if key in choices:
            choice = choices[key]
            targets[key] = (_name(choice['project']), _name(choice['line']))
            continue
        # A history key covers the entire batch. Do not silently move mixed-project evidence.
        scopes = {frozenset(_mentions(e['name'], projects)) for e in group['entries']}
        if len(scopes) != 1 or (not group['strong'] and any(_negative(e['name']) for e in group['entries'])):
            continue
        scope = scopes.pop()
        if len(scope) > 1:
            continue
        candidates = {pair for pair in known if pair[1].casefold() == topic.casefold()
                      and (not scope or pair[0] in scope)}
        owner = next(iter(scope), default)
        if not candidates and owner and topic.casefold() in strong:
            candidates.add((owner, topic))
        if len(candidates) == 1:
            targets[key] = next(iter(candidates))
    return targets


def _merge_history(output, data, projects, lines, targets):
    groups = data.get('history', {})
    choices = data.get('historyChoices', {})
    _check(isinstance(groups, dict) and len(groups) <= 200)
    count = 0
    for key, group in groups.items():
        _check(re.fullmatch('[a-f0-9]{64}', key))
        topic = _name(group['name'])
        entries = group['entries']
        if not entries:
            continue
        if key not in targets:
            output['pending'].append(dict(historyKey=key, name=topic, evidence=entries))
            continue
        project, name = targets[key]
        output['assignments'].append(dict(historyKey=key, name=topic, project=project, line=name,
            method='manual' if key in choices else 'history', match='' if key in choices else topic,
            count=len(entries), evidence=entries))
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
    output['sync']['historyRemovedCount'] = data.get('historyRemovedCount', 0)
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
        topics.update(_name(t) for t in item.get('topicHints', []))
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
    return dict(base, pending=[], assignments=[], sync=sync)


def _revision(base, data):
    return hashlib.sha256(data['token'].encode() + _encode(base['projects'])).hexdigest()


def _remember_destinations(data):
    # Migrate old choices before pruning a cancelled row or changing its destination.
    # Keep only names, never the cancelled task or a copy of its evidence.
    catalog = data.setdefault('manualProjects', {})
    saved_plans = data.setdefault('planChoices', {})
    for key, row in data['rows'].items():
        if row.get('confirmed'):
            saved_plans[key] = dict(project=_name(row['project']), line=_name(row['line']))
    _check(len(saved_plans) <= MAX_PLANS, 'limit')
    choices = list(saved_plans.values())
    choices.extend(data.get('historyChoices', {}).values())
    for choice in choices:
        project, line = _name(choice['project']), _name(choice['line'])
        saved = catalog.setdefault(project, [])
        if line not in saved:
            saved.append(line)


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
    _, trusted = _catalog(base, data)
    for key, row in data['rows'].items():
        _check(ID.fullmatch(key))
        name = _text(row['name'])
        evidence, _ = _evidence(row['evidence'])
        if key in runs:
            # A later handwritten assignment always overrides a prior overlay assignment.
            line, run = runs[key]
        elif 'project' in row:
            project, title = _name(row['project']), _name(row['line'])
            if row.get('confirmed') or not row.get('method'):
                trusted.add((project, title))
            output['assignments'].append(dict(id=key, name=name, project=project, line=title,
                method='manual' if row.get('confirmed') else row.get('method','topic'),
                match='' if row.get('confirmed') else row.get('match',title), count=1, evidence=evidence))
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

    _merge_history(output, data, projects, lines, _history_targets(base, data, trusted))
    # Empty, manually created destinations must survive a refresh. Add them last so
    # they cannot change the default project for unrelated historical evidence.
    for project, titles in data.get('manualProjects', {}).items():
        project = _name(project)
        if project not in projects:
            projects[project] = dict(name=project, updated='', lines=[])
            output['projects'].append(projects[project])
        for title in titles:
            title = _name(title)
            if (project, title) not in lines:
                line = dict(name=title, question='', summary='', status='empty', source='',
                            stage='', next=[], runs=[])
                projects[project]['lines'].append(line)
                lines[project, title] = line
    _check(len(projects) <= 32 and len(lines) <= 256 and len(runs) <= MAX_PLANS
           and all(len(p['lines']) <= 64 for p in projects.values()), 'limit')
    for line in lines.values():
        items = sorted((e for r in line['runs'] for e in r.get('evidence', [])),
                       key=lambda x: x['date'], reverse=True)
        steps = (e['text'] for e in items if e['kind'] == 'next' and e['text'] not in line.get('next', []))
        line['autoNext'] = list(dict.fromkeys(steps))[:8]
        if id(line) not in created:
            continue
        finished = all(data['rows'][r['id']].get('status') == 'done' for r in line['runs'])
        if finished:
            line['status'] = 'done'
        if not items:
            continue
        event = next((e for e in items if e['kind'] in ('progress', 'result')), None)
        finding = next((e for e in items if e['kind'] == 'result'), event or items[0])
        stage = next((e for e in items if e['kind'] == 'progress'), event or items[0])
        line.update(summary=finding['text'], source=finding['source'],
                    stage=' · '.join(filter(None, (stage['date'], stage['text'][:120]))),
                    status='done' if finished else 'active' if event else 'planned')
    output['sync'].update({k: data[k] for k in ('at', *COUNT_KEYS)},
                          revision=_revision(base, data), linked=linked)
    if data.get('classificationVersion') != CLASSIFICATION_VERSION:
        output['sync']['requiresScan'] = True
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


_WORDS = re.compile(r'[a-zA-Z][a-zA-Z0-9]*|[\u3400-\u9fff]+')
_TAG = re.compile(r'[【\[]\s*(?:主线|科研主线|topic|research line)\s*[:：]\s*([^\]】\n]{1,80})[】\]]', re.I)
_COMMON = set('training testing validation evaluation experiment baseline compare model stage phase checkpoint pretrain smoke benchmark dataset batch reward repeat resume debug server local deployment single paired distributed inference shared default shard split train aligned compare official random safety expert reference final after before control results result'.split())


def _negative(title):
    return re.search(r'不涉及|不属于|无关|不动|排除|不含|不做|不用|不使用|不是|非(?!常)|\b(?:not|no|without|exclude|unrelated)\b', title, re.I)


def _signals(title):
    # Use distinctive compound terms, not hardware, dates, shard IDs or a generic operation.
    for word in _WORDS.findall(title[:600]):
        if word.isascii():
            if len(word) >= 5 and word.casefold() not in _COMMON and not re.fullmatch(r'(?i)(?:[a-z]+\d+|[a-f\d]{8,})', word):
                yield word.casefold()
        else:
            for part in re.split('单卡|四卡|八卡|前四卡|分片|评测|配对|训练|验收|验证|对照|复验|冷启|测试|实验|独占|正式|部署|空闲|排队|续跑|运行|完成|启动|固定|独立', word):
                for i in range(len(part)-5):
                    yield part[i:i+6]


def _classify(base, data, owned):
    # Only the journal and explicit human choices teach title similarity. Do not feed
    # guesses back into the next pass or let two pending shards validate each other.
    rows = data['rows']
    projects, trusted = _catalog(base, data)
    terms = {}
    def learn(pair, title):
        trusted.add(pair)
        for term in _signals(title):
            terms.setdefault(term, set()).add(pair)
    for project in base['projects']:
        for line in project['lines']:
            pair = project['name'], line['name']
            trusted.add(pair)
            for run in line['runs']:
                learn(pair, run.get('name', ''))
                learn(pair, rows.get(run['id'], {}).get('name', ''))
    for key, row in rows.items():
        if key not in owned and row.get('confirmed'):
            learn((row['project'], row['line']), row['name'])
    # Resolve explicit line labels against the complete catalog, including manually
    # created projects. Never use the lone handwritten project as a global default.
    labelled = set()
    for key, row in rows.items():
        if key in owned or row.get('confirmed') or not row.get('topic'):
            continue
        topic = row['topic']
        scope = _mentions(_TAG.sub('', row['name']), projects)
        if len(scope) > 1:
            continue
        candidates = {p for p in trusted if p[1].casefold() == topic.casefold() and
                      (not scope or p[0] in scope)}
        owners = scope or projects or {Path(data['root']).name}
        if not candidates and len(owners) == 1:
            candidates.add((next(iter(owners)), topic))
        if len(candidates) == 1:
            project, title = candidates.pop()
            row.update(project=project, line=title)
            labelled.add((project, title))
    trusted.update(labelled)
    trusted.update(_history_targets(base, data, trusted).values())
    aliases = {}
    for pair in trusted:
        title = pair[1]
        names = [title, *re.findall(r'[（(]([A-Za-z0-9]{2,32})[）)]',title)]
        if title.casefold() in ('强化学习（rl）', '强化学习(rl)', '强化学习', 'rl'):
            names.extend(('强化学习', 'RL', 'GRPO'))
        for name in names:
            if len(name) >= 2:
                aliases.setdefault(name.casefold(), set()).add(pair)
    for key, row in rows.items():
        if key in owned or 'project' in row or row.get('ambiguous') or row.get('topic'):
            continue
        name = row['name'].casefold()
        if _negative(name):
            continue
        scope = _mentions(name, projects)
        if len(scope) > 1:
            continue
        hits = {t:aliases[t] for t in _mentions(name, aliases)}
        method = 'title'
        # A named project with exactly one curated destination is decisive, but
        # never override a competing line reference (e.g. PanoRoad3D vs BEV).
        if not hits and scope:
            project = next(iter(scope))
            local = {pair for pair in trusted if pair[0] == project}
            if len(local) == 1 and name.startswith(project.casefold()):
                hits[project] = local
        if not hits:
            method = 'similar'
            hits = {t:terms[t] for t in _signals(name) if t in terms}
        if scope:
            hits = {term:{pair for pair in dest if pair[0] in scope} for term,dest in hits.items()}
        hits = {term:dest for term,dest in hits.items() if dest and (method == 'title' or len(dest) == 1)}
        if method == 'similar' and len(hits) < 2 and all(t.isascii() for t in hits):
            continue
        targets = {pair for dest in hits.values() for pair in dest}
        if len(targets) == 1:
            project, title = targets.pop()
            row.update(project=project, line=title, method=method,
                       match=max(hits, key=lambda t:(len(t),t)))


def _refresh(base, root, tasks, old):
    owned = {r['id'] for p in base['projects'] for line in p['lines'] for r in line['runs']}
    # Known journal IDs are also valid anchors on a new host with an empty queue.
    known = {t['id'] for t in tasks}
    anchors = owned | {k for k, r in old.get('rows', {}).items() if r.get('confirmed')}
    evidence, cache, counts = _scan(root, tasks + [{'id': k} for k in sorted(anchors-known)], old.get('cache', {}))
    _check(isinstance(cache, dict) and isinstance(evidence, dict))
    _check(all(type(counts[k]) is int and counts[k] >= 0 for k in COUNT_KEYS))
    task_map = {t['id']: t for t in tasks if ID.fullmatch(t['id'])}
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
        if _TAG.match(task.get('name', '')):
            topics.update(tag[1].strip() for tag in _TAG.finditer(task['name'])
                          if tag[1].strip() and tag[1].isprintable())
        row = rows[key] = dict(name=_text(name[:600]), evidence=items, status=task.get('status',previous.get('status')))
        if key in owned:
            continue
        if key in old.get('planChoices', {}):
            row.update(**old['planChoices'][key], confirmed=True)
        elif len(topics) == 1:
            row['topic'] = next(iter(topics))
        elif topics:
            row['ambiguous'] = True
    _check(len(rows) <= MAX_PLANS, 'limit')
    history, history_cache, stats = _scan_history(root, old.get('historyCache', {}))
    data = dict(version=VERSION, root=str(root), rows=rows, at=int(time.time()), cache=cache,
                history=_history_groups(history), historyCache=history_cache, historyStats=stats,
                historyChoices=old.get('historyChoices', {}),
                planChoices=old.get('planChoices', {}),
                manualProjects=old.get('manualProjects', {}),
                **{k: counts[k] for k in COUNT_KEYS})
    data['classificationVersion'] = CLASSIFICATION_VERSION
    missing = _history_fingerprints(old.get('history', {})) - _history_fingerprints(data['history'])
    data['historyRemovedCount'] = sum(missing.values())
    _classify(base, data, owned)
    return data


def sync_research(base, root, state, tasks, request):
    """Scan on {}, reclassify a snapshot, or change one non-curated assignment."""
    try:
        _check(not base.get('error') and isinstance(request, dict))
        state, root = Path(state), Path(root).absolute()
        with _directory(state, True) as fd:
            old = _read(fd, state.name)
            if old:
                _check(old['root'] == str(root), 'conflict')
                view = _view(base, old)
                _remember_destinations(old)
                if request:
                    # Prune cancelled rows on manual edits too, without importing
                    # newly registered plans or rereading journals on a snapshot action.
                    for task in tasks:
                        row = old['rows'].get(task['id'])
                        if row and task.get('status') in ('cancelled', 'canceled'):
                            old['rows'].pop(task['id'])
                        elif row and 'status' in task:
                            row['status'] = task['status']
            if not request:
                data = _refresh(base, root, tasks, old or {})
            elif set(request) == {'auto','revision'} and request['auto'] is True:
                _check(old and request['revision'] == view['sync']['revision'], 'conflict')
                _check(not view['sync'].get('requiresScan'), 'conflict')
                data = old
                owned = {r['id'] for p in base['projects'] for line in p['lines'] for r in line['runs']}
                for key, row in data['rows'].items():
                    if key in data['planChoices'] and key not in owned:
                        row.update(**data['planChoices'][key], confirmed=True)
                    elif not row.get('confirmed'):
                        for field in ('method','project','line','match'):
                            row.pop(field, None)
                _classify(base, data, owned)
            else:
                field = 'historyKey' if 'historyKey' in request else 'id'
                _check(set(request) == {field, 'project', 'line', 'revision'})
                _check(old and request['revision'] == view['sync']['revision'], 'conflict')
                key = _name(request[field])
                assigned = next((r for r in view['assignments'] if r.get(field) == key), None)
                _check(assigned or any(r.get(field) == key for r in view['pending']))
                data = old
                choice = dict(project=_name(request['project']), line=_name(request['line']))
                _check(not assigned or assigned['method'] != 'manual' or
                       any(choice[k] != assigned[k] for k in choice))
                if field == 'historyKey':
                    data.setdefault('historyChoices', {})[key] = choice
                else:
                    _check(not any(t['id'] == key and t.get('status') in ('cancelled', 'canceled')
                                   for t in tasks), 'conflict')
                    data['rows'][key].update(**choice, confirmed=True)
            _remember_destinations(data)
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
