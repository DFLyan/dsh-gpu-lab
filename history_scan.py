"""Historical, unnumbered research excerpts. This index never creates GPU plans."""
from collections import defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import runpy


# Private loader namespace: extending this directory allowlist must not affect plan scans.
_reader = runpy.run_path(str(Path(__file__).with_name('research_scan.py')))
_reader['_DIRS'].update(('rl', 'bev', 'jev', 'handoffs'))
_handoff = re.compile(r'^handoffs/handoff_(?:rl|bev|jev)(?:_[a-zA-Z0-9_-]+)?\.md$', re.I)
_topics = {
    '强化学习（RL）': re.compile(r'强化学习|(?<![a-z0-9])(?:rl|grpo|flow[-_ ]?grpo)(?![a-z0-9])', re.I),
    'BEV': re.compile(r'(?<![a-z0-9])bev(?:depth|former)?(?![a-z0-9])', re.I),
    'Jev': re.compile(r'(?<![a-z0-9])jev(?![a-z0-9])', re.I),
}
_study = re.compile(r'实验|诊断|训练|评测|复核|对照|分析|验收|结果|归因|审计|回查|蒸馏|方案|奖励|'
                    r'验证|配对|复现|短训|端点|基线|消融|计划|路线|实测|探针|冒烟|复盘|'
                    r'\b(?:experiment|results?|evaluation|training|pilot|checkpoint|ablation|baseline)\b', re.I)
_correction = re.compile(r'撤回|更正|纠正|作废|推翻|勘误|\b(?:withdrawn|retracted|erratum|correction)\b', re.I)
_negative = re.compile(r'不涉及|不动|无关|未开展|暂停其他|非本|另一个项目|仅可选|jev\s*式|do not touch|unrelated|'
                       r'(?:非|不含|不做|不用|不使用|不是|排除|\b(?:no|not|without|exclude)\b)\s*(?:强化学习|rl|bev|jev|grpo)', re.I)
_label = re.compile(r'^(?:[\d\s.、:：·()年月日+/-]+)?(?:科研主线|研究主线|研究方向|主线|topic|research line)\s*[:：=]', re.I)
_token_rl = re.compile(r'(?<![\w-])token(?= +RL\b)', re.I)
_heading = re.compile(r'^(#{1,6})\s+(.+)')
_number = re.compile(r'(?<!\d)(20\d\d)[-_]?(\d\d)[-_]?(\d\d)(?!\d)')
_code = re.compile(r'^(?:\$ |python[\d.]* |bash |sh |systemd-run |CUDA_VISIBLE_DEVICES|nohup |git |[>]|```|~~~)', re.I)


def _date(text):
    match = _number.search(text)
    if match:
        try:
            return date(*map(int, match.groups())).isoformat()
        except ValueError:
            pass
    return ''


def _clean(line):
    # Preserve the specific method name “token RL”, not token assignments or auth headers.
    if _code.match(line.lstrip('- *')) or _reader['_ID'].search(line):
        return ''
    line = _token_rl.sub('⟨unit⟩', line)
    return _reader['_clean'](line).replace('⟨unit⟩', 'token')


def _record(title, body, source, n, day, is_heading):
    if not title or _negative.search(title) or (not is_heading and not _label.match(title)):
        return None
    explicit = _reader['_TOPIC'].search(title) if _label.match(title) else None
    label = _reader['_TOPIC_END'].split(explicit[1], 1)[0].strip(' #:-·') if explicit else ''
    names = [name for name, pattern in _topics.items() if pattern.search(label or title)]
    if len(names) > 1:
        return None
    topic = (names[0] if names else label)
    if not topic:
        return None
    text = ' '.join(body)[:500] or title[:500]
    correction = _correction.search(title) or _correction.search(text)
    study = _study.search(title)
    if not (label or study or correction or (is_heading and _study.search(text))):
        return None
    if correction:
        kind = 'correction'
    elif source.startswith('plans/') or re.search(r'计划|方案|路线图|\bplan\b', title, re.I):
        kind = 'plan'
    elif body and (source == 'benchmark_results_log.md' or _reader['_RESULT'].search(text)) and not _reader['_PENDING'].search(text):
        kind = 'result'
    else:
        kind = 'progress'
    strong = bool(label or (is_heading and (study or correction or title in names)))
    return dict(topic=topic, name=title[:155], date=day, source=f'{source}:{n}',
                text=text, kind=kind, strong=strong)


def _sections(data, source):
    heading, fence, body, dates = None, '', [], {}
    for n, raw in enumerate(data.splitlines(), 1):
        raw = raw.strip()
        if raw.startswith(('```', '~~~')):
            if not fence or raw.startswith(fence):
                fence = '' if fence else raw[:3]
            continue
        if fence or not raw or len(raw) > 4096:
            continue
        match = _heading.match(raw)
        if match:
            if heading:
                yield _record(heading[0], body, source, heading[1], heading[2], True)
            depth = len(match[1])
            dates = {d: value for d, value in dates.items() if d < depth}
            name = _clean(match[2])
            day = _date(name) or dates.get(max(dates, default=0), '') or _date(source)
            dates[depth] = day
            heading, body = (name, n, day), []
            continue
        # A plan-bearing section is evidence for a numbered plan, not an extra
        # historical experiment. Check even after the three-line excerpt is full.
        separate = raw.startswith(('- ', '* ')) and (_date(raw[:25]) or _label.match(raw[2:]))
        if _reader['_ID'].search(raw) and (not separate or not body):
            heading, body = None, []
            continue
        if heading and not body and _label.match(raw.lstrip('- *')):
            # A section header followed by a topic label is a single study. Do
            # not emit the label before checking its body for an explicit plan.
            line = _clean(raw)
            label = _record(line, [], source, n, heading[2], False)
            if label:
                parent = _record(heading[0], [line], source, heading[1], heading[2], True)
                if parent and parent['topic'] == label['topic']:
                    body.append(line)
                else:
                    heading = (line, n, heading[2])
                continue
        # In chronological ledgers dated bullets may be independent entries, not heading text.
        if separate and heading:
            yield _record(heading[0], body, source, heading[1], heading[2], True)
            heading, body = None, []
        if separate or _label.match(raw):
            line = _clean(raw)
            yield _record(line, [], source, n, _date(line) or _date(source), False)
        elif heading and len(body) < 3:
            line = _clean(raw)
            if line and not re.fullmatch(r'[-| :]+', line):
                body.append(line)
    if heading:
        yield _record(heading[0], body, source, heading[1], heading[2], True)


def _limit(rows):
    groups = defaultdict(list)
    seen = set()
    # A combined, dated report and its undated component often contain the
    # very same section. Prefer its dated source, retaining distinct dated runs.
    ranked = sorted(rows, key=lambda x: (x['strong'], x['kind']=='correction',
                    x['source'].startswith('benchmark_results_log.md:'), x['date']), reverse=True)
    def identity(row):
        return row['topic'], row['name'].casefold(), row['text']
    dated = {identity(row) for row in ranked if row['date']}
    for row in ranked:
        item = identity(row)
        if not row['date'] and item in dated:
            continue
        group = groups[row['topic']]
        key = (item, row['date'])
        if key not in seen and len(group) < 100:
            group.append(row)
            seen.add(key)
        if len(seen) == 200:
            break
    return sorted((row for group in groups.values() for row in group), key=lambda x:x['date'], reverse=True)


def scan_history(root: Path, cache: dict):
    """Return bounded excerpts, a JSON cache and independent file counters."""
    root = Path(root)
    signature = hashlib.sha256(('history-2:' + str(root.absolute())).encode()).hexdigest()
    old = cache.get('files', {}) if isinstance(cache, dict) and cache.get('signature') == signature else {}
    stats = dict(scanned=0, reused=0, skipped=0)
    files, rows = {}, []
    budget, remaining, capacity = [_reader['_MAX_ENTRIES']], _reader['_MAX_BYTES'], 2 << 20
    try:
        with _reader['_directory'](root) as fd:
            for index, (parent, name, source, info) in enumerate(_reader['_entries'](fd, budget, stats, '.md')):
                if index >= _reader['_MAX_FILES']:
                    stats['skipped'] += 1
                    break
                if source.startswith('handoffs/') and not _handoff.fullmatch(source):
                    continue
                if info.st_size > min(4 << 20, remaining):
                    stats['skipped'] += 1
                    continue
                remaining -= info.st_size
                stamp = _reader['_stamp'](info)
                record = old.get(source)
                if isinstance(record, dict) and record.get('stamp') == stamp:
                    stats['reused'] += 1
                else:
                    try:
                        data = _reader['_read'](parent, name, stamp)
                    except (OSError, ValueError):
                        stats['skipped'] += 1
                        continue
                    results = _limit(r for r in _sections(data, source) if r)
                    record = dict(stamp=stamp, rows=results)
                    stats['scanned'] += 1
                size = len(json.dumps({source:record}, ensure_ascii=False).encode())
                if size <= capacity:
                    files[source] = record
                    capacity -= size
                rows.extend(record['rows'])
                if len(rows) > 1000:
                    rows = _limit(rows)
    except FileNotFoundError:
        return [], {}, stats
    return _limit(rows), dict(signature=signature, files=files), stats
