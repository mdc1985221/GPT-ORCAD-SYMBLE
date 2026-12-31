"""Rebuildable migration snapshot. Existing library files remain authoritative."""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
from contextlib import closing

from datasheet_archive import Archive
from library_manager import Library

APP = Path(__file__).resolve().parent
BINARY = APP / 'native/catalog/target/release' / ('catalog-preferred.exe' if os.name=='nt' else 'catalog-preferred')
FIELDS = ('manufacturer','device','footprint','pins','parts')


def identity(item):
    return json.dumps([str(item.get(k) if item.get(k) is not None else '').strip().upper()
                       for k in FIELDS], ensure_ascii=True, separators=(',',':'))


def native_ids(items, binary=BINARY, timeout=20):
    rows = ['catalog-v1']
    for item in items:
        ext = {f['path'].split('.')[-1].lower() for f in item['files']}
        assets = ','.join(sorted(ext & {'olb','psm','pad','step'}))
        fields = (item['id'], identity(item), item['created'],
                  str(int(item['status']=='PASS' or item.get('build_passed') is True)), assets)
        if any(set(s) & set('\t\r\n') for s in fields):
            raise ValueError('Invalid TSV field')
        rows.append('\t'.join(fields))
    result = subprocess.run([str(binary)],input=('\n'.join(rows)+'\n').encode(),
                            capture_output=True,check=True,timeout=timeout,
                            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    ids = result.stdout.decode('ascii').splitlines()
    keys = {i['id']:identity(i) for i in items}
    if len(keys)!=len(items) or [keys.get(n) for n in ids]!=list(dict.fromkeys(keys.values())):
        raise ValueError('Rust result does not cover the catalogue in group order')
    return ids


def rebuild(workspace, directory, binary=BINARY):
    workspace, directory = Path(workspace).resolve(), Path(directory).resolve()
    if directory.is_relative_to(workspace):
        raise ValueError('Keep the migration snapshot outside the workspace')
    if not (workspace/'library').is_dir() or not (workspace/'datasheets/index.json').is_file():
        raise ValueError('Missing source workspace')
    library = Library(workspace/'library', workspace/'output')
    items = library.catalogue(Archive(workspace/'datasheets'))
    if not items:
        raise ValueError('Empty source library, keeping previous index')
    ids = native_ids(items,binary)
    positions = {n:i for i,n in enumerate(ids)}
    directory.mkdir(parents=True,exist_ok=True)
    target = directory/'catalog-v1.sqlite3'
    with tempfile.TemporaryDirectory(dir=directory) as stage:
        path = Path(stage)/'catalog.sqlite3'
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript("""
                PRAGMA user_version=1;
                PRAGMA foreign_keys=ON;
                CREATE TABLE versions(id TEXT PRIMARY KEY, seq INTEGER UNIQUE, preferred_order INTEGER UNIQUE,
                    manufacturer TEXT, device TEXT, footprint TEXT, category TEXT, pins INTEGER, parts INTEGER,
                    created TEXT, status TEXT);
                CREATE INDEX by_device ON versions(device COLLATE NOCASE);
                CREATE INDEX by_footprint ON versions(footprint COLLATE NOCASE);
                CREATE TABLE assets(id TEXT REFERENCES versions, path TEXT, sha256 TEXT, size INTEGER,
                    PRIMARY KEY(id,path));
                CREATE TABLE pdfs(id TEXT REFERENCES versions, sha256 TEXT, available INTEGER, role TEXT,
                    PRIMARY KEY(id,sha256));
            """)
            for seq,item in enumerate(items):
                ident = item['id']
                db.execute('INSERT INTO versions VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                    (ident,seq,positions.get(ident),item['manufacturer'],item['device'],item['footprint'],
                     item['category'],item['pins'],item['parts'],item['created'],item['status']))
                db.executemany('INSERT INTO assets VALUES(?,?,?,?)',
                    [(ident,f['path'],f['sha256'],f['bytes']) for f in item['files']])
                db.executemany('INSERT INTO pdfs VALUES(?,?,?,?)',
                    [(ident,d['sha256'],d['available'],d.get('role')) for d in item['datasheets']])
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
            if (db.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]
                    or db.execute('PRAGMA foreign_key_check').fetchall()
                    or [r[0] for r in db.execute('SELECT id FROM versions ORDER BY seq')]!=[i['id'] for i in items]
                    or [r[0] for r in db.execute('SELECT id FROM versions WHERE preferred_order IS NOT NULL ORDER BY preferred_order')]!=ids):
                raise ValueError('Snapshot verification failed')
            counts = {t:db.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in ('versions','assets','pdfs')}
        os.replace(path,target)
    return dict(**counts,preferred=len(ids),index=str(target))


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--workspace',type=Path,default=APP/'workspace')
    cli.add_argument('--out',type=Path,required=True)
    args=cli.parse_args()
    print(json.dumps(rebuild(args.workspace,args.out),ensure_ascii=False))
