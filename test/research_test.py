"""Offline tests: only fabricated research catalogs and temporary files."""
import json
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
MODULE = runpy.run_path(str(ROOT / 'research.py'))
read_research = MODULE['read_research']
INVALID = {'projects': [], 'error': True}


def project(name='Test', **fields):
    return {'name': name, 'lines': [dict({'name': 'Line', 'status': 'active'}, **fields)]}


class ResearchTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.file = self.root / 'research.json'

    def load(self, projects):
        self.file.write_text(json.dumps({'projects': projects}), encoding='utf-8')
        return read_research(str(self.file))

    def test_example_and_defaults(self):
        example = ROOT / 'research.example.json'
        data = read_research(example)
        self.assertEqual(data, json.loads(example.read_text(encoding='utf-8')))
        self.assertEqual(len(data['projects']), 2)
        self.assertEqual(read_research(self.file), {'projects': []})
        self.assertEqual(self.load([]), {'projects': []})
        for state in ['active', 'paused', 'done', 'planned']:
            result = self.load([project(status=state, runs=[{'id': '012345abcdef'}])])
            row = result['projects'][0]['lines'][0]
            self.assertEqual(row['next'], [])
            self.assertEqual(row['status'], state)
            self.assertEqual(row['runs'], [dict(id='012345abcdef', name='', date='', source='', result='')])

    def test_source_is_text_and_unknown_fields_are_removed(self):
        target = self.root / 'not-a-catalog'
        target.write_text('PRIVATE', encoding='utf-8')
        row = project(source=str(target), hidden='PRIVATE', runs=[dict(id='1234567890ab', source=str(target))])
        with patch('os.open', wraps=os.open) as opened:
            result = self.load([row])
            self.assertNotIn(target.name, str(opened.call_args_list))
        self.assertEqual(result['projects'][0]['lines'][0]['source'], str(target))
        self.assertNotIn('PRIVATE', json.dumps(result))

    def test_bad_ids_and_duplicate_associations(self):
        for key in ('A' * 12, '0' * 11, 'a' * 13, 'g' * 12, 'a' * 12 + '\n', 1234, None, []):
            self.assertEqual(self.load([project(runs=[{'id': key}])]), INVALID)
        run = {'id': '0123456789ab'}
        self.assertEqual(self.load([project('A', runs=[run]), project('B', runs=[run])]), INVALID)
        self.assertEqual(self.load([project(runs=[run, run])]), INVALID)

    def test_text_and_collection_limits(self):
        run = dict(id='abcdef000001', source='文' * 240, result='文' * 600)
        valid = project(summary='文' * 600, next=['文' * 600] * 32, source='文' * 240, runs=[run])
        self.assertNotIn('error', self.load([valid]))
        for fields in [dict(status='unknown'), dict(next=[False]), dict(next=[''] * 33),
                       dict(next=['x' * 601]), dict(source=' ' * 241), dict(summary='文' * 601),
                       dict(runs=[dict(run, source='x' * 241)]), dict(runs=[dict(run, result='a' * 601)]),
                       dict(runs='not an array'), dict(stage=123), dict(summary='\ud800')]:
            self.assertEqual(self.load([project(**fields)]), INVALID)
        self.assertEqual(self.load([project()] * 33), INVALID)
        many = project()
        many['lines'] *= 64
        self.assertEqual(self.load([many] * 5), INVALID)
        self.assertEqual(self.load([project(runs=[dict(id=f'{i:012x}') for i in range(2049)])]), INVALID)

    def test_invalid_document(self):
        for raw in [b'', b'\xff', b'{', b'null', b'[]', b'{}', b'{"projects":null}',
                    b'{"projects":[],"projects":[]}', b'{"projects":[null]}', b'{"projects":[{}]}',
                    b'{"projects":[],"x":NaN}', b'[' * 2000 + b']' * 2000,
                    b'{"projects":[]}' + b' ' * MODULE['MAX_BYTES']]:
            self.file.write_bytes(raw)
            self.assertEqual(read_research(self.file), INVALID)

    def test_non_regular_files_and_symlinks(self):
        self.assertEqual(read_research(self.root), INVALID)
        target = self.root / 'target'
        target.write_text('{"projects":[]}', encoding='utf-8')
        self.file.symlink_to(target)
        self.assertEqual(read_research(self.file), INVALID)
        broken = self.root / 'broken'
        broken.symlink_to('missing')
        self.assertEqual(read_research(broken), INVALID)
        link = self.root / 'dirlink'
        link.symlink_to(self.root, target_is_directory=True)
        self.assertEqual(read_research(link / 'target'), INVALID)
        fifo = self.root / 'fifo'
        os.mkfifo(fifo)
        self.assertEqual(read_research(fifo), INVALID)


if __name__ == '__main__':
    unittest.main()
