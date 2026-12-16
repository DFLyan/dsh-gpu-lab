"""Owner-requested SSH alias import and GPU checks. No background discovery."""
import concurrent.futures
import fnmatch
import ipaddress
import json
import os
from pathlib import Path
import re
import selectors
import shlex
import signal
import stat
import subprocess
import sys
import time
from collections import Counter


ALIAS = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}')
MAX_FILE = 256 * 1024
MAX_OUTPUT = 16384
TIMEOUT = 8
SSH_OPTIONS = (
    'BatchMode=yes', 'NumberOfPasswordPrompts=0', 'PasswordAuthentication=no',
    'KbdInteractiveAuthentication=no', 'StrictHostKeyChecking=yes',
    'UpdateHostKeys=no', 'CheckHostIP=no', 'ConnectTimeout=5', 'ConnectionAttempts=1',
    'ClearAllForwardings=yes', 'ForwardAgent=no', 'ForwardX11=no', 'Tunnel=no',
    'PermitLocalCommand=no', 'ControlPath=none', 'ControlMaster=no', 'ControlPersist=no',
    'RequestTTY=no', 'EscapeChar=none', 'LogLevel=ERROR',
)
REMOTE_CHECK = 'hostname && nvidia-smi --query-gpu=name --format=csv,noheader,nounits'


class Rejected(Exception):
    """Only constant error codes cross the worker boundary."""


def is_alias(value):
    if not isinstance(value, str) or not ALIAS.fullmatch(value):
        return False
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return True
    return False


def read_aliases(home):
    """Read explicit Host tokens, never resolve SSH settings or evaluate Match."""
    root = home / '.ssh'
    aliases, seen = {}, set()
    remaining, scans, visits = 1024 * 1024, 8192, 2048
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW

    def parse(fd, depth):
        nonlocal remaining
        info = os.fstat(fd)
        ident = (info.st_dev, info.st_ino)
        if not stat.S_ISREG(info.st_mode) or ident in seen:
            return
        if depth > 8 or len(seen) >= 128 or info.st_size > min(MAX_FILE, remaining):
            raise Rejected('config_limit')
        seen.add(ident)
        with os.fdopen(fd, 'rb', closefd=False) as stream:
            data = stream.read(min(MAX_FILE, remaining) + 1)
        if len(data) > min(MAX_FILE, remaining):
            raise Rejected('config_limit')
        remaining -= len(data)
        for raw in data.split(b'\n'):
            if len(raw) > 8192:
                raise Rejected('config_limit')
            try:
                line = raw.decode('utf-8').strip()
                match = re.match(r'^(host|include)(?:\s*=\s*|\s+)(.+)$', line, re.I)
                if not match or '\x00' in line:
                    continue
                tokens = shlex.split(match[2], comments=True)
            except ValueError:
                continue
            for token in tokens:
                if match[1].lower() == 'host':
                    if is_alias(token):
                        aliases.setdefault(token.lower(), token)
                        if len(aliases) > 1024:
                            raise Rejected('config_limit')
                else:
                    path = Path(token)
                    if token.startswith('~/'):
                        path = home / token[2:]
                    elif token.startswith('~'):
                        continue
                    if path.is_absolute():
                        try:
                            path = path.relative_to(root)
                        except ValueError:
                            continue
                    if path.parts and len(path.parts) <= 12 and '..' not in path.parts:
                        walk(root_fd, path.parts, depth + 1)

    def walk(directory, parts, depth):
        # Expand each segment under an already opened directory. Never let a
        # wildcard or symlink redirect the next lookup outside ~/.ssh.
        nonlocal scans, visits
        segment = parts[0]
        names = [segment]
        if any(c in segment for c in '*?['):
            names = []
            with os.scandir(directory) as entries:
                for entry in entries:
                    scans -= 1
                    if scans < 0:
                        raise Rejected('config_limit')
                    if entry.name.startswith('.') and not segment.startswith('.'):
                        continue
                    if fnmatch.fnmatchcase(entry.name, segment):
                        names.append(entry.name)
            names.sort()
        for name in names:
            visits -= 1
            if visits < 0:
                raise Rejected('config_limit')
            flags = directory_flags if len(parts) > 1 else os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            try:
                fd = os.open(name, flags, dir_fd=directory)
            except FileNotFoundError:
                continue
            except OSError:
                if not depth:
                    raise Rejected('config_unavailable') from None
                continue
            try:
                if len(parts) > 1:
                    walk(fd, parts[1:], depth)
                else:
                    parse(fd, depth)
            finally:
                os.close(fd)

    try:
        root_fd = os.open(root, directory_flags)
    except FileNotFoundError:
        return []
    except OSError:
        raise Rejected('config_unavailable') from None
    try:
        walk(root_fd, ('config',), 0)
    except OSError:
        raise Rejected('config_unavailable') from None
    finally:
        os.close(root_fd)
    return list(aliases.values())


def capture(args):
    deadline = time.monotonic() + TIMEOUT
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, start_new_session=True) as child:
        try:
            data = bytearray()
            with selectors.DefaultSelector() as selector:
                selector.register(child.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not selector.select(remaining):
                        raise Rejected('timeout')
                    chunk = os.read(child.stdout.fileno(), 4096)
                    if not chunk:
                        break
                    if len(data) + len(chunk) > MAX_OUTPUT:
                        raise Rejected('invalid_response')
                    data.extend(chunk)
            return child.wait(timeout=max(0, deadline - time.monotonic())), bytes(data)
        except subprocess.TimeoutExpired:
            raise Rejected('timeout') from None
        finally:
            if child.returncode is None:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass


def check(alias):
    result = dict(alias=alias, ok=False, host='', gpus=[], error='')
    try:
        args = ['ssh', '-nT', *('-o' + opt for opt in SSH_OPTIONS), '--', alias, REMOTE_CHECK]
        rc, data = capture(args)
        if rc:
            raise Rejected('ssh_failed' if rc == 255 else 'gpu_unavailable')
        lines = data.decode('ascii').splitlines()
        if not lines or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,252}', lines[0]):
            raise Rejected('invalid_response')
        if len(lines) == 1 or any(name.strip().lower().startswith('no devices were found') for name in lines[1:]):
            raise Rejected('no_gpu')
        if len(lines) > 257 or any(not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 ._+()/\-]{0,127}', name)
                                   for name in lines[1:]):
            raise Rejected('invalid_response')
        models = Counter(lines[1:])
        result.update(ok=True, host=lines[0], gpus=[dict(name=k, count=v) for k, v in models.items()])
    except Rejected as exc:
        result['error'] = str(exc)
    except UnicodeError:
        result['error'] = 'invalid_response'
    except OSError:
        result['error'] = 'ssh_unavailable'
    return result


def run(request, home):
    if request == {'action': 'aliases'}:
        return {'aliases': read_aliases(home)}
    if not isinstance(request, dict) or request.get('action') != 'test' or set(request) != {'action', 'aliases'}:
        raise Rejected('invalid_request')
    names = request['aliases']
    if not isinstance(names, list) or not 1 <= len(names) <= 8 or not all(map(is_alias, names)) or len(set(names)) != len(names):
        raise Rejected('invalid_aliases')
    if not set(names).issubset(read_aliases(home)):
        raise Rejected('alias_not_found')
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        return {'results': list(pool.map(check, names))}


if __name__ == '__main__':
    try:
        raw = sys.stdin.buffer.read(8193)
        if len(raw) > 8192:
            raise Rejected('invalid_request')
        response = run(json.loads(raw), Path.home())
    except Rejected as exc:
        response = {'error': str(exc)}
    except (ValueError, RecursionError):
        response = {'error': 'invalid_request'}
    except Exception:
        response = {'error': 'internal_error'}
    print(json.dumps(response))
