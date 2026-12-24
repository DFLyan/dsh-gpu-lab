"""Offline overlay tests; synthetic plans only."""
from copy import deepcopy
import fcntl
import json
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import Mock, patch


api = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'research_sync.py'))
sync = api['sync_research']
load = api['load_synced']
A, B, C = 'a12345678901', 'b12345678901', 'c12345678901'


def quote(text, topic='', kind='result', date='2026-03-06'):
    return dict(topic=topic, source='notes.md:5', text=text, kind=kind, date=date)


class Overlay(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / 'Study'
        self.path = Path(temp.name) / 'state.json'
        self.tasks = [dict(id=A, name='First', status='done'), dict(id=B, name='Second', status='queued')]
        self.base = dict(projects=[])
        self.scanner = Mock()
        self.history = []
        data = patch.dict(sync.__globals__, _scan=self.scanner, _scan_history=lambda *_:(self.history, {}, {}))
        data.start()
        self.addCleanup(data.stop)
        self.evidence = {}
        self.scanner.return_value = self.evidence, {'private': 'local'}, dict(scanned=2, reused=1, skipped=0)

    def run_sync(self, **request):
        return sync(self.base, self.root, self.path, self.tasks, request)

    def assign(self, view, key=A):
        return self.run_sync(id=key, project='Manual', line='Picked', revision=view['sync']['revision'])

    def test_history_only_no_plan_and_no_overwrite(self):
        self.tasks=[]
        entry=dict(topic='Vision', name='Pilot', date='2026-01-01', source='WORKLOG.md:12',
                   text='Test score', kind='result', strong=True)
        self.history.extend([entry,entry])
        first=self.run_sync()
        self.assertEqual(first['sync']['linked'],0)
        self.assertEqual(first['sync']['historyCount'],1)
        line=first['projects'][0]['lines'][0]
        self.assertEqual((line['status'],line['runs']),('historical',[]))
        self.assertEqual(load(self.base,self.path),first)
        self.assertEqual(first['projects'],self.run_sync()['projects'])
        self.base={'projects':[{'name':'Study','lines':[dict(name='Vision',status='paused',summary='Curated',runs=[])]}]}
        merged=self.run_sync()['projects'][0]['lines'][0]
        self.assertEqual((merged['status'],merged['summary']),('paused','Curated'))
        self.assertEqual(len(merged['history']),1)
        self.assertNotIn('history',self.base['projects'][0]['lines'][0])

    def test_history_review_and_identity(self):
        self.history.append(dict(topic='Vision', name='Observation', date='',source='reports/a.md:2',
                                 text='Observed',kind='progress',strong=False))
        view=self.run_sync()
        row=view['pending'][-1]
        self.assertNotIn('id',row)
        choice=dict(project='Lab',line='Perception',revision=view['sync']['revision'])
        with self.assertRaisesRegex(ValueError,'invalid'):
            self.run_sync(historyKey='f'*64,**choice)
        confirmed=self.run_sync(historyKey=row['historyKey'],**choice)
        self.assertEqual(confirmed['projects'][0]['lines'][0]['name'],'Perception')
        with self.assertRaisesRegex(ValueError,'conflict'):
            self.run_sync(historyKey=row['historyKey'],**choice)
        self.assertEqual(confirmed['projects'],self.run_sync()['projects'])
        self.assertEqual(len(confirmed['pending']),2)

    def test_first_install_and_incremental(self):
        self.assertEqual(load(self.base, self.path)['sync']['revision'], '')
        self.assertFalse(self.path.exists())
        self.evidence[A] = [quote('Value', 'Vision'), quote('Value', 'Vision'),
                            quote('Compare', 'Vision', 'next'), quote('50/300', 'Vision', 'progress')]
        self.evidence[C] = [quote('No topic')]
        first = self.run_sync()
        self.assertEqual([p['id'] for p in first['pending']], [B, C])
        self.assertEqual(first['sync']['linked'], 1)
        self.assertEqual(first['projects'][0]['name'], 'Study')
        line = first['projects'][0]['lines'][0]
        self.assertEqual(line['summary'], 'Value')
        self.assertIn('50/300', line['stage'])
        self.assertEqual(line['autoNext'], ['Compare'])
        self.assertEqual(len(line['runs'][0]['evidence']), 3)
        self.assertNotIn('private', json.dumps(first))
        self.assertEqual(load(self.base, self.path), first)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        second = self.run_sync()
        self.assertEqual(self.scanner.call_args.args[2], {'private': 'local'})
        self.assertEqual(first['projects'], second['projects'])
        self.assertNotEqual(first['sync']['revision'], second['sync']['revision'])

    def test_explicit_plan_tags_and_conflicts(self):
        self.tasks[0]['name'] = '【主线：分类】模型对照'
        self.tasks[1]['name'] = '[topic: Vision] compare'
        self.evidence[B] = [quote('Contradiction', 'Audio')]
        view = self.run_sync()
        self.assertEqual(view['projects'][0]['lines'][0]['name'], '分类')
        self.assertEqual([row['id'] for row in view['pending']], [B])

    def test_manual_precedence(self):
        self.evidence[A] = [quote('Other', 'Unexpected'), quote('Check', kind='next')]
        self.run_sync()
        self.base = dict(projects=[dict(name='Personal', lines=[dict(name='Line', summary='Original',
                         next=['Check'], runs=[dict(id=A, name='A', result='Original result')])])])
        copy = deepcopy(self.base)
        for view in (load(self.base, self.path), self.run_sync()):
            self.assertEqual(len(view['projects']), 1)
            line = view['projects'][0]['lines'][0]
            self.assertEqual(line['summary'], 'Original')
            self.assertEqual(line['autoNext'], [])
            self.assertEqual(line['runs'][0]['result'], 'Original result')
            self.assertEqual(line['runs'][0]['evidence'][0]['text'], 'Other')
        self.assertEqual(self.base, copy)

    def test_similar_shards_and_manual_override(self):
        self.base=dict(projects=[dict(name='Lab',lines=[dict(name='蒸馏方案',runs=[dict(id=C,name='动作专家蒸馏 · 基线')])])])
        for i,t in enumerate(self.tasks):
            t['name']=f'动作专家蒸馏 验收分片{i}'
        first=self.run_sync()
        self.assertEqual([(x['line'],x['method'],x['match']) for x in first['assignments']],
                         [('蒸馏方案','similar','动作专家蒸馏')]*2)
        with self.assertRaisesRegex(ValueError,'invalid'):
            self.assign(first,C)
        changed=self.assign(first,A)
        self.assertEqual(changed['assignments'][0]['method'],'manual')
        second=self.run_sync(auto=True,revision=changed['sync']['revision'])
        self.assertEqual(self.scanner.call_count,1)
        self.assertEqual(second['assignments'][0]['line'],'Picked')
        self.assertEqual([x['id'] for x in second['pending']],[B])  # now conflicting destinations
        with self.assertRaisesRegex(ValueError,'conflict'):
            self.run_sync(auto=True,revision=changed['sync']['revision'])
        self.assertEqual(self.run_sync()['assignments'][0]['line'],'Picked')

    def test_history_group_reclassification(self):
        self.tasks=[]
        self.history=[dict(topic='BEV',name='BEV report '+str(i),text='sample',source='reports/a.md:'+str(i),
                           date='',kind='progress',strong=i==2) for i in (1,2)]
        v=self.run_sync()
        self.assertEqual(v['pending'],[])
        self.assertEqual(v['sync']['historyCount'],2)
        h=v['assignments'][0]
        updated=self.run_sync(historyKey=h['historyKey'],project='Study',line='Other',revision=v['sync']['revision'])
        self.assertEqual([len(x['history']) for x in updated['projects'][0]['lines']],[1,1])
        self.assertEqual(self.run_sync()['assignments'][0]['method'],'manual')

    def test_moving_strong_batch_does_not_move_sibling(self):
        self.tasks=[]
        self.history=[dict(topic='BEV',name='BEV note '+str(i),text='sample',source='reports/a.md:'+str(i),
                           date='',kind='progress',strong=i==1) for i in (1,2)]
        v=self.run_sync()
        changed=self.run_sync(historyKey=v['assignments'][0]['historyKey'],project='Study',line='Other',revision=v['sync']['revision'])
        for view in (changed,self.run_sync()):
            self.assertEqual([r['line'] for r in view['assignments']],['Other','BEV'])
        v=self.run_sync()
        moved=self.run_sync(historyKey=v['assignments'][0]['historyKey'],project='Lab',line='BEV',revision=v['sync']['revision'])
        for view in (moved,self.run_sync()):
            self.assertEqual([r['project'] for r in view['assignments']],['Lab','Study'])

    def test_unique_title_no_generic_or_cross_project_guess(self):
        self.base=dict(projects=[dict(name='Lab',lines=[dict(name='强化学习（RL）',runs=[]),dict(name='BEV',runs=[])])])
        self.tasks[0]['name']='Policy RL 复核'
        self.tasks[1]['name']='BEV vs RL'
        v=self.run_sync()
        self.assertEqual([(a['method'],a['id']) for a in v['assignments']],[('title',A)])
        self.assertEqual([x['id'] for x in v['pending']],[B])
        self.base['projects'].append(dict(name='Lab2',lines=[dict(name='RL',runs=[])]))
        self.assertEqual(len(self.run_sync()['pending']),2)
        self.tasks[1]['name']='无关 BEV'
        self.assertEqual(len(self.run_sync()['pending']),2)

    def test_weak_terms_negations_and_multiple_projects(self):
        self.base=dict(projects=[dict(name='Lab',lines=[dict(name='强化学习（RL）',runs=[dict(id=C,name='Visual KD')])])])
        for name in ['非RL 测试','without RL','不含 RL 评测']:
            self.tasks[0]['name']=name
            self.tasks[1]['name']='Visual baseline'
            self.assertEqual(len(self.run_sync()['pending']),2)
        self.history=[dict(topic='Jev',name='Jev test',source='reports/a.md:1',date='',kind='progress',text='ok',strong=True)]
        v=self.run_sync()
        moved=self.assign(v,A)
        self.assertEqual(moved['sync']['historyCount'],1)
        self.assertEqual(moved['assignments'][-1]['project'],'Lab')

    def test_confirmation_is_explicit_and_sticky(self):
        first = self.run_sync()
        with self.assertRaisesRegex(ValueError, 'invalid'):
            self.assign(first, C)
        current = self.assign(first)
        self.assertEqual(self.scanner.call_count, 1)
        with self.assertRaisesRegex(ValueError, 'conflict'):
            self.assign(first, B)
        with self.assertRaisesRegex(ValueError, 'invalid'):
            self.assign(current, A)
        self.tasks.clear()
        self.assertEqual(self.run_sync()['projects'], current['projects'])
        self.evidence[A] = [quote('Changed', 'Contrary')]
        self.assertEqual(self.run_sync()['projects'][0]['lines'][0]['name'], 'Picked')
        self.tasks.append(dict(id=A, status='cancelled'))
        empty = self.run_sync()
        self.assertEqual(empty['pending'], [])
        self.assertEqual(empty['projects'][0]['name'],'Manual')
        self.assertEqual(empty['projects'][0]['lines'][0]['runs'],[])
        self.assertEqual(empty['sync']['linked'],0)

    def test_legacy_project_survives_cancellation_move_and_refresh(self):
        self.assign(self.run_sync())
        old=json.loads(self.path.read_text())
        old.pop('manualProjects')
        self.path.write_text(json.dumps(old))
        self.tasks[0]['status']='cancelled'
        v=self.run_sync(auto=True,revision=load(self.base,self.path)['sync']['revision'])
        self.assertNotIn(A,json.loads(self.path.read_text())['rows'])
        self.assertEqual(v['projects'][0]['lines'][0]['status'],'empty')
        self.tasks[1]['status']='done'
        v=self.assign(self.run_sync(),B)
        self.assertEqual(v['projects'][0]['lines'][0]['status'],'done')
        self.run_sync(id=B,project='Other',line='Second',revision=v['sync']['revision'])
        v=self.run_sync()
        self.assertEqual({p['name']:len(p['lines'][0]['runs']) for p in v['projects']},{'Manual':0,'Other':1})
        self.assertEqual(load(self.base,self.path),v)

    def test_missing_history_keeps_manual_project(self):
        self.history=[dict(topic='Study', name='Trial',date='',text='a',kind='plan',source='notes.md:1',strong=False)]
        v=self.run_sync()
        self.run_sync(historyKey=v['pending'][-1]['historyKey'],project='Lab',line='Manual',revision=v['sync']['revision'])
        self.history[0]['source']='notes.md:89'
        self.assertEqual(self.run_sync()['sync']['historyRemovedCount'],0)
        previous=self.history[:]
        self.history=[]
        v=self.run_sync()
        self.assertEqual(v['sync']['historyCount'],0)
        self.assertEqual(v['sync']['historyRemovedCount'],1)
        self.assertEqual(v['projects'][0]['lines'][0]['name'],'Manual')
        self.history=previous
        restored=self.run_sync()
        self.assertEqual(restored['sync']['historyRemovedCount'],0)
        self.assertEqual(restored['assignments'][0]['method'],'manual')

    def test_named_project_and_tags_survive_reclassify(self):
        self.base = dict(projects=[dict(name='Edge', lines=[dict(name='BEV',runs=[]),
                                      dict(name='强化学习（RL）',runs=[])])])
        self.tasks[0]['name'] = 'PanoRoad3D CARLA'
        self.tasks[1]['name'] = 'PanoRoad3D ERP 遮挡校准'
        v = self.run_sync()
        self.run_sync(id=A, project='PanoRoad3D', line='CARLA', revision=v['sync']['revision'])
        for title, expected in [('PanoRoad3D ERP 遮挡校准',('PanoRoad3D','CARLA')),
                                ('PanoRoad3D BEV',None), ('PanoRoad3D vs Edge',None),
                                ('Edge GRPO 对照',('Edge','强化学习（RL）')),
                                ('【主线：CARLA】继续',('PanoRoad3D','CARLA')),
                                ('【主线：新任务】继续',None), ('[topic: BEV][topic: CARLA]',None)]:
            with self.subTest(title=title):
                self.tasks[1]['name'] = title
                v = self.run_sync()
                row = next((r for r in v['assignments'] if r['id']==B), None)
                self.assertEqual((row['project'],row['line']) if row else None, expected)
                again = self.run_sync(auto=True,revision=v['sync']['revision'])
                self.assertEqual(again['assignments'],v['assignments'])
                self.assertEqual(again['pending'],v['pending'])

    def test_cancel_reactivate_and_temporary_curated_override(self):
        self.assign(self.run_sync())
        self.tasks[0]['status'] = 'cancelled'
        v = self.run_sync()
        self.assertNotIn(A,json.loads(self.path.read_text())['rows'])
        self.assertFalse(v['assignments'])
        self.tasks[0]['status'] = 'queued'
        self.tasks[0]['name'] = '[topic: Other] task'
        for test in (False,True):
            if test:
                self.base = dict(projects=[dict(name='Curated',lines=[dict(name='Other',runs=[dict(id=A)])])])
                self.assertFalse(self.run_sync()['assignments'])
                self.base = dict(projects=[])
            restored = self.run_sync()['assignments'][0]
            self.assertEqual((restored['project'],restored['line'],restored['method']),('Manual','Picked','manual'))

    def test_manual_edits_prune_cancelled_siblings(self):
        v = self.assign(self.run_sync())
        self.tasks[0]['status'] = 'canceled'
        v = self.assign(v,B)
        self.assertEqual([r['id'] for r in v['assignments']], [B])
        self.assertNotIn(A, json.loads(self.path.read_text())['rows'])

    def test_old_overlay_requires_explicit_refresh(self):
        self.assign(self.run_sync())
        old = json.loads(self.path.read_text())
        old.pop('planChoices')
        old['classificationVersion'] = 1
        self.path.write_text(json.dumps(old))
        view = load(self.base,self.path)
        self.assertTrue(view['sync']['requiresScan'])
        with self.assertRaisesRegex(ValueError,'conflict'):
            self.run_sync(auto=True,revision=view['sync']['revision'])
        self.assertEqual(self.scanner.call_count,1)
        self.assertEqual(json.loads(self.path.read_text()),old)
        current = self.run_sync()
        self.assertFalse(current['sync'].get('requiresScan'))
        self.assertEqual(current['assignments'][0]['method'],'manual')

    def test_history_honors_named_project_and_rejects_mixed_batch(self):
        self.base = dict(projects=[dict(name=p,lines=[dict(name='BEV',runs=[])]) for p in ['Edge','PanoRoad3D']])
        self.tasks = []
        self.history = [dict(topic='BEV',name='PanoRoad3D BEV 训练',text='check',kind='progress',
                             strong=True,date='',source='reports/a.md:1')]
        v = self.run_sync()
        self.assertEqual(v['assignments'][0]['project'],'PanoRoad3D')
        self.history.append(dict(self.history[0],name='Edge BEV 训练',source='reports/b.md:1'))
        mixed = self.run_sync()
        self.assertEqual(mixed['sync']['historyCount'],0)
        self.assertEqual(len(mixed['pending'][0]['evidence']),2)

    def test_ambiguity_and_changed_base(self):
        self.evidence[A] = [quote('a', 'X'), quote('b', 'Y')]
        self.assertEqual(len(self.run_sync()['pending']), 2)
        self.base = dict(projects=[dict(name='A', lines=[]), dict(name='B', lines=[])])
        self.evidence[A] = [quote('a', 'X')]
        first = self.run_sync()
        self.assertEqual(len(first['pending']), 2)
        self.base['projects'].pop()
        with self.assertRaisesRegex(ValueError, 'conflict'):
            self.assign(first)
        self.root = self.root.with_name('Other')
        with self.assertRaisesRegex(ValueError, 'conflict'):
            self.run_sync()

    def test_defensive_read_and_atomic_failure(self):
        first = self.run_sync()
        original = self.path.read_bytes()
        with patch.object(os, 'replace', side_effect=OSError()):
            with self.assertRaisesRegex(ValueError, 'unavailable'):
                self.assign(first)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        fd = os.open(self.path.parent, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            with self.assertRaisesRegex(ValueError, 'busy'):
                self.run_sync()
        finally:
            os.close(fd)
        self.path.write_text('{"version":999}')
        self.assertTrue(load(self.base, self.path)['sync']['error'])
        with self.assertRaisesRegex(ValueError, 'invalid'):
            self.run_sync()
        self.assertEqual(self.path.read_text(), '{"version":999}')

    def test_links_and_limits(self):
        original = self.path
        self.run_sync()
        data = original.read_bytes()
        link = original.with_name('redirect')
        link.symlink_to(original.parent, target_is_directory=True)
        hard = original.with_name('hard')
        os.link(original, hard)
        soft = original.with_name('soft')
        soft.symlink_to(original)
        for self.path in (link / 'state.json', soft, hard):
            with self.assertRaises(ValueError):
                self.run_sync()
            self.assertTrue(load(self.base, self.path)['sync']['error'])
        self.assertEqual(original.read_bytes(), data)
        self.path = original.with_name('bounded')
        with patch.dict(sync.__globals__, MAX_BYTES=32):
            with self.assertRaisesRegex(ValueError, 'limit'):
                self.run_sync()
        self.assertFalse(self.path.exists())


if __name__ == '__main__':
    unittest.main()
