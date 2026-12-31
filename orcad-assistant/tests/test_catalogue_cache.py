import hashlib
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import assistant_core as core
import catalogue_cache as cache
from datasheet_archive import Archive
from library_manager import Library


class CacheRecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.lib = Library(self.root/'library', self.root/'output')
        self.archive = Archive(self.root/'datasheets')
        for seq in ('1','2'):
            ident = seq * 24
            folder = self.lib.root/'other'/ident/'_internal'
            project = core.new_project()
            project.update(device='part'+seq, manufacturer='demo')
            core.atomic_json(folder/'project.json', project)
            core.atomic_json(folder/'item.json', dict(
                id=ident, device='part'+seq, category='other', files=[], created=seq,
                pins=2, parts=1, status='PASS', footprint='R'))
        self.db = self.root/'cache'/'library-list-v1.sqlite3'
        self.expected = self.lib.catalogue(self.archive)
        self.assertEqual(self.read(), self.expected)

    def read(self):
        return cache.current_items(self.lib, self.archive)

    def assert_rebuilt(self, count):
        with patch.object(self.lib, '_read', wraps=self.lib._read) as load:
            self.assertEqual(self.read(), self.expected)
            self.assertEqual(load.call_count, count)
            self.assertEqual(self.read(), self.expected)
            self.assertEqual(load.call_count, count, 'second scan should hit the rebuilt cache')
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchall(), [('ok',)])
            self.assertEqual(db.execute('SELECT COUNT(*) FROM metadata').fetchone(), (2,))

    def test_bad_cache_row_is_a_local_miss(self):
        for payload in [None, b'bad', '{', '[]', '[{}, "x"]', '[1,2]', 'false']:
            with self.subTest(payload=payload):
                digest = hashlib.sha256(payload.encode()).hexdigest() if isinstance(payload,str) else ''
                with closing(sqlite3.connect(self.db)) as db, db:
                    db.execute('UPDATE metadata SET payload=?,digest=? WHERE rowid=(SELECT min(rowid) FROM metadata)',
                               (payload,digest))
                self.assert_rebuilt(1)

    def test_incompatible_schema_rebuilt_in_transaction(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.executescript('DROP TABLE metadata; CREATE TABLE metadata(path TEXT);'
                             'INSERT INTO metadata VALUES ("old"); CREATE TABLE unrelated(x);')
        with patch.object(self.lib, '_read', side_effect=ValueError('invalid source')):
            with self.assertRaisesRegex(ValueError, 'invalid source'):
                self.read()
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute('SELECT path FROM metadata').fetchall(), [('old',)])
        self.assert_rebuilt(2)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute('SELECT * FROM unrelated').fetchall(), [])

    def test_busy_database_falls_back_without_replacing_file(self):
        original = self.db.read_bytes()
        with closing(sqlite3.connect(self.db)) as db:
            db.execute('BEGIN EXCLUSIVE')
            self.assertEqual(self.read(), self.expected)
            db.rollback()
        self.assertEqual(self.db.read_bytes(), original)
        self.assertFalse(list(self.db.parent.glob('*.damaged-*')))
        self.assert_rebuilt(0)

    def test_broken_header_then_missing_cache(self):
        self.db.write_bytes(b'damaged header' * 80)
        self.assertEqual(self.read(), self.expected)
        self.assert_rebuilt(0)
        self.db.unlink()
        self.assert_rebuilt(2)

    def test_source_error_does_not_commit_partial_refresh(self):
        original = self.db.read_bytes()
        real_read = self.lib._read
        calls = []
        def fail_second(*args, **kwargs):
            calls.append(args[0])
            if len(calls) == 2:
                raise ValueError('broken')
            return real_read(*args, **kwargs)
        with patch.object(self.lib, '_read', side_effect=fail_second):
            with self.assertRaisesRegex(ValueError, 'broken'):
                cache.current_items(self.lib, self.archive, refresh=True)
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.db.read_bytes(), original)
        self.assert_rebuilt(0)
