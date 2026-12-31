import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import catalog_index as ci
import assistant_core as core


class CatalogTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ws = self.root/'workspace'
        self.lib = ci.Library(self.ws/'library', self.ws/'output')
        self.archive = ci.Archive(self.ws/'datasheets')
        for n, maker in enumerate(['A','B','A'],1):
            ident = str(n)*24
            folder = self.lib.root/'other'/ident/'_internal'
            p = core.new_project()
            p.update(device='test',manufacturer=maker)
            core.atomic_json(folder/'project.json',p)
            core.atomic_json(folder/'item.json',dict(id=ident,device='test',category='other',
                footprint='SOP',pins=8,parts=1,created=str(n),files=[],status='PASS'))
        core.atomic_json(self.archive.root/'index.json',{'devices':{'A::TEST':[{'sha256':'b'*64}]}})

    def test_matches_legacy_and_reads_archive_once(self):
        old = self.lib.list()
        for item in old:
            item['datasheets']=self.archive.list(self.lib.project(item['id']))
        with patch.object(self.archive,'_load',wraps=self.archive._load) as load:
            rows=self.lib.catalogue(self.archive)
            self.assertEqual(load.call_count,1)
        self.assertEqual(old,rows)
        self.assertEqual(rows[1]['datasheets'],[])
        self.assertFalse(rows[0]['datasheets'][0]['available'])

    def test_rejects_wrong_folder(self):
        folder=self.lib.root/'other'/('1'*24)
        folder.rename(folder.with_name('f'*24))
        with self.assertRaises(ValueError):
            self.lib.catalogue(self.archive)

    def test_snapshot_and_failure_preserve_previous(self):
        out=self.root/'out'
        with patch.object(ci,'native_ids',return_value=['3'*24,'2'*24]):
            result=ci.rebuild(self.ws,out)
            self.assertEqual((result['versions'],result['preferred'],result['pdfs']),(3,2,2))
            db=Path(result['index'])
            before=db.read_bytes()
            with closing(sqlite3.connect(db)) as con:
                self.assertEqual(con.execute('SELECT COUNT(*) FROM versions').fetchone(),(3,))
            with patch.object(ci.os,'replace',side_effect=PermissionError):
                with self.assertRaises(PermissionError):
                    ci.rebuild(self.ws,out)
            self.assertEqual(before,db.read_bytes())
            with self.assertRaises(ValueError):
                ci.rebuild(self.ws,self.ws/'test')

    def test_malformed_result_fails(self):
        with patch.object(ci.subprocess,'run') as run:
            run.return_value.stdout=b'unknown\n'
            with self.assertRaises(ValueError):
                ci.native_ids(self.lib.catalogue(self.archive))
