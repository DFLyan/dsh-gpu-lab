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
        self.assertEqual((empty['pending'], empty['projects']), ([], []))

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
