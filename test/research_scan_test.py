"""Offline scanner checks, with no model, SSH or project data access."""
import json
import os
from pathlib import Path
import runpy
import tempfile
import unittest

scan = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'research_scan.py'))['scan']
A, B, C = '010203040506', 'a1b2c3d4e5f6', 'bbbbbbbbaaaa'


class ScanTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / 'records'
        self.reports = self.root / 'reports'
        self.reports.mkdir(parents=True)
        self.log = self.root / 'WORKLOG.md'
        self.tasks = [{'id': A}]

    def test_incremental(self):
        self.log.write_text(f'## 2026-10-01 主线：Pilot\n- {A} 评测结果：0.71 m\n')
        history = self.reports / 'result.md'
        history.write_text(f'2026-10-02 plan_id={B} next: retest on holdout\n')
        data, cache, stats = scan(self.root, self.tasks, {})
        self.assertEqual(stats, dict(scanned=2, reused=0, skipped=0))
        self.assertEqual(data[A], [dict(source='WORKLOG.md:2', text=A+' 评测结果：0.71 m',
                                       kind='result', date='2026-10-01', topic='Pilot')])
        self.assertEqual(data[B][0]['kind'], 'next')
        same, cache, stats = scan(self.root, self.tasks, json.loads(json.dumps(cache)))
        self.assertEqual(same, data)
        self.assertEqual(stats, dict(scanned=0, reused=2, skipped=0))
        self.log.write_text(f'{A} 结果：尚未评测\n')
        data, cache, stats = scan(self.root, self.tasks, cache)
        self.assertEqual(stats, dict(scanned=1, reused=1, skipped=0))
        self.assertEqual(data[A][0]['kind'], 'progress')
        history.unlink()
        self.assertEqual(set(scan(self.root, self.tasks, cache)[0]), {A})

    def test_avoid_cross_assignment_and_hashes(self):
        self.log.write_text(f'# RUNS\n- {A} 与 {B} 结果：混合\n- hash {C}\n- sha256 {A}1234\n'
                            f'- 计划 `{B}` 预计结果：90%\n- ```\n')
        data, _, _ = scan(self.root, self.tasks, {})
        self.assertEqual(set(data), {B})
        self.assertEqual(data[B][0]['kind'], 'progress')

    def test_secrets_and_scope(self):
        bad = f'{A} secret=FORBIDDEN\n{A} API_KEY: FORBIDDEN\n```\n{A} FORBIDDEN\n```\n'
        self.log.write_text(bad + f'{A} 12/200 [plot](https://FORBIDDEN) path=/home/FORBIDDEN\n')
        for path in [self.reports/'gpu_lab_research.json', self.reports/'research.json',
                     self.reports/'creDentials.md', self.reports/'chat.md', self.root/'misc.md']:
            path.write_text(json.dumps({'plan_id': B, 'result': 'FORBIDDEN'}))
        outside = self.root.parent / 'outside.md'
        outside.write_text(f'plan {C} result: FORBIDDEN')
        (self.reports/'link.md').symlink_to(outside)
        (self.reports/'linkdir').symlink_to(self.root.parent)
        os.mkfifo(self.reports/'pipe.md')
        data, cache, _ = scan(self.root, self.tasks, {})
        self.assertNotIn('FORBIDDEN', str((data, cache)))
        self.assertEqual(set(data), {A})
        self.assertIn('12/200', data[A][0]['text'])
        with self.assertRaises(OSError):
            scan(self.reports/'linkdir', [], {})

    def test_research_overview_and_topic_boundaries(self):
        (self.reports/'research_overview.md').write_text(
            f'主线：视觉 计划 {B} 进度 150/1000\n'
            f'主线：多视图 2026-12-01 {A} 12/60\n'
            f'Topic: Stereo Vision plan_id={C} Result: realistic example\n')
        data, _, _ = scan(self.root, self.tasks, {})
        self.assertEqual([data[k][0]['topic'] for k in (A, B, C)], ['多视图', '视觉', 'Stereo Vision'])

    def test_next_steps_are_explicit(self):
        self.log.write_text(f'{A} 用户继续下一步，\n{A} 空余四卡下一步。\n{A} 下一步：核验配置\n')
        data, _, _ = scan(self.root, self.tasks, {})
        self.assertEqual([x['text'] for x in data[A] if x['kind']=='next'], [f'{A} 下一步：核验配置'])

    def test_conflicting_labels_survive_excerpt_truncation(self):
        self.log.write_text(f'{A} 主线：视觉；主线：诊断\n' + ''.join(f'{A} 记录 {i}\n' for i in range(8)))
        evidence,cache,_ = scan(self.root,self.tasks,{})
        self.assertEqual(len(evidence[A]),3)
        self.assertEqual(set(evidence[A][-1]['topicHints']),{'视觉','诊断'})
        self.assertEqual(scan(self.root,self.tasks,cache)[0],evidence)

    def test_json(self):
        rows = [{'plan_id': B, 'topic': 'Research', 'date': '2025-11-12', 'result': 'improved 2%',
                 'secret': 'FORBIDDEN', 'next': ['rerun'], 'progress': f'compare {A}'},
                {'plan_id': C, 'conclusion': 'pending'}]
        (self.reports/'summary.json').write_text(json.dumps(rows, indent=2))
        (self.reports/'bad.json').write_text('{')
        (self.reports/'large.json').write_bytes(b' ' * (256*1024+1))
        data, cache, stats = scan(self.root, self.tasks, {})
        self.assertEqual(stats, dict(scanned=1, reused=0, skipped=2))
        self.assertEqual([e['kind'] for e in data[B]], ['result','next'])
        self.assertEqual(data[B][0]['source'], 'reports/summary.json:3')
        self.assertEqual(data[C][0]['kind'], 'progress')
        self.assertNotIn('FORBIDDEN', str((data, cache)))

    def test_budget_priority(self):
        self.log.write_text(f'{A} 20/200')
        (self.reports/'trial_2023-01-01.md').write_text(f'plan {B} historical')
        (self.reports/'trial_20240901.md').write_text(f'plan {C} recent')
        (self.reports/'20250101.json').write_text('{}')
        limit = scan.__globals__['_MAX_FILES']
        try:
            scan.__globals__['_MAX_FILES'] = 2
            data, _, _ = scan(self.root, self.tasks, {})
            self.assertEqual(set(data), {A, C})
        finally:
            scan.__globals__['_MAX_FILES'] = limit

    def test_bounds_and_empty(self):
        self.assertEqual(scan(self.root/'missing', [], {}), ({}, {}, dict(scanned=0, reused=0, skipped=0)))
        (self.root/'plans').mkdir()
        (self.root/'plans'/'trial.md').write_text(''.join(f'计划号：{B} run {i}\n' for i in range(20)))
        data, _, _ = scan(self.root, [], {})
        self.assertEqual(len(data[B]), 3)
        self.assertEqual(data[B][-1]['kind'], 'plan')
        self.assertTrue(data[B][-1]['text'].endswith('19'))


if __name__ == '__main__':
    unittest.main()
