"""Offline fixtures for historical discovery without GPU plan IDs."""
import json
from pathlib import Path
import runpy
import tempfile
import unittest

scan = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'history_scan.py'))['scan_history']


class History(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def file(self, name, text):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text, encoding='utf-8')
        return path

    def test_history_without_plan_ids(self):
        self.file('benchmark_results_log.md', '''## 2025-01-01 · token RL 实验
- ADE 2.3 → 2.4 m，尚不足以证明收益。
## 2025-01-02 · GRPO 更正
撤回早期结论。
## 2025-01-03 · Flow-GRPO 训练结果
已核验 25 个片段。
## 与 RL 无关的实验
不能添加
## 计划 abcdef123456 RL 训练结果
不能添加
''')
        rows, _, _ = scan(self.root, {})
        self.assertEqual([r['kind'] for r in rows], ['result','correction','result'])
        self.assertEqual(rows[-1]['source'], 'benchmark_results_log.md:1')
        self.assertIn('2.4 m', rows[-1]['text'])
        self.assertTrue(all(r['strong'] and r['topic']=='强化学习（RL）' for r in rows))

    def test_sources_and_tags(self):
        self.file('rl/a.md','# 强化学习实验\n阶段一')
        self.file('bev/a.md','# BEV 验收\n结果：精度 93%')
        self.file('jev/a.md','# Jev 研究计划\n正在准备')
        self.file('handoffs/HANDOFF_jev_h2.md','# Jev 方案交接')
        self.file('handoffs/HANDOFF_unknown.md','# RL 不应出现实验')
        self.file('reports/a.md','## 研究主线：语言建模\n阶段尚未完成')
        self.file('plans/20250512_check.md','# RL 对照计划')
        rows, _, stats = scan(self.root, {})
        self.assertEqual(stats['scanned'], 6)
        self.assertEqual({r['topic'] for r in rows}, {'语言建模','BEV','Jev','强化学习（RL）'})
        self.assertEqual(rows[0]['date'], '2025-05-12')
        self.assertTrue(all(r['strong'] for r in rows))

    def test_safety(self):
        path = self.file('session.md','# RL 训练\nPRIVATE')
        self.file('rl/auth.md','# RL 训练\nPRIVATE')
        self.file('rl/a.md','```\n# GRPO 训练\nPRIVATE\n```\n# RL 训练\napi_key: PRIVATE\ntoken = PRIVATE\nhttps://private.example/test\n')
        self.file('rl/b.json','# RL 实验\nPRIVATE')
        (self.root/'rl/link.md').symlink_to(path)
        rows, cache, _ = scan(self.root, {})
        self.assertEqual(len(rows),1)
        self.assertNotIn('private',json.dumps(cache).lower())
        self.assertEqual(scan(self.root/'absent',{}),([],{},dict(scanned=0,reused=0,skipped=0)))

    def test_numbered_sections_are_not_history(self):
        self.file('WORKLOG.md', '''## BEV 训练
计划 123456abcdef 结果：通过
## RL 复核
第一行
第二行
第三行
记录计划 123456abcdef 训练完毕
## 非RL 训练
## Jev 验收
- 2025-02-03 计划 123456abcdef 结果：通过
## BEV 核验实验
留存无编号记录
''')
        rows, cache, _ = scan(self.root,{})
        self.assertEqual([r['name'] for r in rows],['BEV 核验实验'])
        self.assertEqual(scan(self.root,cache)[0],rows)

    def test_source_duplicates_but_distinct_dates(self):
        self.file('reports/20260101_a.md','# BEV 训练\n精度验证')
        self.file('plans/20260101_a.md','# BEV 训练\n精度验证')
        self.file('reports/20260102_a.md','# BEV 训练\n精度验证')
        self.file('reports/undated.md','# BEV 训练\n精度验证')
        rows,_,_ = scan(self.root,{})
        self.assertEqual([x['date'] for x in rows],['2026-01-02','2026-01-01'])

    def test_section_label_is_not_a_second_study(self):
        self.file('reports/test.md','## BEV 实验\n主线：BEV\n结果：验证通过\n## RL 复核\n主线：RL\n计划 123456abcdef 结果：通过')
        rows,_,_ = scan(self.root,{})
        self.assertEqual([x['source'] for x in rows],['reports/test.md:1'])
        self.assertEqual(rows[0]['kind'],'result')

    def test_incremental_and_limits(self):
        path = self.file('WORKLOG.md','\n'.join(f'## RL 实验 {i}' for i in range(120)))
        self.file('plans/b.md','# BEV 实验')
        rows, cache, stats = scan(self.root,{})
        self.assertEqual(len(rows),101)
        self.assertEqual(stats['scanned'],2)
        again, cache, stats = scan(self.root,json.loads(json.dumps(cache)))
        self.assertEqual(again,rows)
        self.assertEqual(stats,dict(scanned=0,reused=2,skipped=0))
        path.write_text('## 研究主线：视觉\n新证据',encoding='utf-8')
        rows, cache, stats = scan(self.root,cache)
        self.assertEqual(stats,dict(scanned=1,reused=1,skipped=0))
        self.assertEqual(len(rows),2)
        path.unlink()
        self.assertEqual(len(scan(self.root,cache)[0]),1)


if __name__ == '__main__':
    unittest.main()
