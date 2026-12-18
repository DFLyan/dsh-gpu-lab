"""Read one bounded, owner-maintained research catalog. Sources are labels, not paths."""
import json
import os
from pathlib import Path
import re
import stat


MAX_BYTES = 1024 * 1024
MAX_PROJECTS = 32
MAX_LINES = 256
MAX_RUNS = 2048
STATUSES = ('active', 'paused', 'done', 'planned')


def _read_file(path):
    # Walk from an anchored descriptor so a symlink swap cannot redirect a read.
    path = Path(path)
    dirs = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(path.anchor or '.', dirs)
    try:
        for part in path.parent.parts[bool(path.anchor):]:
            child = os.open(part, dirs, dir_fd=fd)
            os.close(fd)
            fd = child
        if not path.name:
            raise ValueError
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY
        if not stat.S_ISREG(os.stat(path.name, dir_fd=fd, follow_symlinks=False).st_mode):
            raise ValueError
        with os.fdopen(os.open(path.name, flags, dir_fd=fd), 'rb') as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
                raise ValueError
            data = stream.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise ValueError
            return data.decode('utf-8')
    finally:
        os.close(fd)


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _reject_constant(_):
    raise ValueError


def _text(value, limit=600, required=False):
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise ValueError
    # json.loads accepts lone escaped surrogates. Reject them before transport.
    value.encode('utf-8')
    return value


def _items(value, limit, kind=dict):
    if not isinstance(value, list) or len(value) > limit or not all(isinstance(x, kind) for x in value):
        raise ValueError
    return value


def _catalog(document):
    if not isinstance(document, dict):
        raise ValueError
    projects, seen, names = [], set(), set()
    remaining = MAX_LINES
    for project in _items(document.get('projects'), MAX_PROJECTS):
        name = _text(project.get('name'), required=True).strip()
        if name in names:
            raise ValueError
        names.add(name)
        lines = []
        for line in _items(project.get('lines'), min(64, remaining)):
            remaining -= 1
            if line.get('status') not in STATUSES:
                raise ValueError
            runs = []
            for run in _items(line.get('runs', []), MAX_RUNS - len(seen)):
                key = _text(run.get('id'), 12)
                if not re.fullmatch('[0-9a-f]{12}', key) or key in seen:
                    raise ValueError
                seen.add(key)
                runs.append(dict(id=key, name=_text(run.get('name', '')),
                                 result=_text(run.get('result', '')),
                                 source=_text(run.get('source', ''), 240),
                                 date=_text(run.get('date', ''))))
            lines.append(dict(name=_text(line.get('name'), required=True),
                              question=_text(line.get('question', '')),
                              stage=_text(line.get('stage', '')), status=line['status'],
                              summary=_text(line.get('summary', '')),
                              next=[_text(x) for x in _items(line.get('next', []), 32, str)],
                              source=_text(line.get('source', ''), 240), runs=runs))
        projects.append(dict(name=name,
                             updated=_text(project.get('updated', '')), lines=lines))
    return {'projects': projects}


def read_research(path):
    """Return a sanitized catalog; never return partial projects, paths or exceptions."""
    try:
        data = _read_file(path)
        return _catalog(json.loads(data, object_pairs_hook=_object, parse_constant=_reject_constant))
    except FileNotFoundError:
        return {'projects': []}
    except (OSError, ValueError, TypeError, RecursionError, OverflowError):
        return {'projects': [], 'error': True}
