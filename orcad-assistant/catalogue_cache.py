"""Disposable per-workspace metadata cache. Source files are always authoritative."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import uuid


class Cache:
    def __init__(self, db, refresh):
        self.db = db
        # Only this derived table is ours. Repair it inside the scan transaction
        # so a failed source read cannot commit an empty or partial replacement.
        columns = [(row[1], row[2].upper(), row[5])
                   for row in db.execute('PRAGMA table_info(metadata)')]
        expected = [('path', 'TEXT', 1), ('stamp', 'TEXT', 0),
                    ('payload', 'TEXT', 0), ('digest', 'TEXT', 0)]
        if columns and columns != expected:
            db.execute('DROP TABLE metadata')
        db.execute("CREATE TABLE IF NOT EXISTS metadata(path TEXT PRIMARY KEY, stamp TEXT, payload TEXT, digest TEXT)")
        self.rows = {row[0]:row[1:] for row in db.execute(
            "SELECT path,stamp,payload,digest FROM metadata")}
        self.refresh = refresh

    @staticmethod
    def unpack(old, stamp, folder):
        if not old or old[0] != stamp:
            return None
        payload, digest = old[1:]
        if not isinstance(payload, str) or hashlib.sha256(payload.encode()).hexdigest() != digest:
            return None
        try:
            decoded = json.loads(payload)
        except (ValueError, RecursionError):
            return None
        if not isinstance(decoded, list) or len(decoded) != 2:
            return None
        item, pdf_key = decoded
        if (not isinstance(item, dict) or not isinstance(pdf_key, str)
                or item.get('id') != folder.name or item.get('category') != folder.parent.name
                or not isinstance(item.get('created'), str) or not isinstance(item.get('files'), list)
                or not all(isinstance(f, dict) and isinstance(f.get('path'), str) for f in item['files'])):
            return None
        return item, pdf_key

    def lookup(self, key, meta, project, read):
        # Hash the small JSON inputs so replacements preserving timestamps are detected.
        stamp = hashlib.sha256(meta.read_bytes()).hexdigest()+hashlib.sha256(project.read_bytes()).hexdigest()
        folder = Path(key)
        stamp += ''.join(str(int((folder/p).is_dir())) for p in ('symbol','pcb/psm','pcb/pad','3d'))
        old = self.rows.pop(key,None)
        if not self.refresh:
            cached = self.unpack(old, stamp, folder)
            if cached is not None:
                return cached
        item, pdf_key = read()
        payload = json.dumps([item,pdf_key],ensure_ascii=False)
        self.db.execute("INSERT OR REPLACE INTO metadata VALUES (?,?,?,?)",
                        (key,stamp,payload,hashlib.sha256(payload.encode()).hexdigest()))
        return item,pdf_key

    def prune(self):
        self.db.executemany("DELETE FROM metadata WHERE path IS ?",[(k,) for k in self.rows])


def current_items(library,archive,refresh=False):
    path = library.root.parent/'cache'/'library-list-v1.sqlite3'
    def scan():
        path.parent.mkdir(exist_ok=True)
        with closing(sqlite3.connect(path,timeout=.15)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            cache=Cache(db,refresh)
            items=library.catalogue(archive,cache)
            cache.prune()
            return items
    try:
        items=scan()
    except (sqlite3.Error,OSError) as exc:
        items=library.catalogue(archive)
        # The low byte is the primary result code, including for extended
        # SQLITE_CORRUPT_INDEX. Never replace a busy, locked or read-only DB.
        code = getattr(exc,'sqlite_errorcode',0) & 0xff
        if code in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
            try:
                path.rename(path.with_suffix('.damaged-'+uuid.uuid4().hex))
                items=scan()
            except (sqlite3.Error,OSError):
                pass
    for item in items:
        root=library.root/item['category']/item['id']
        missing=[f['path'] for f in item['files'] if not (root/f['path']).is_file()]
        if missing:
            item['missing_files']=missing
    return items
