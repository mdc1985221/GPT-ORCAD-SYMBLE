"""Compare a live local desktop, the Python reader, Rust and an independent SQLite rebuild."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import statistics
import subprocess
import sys
import time
from urllib.request import Request, urlopen

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from catalog_index import APP, Archive, Library, rebuild, native_ids


def desktop(port):
    base=f'http://127.0.0.1:{port}'
    with urlopen(base+'/',timeout=10) as response:
        token=re.search(r"const TOKEN='([^']+)'",response.read().decode()).group(1)
    request=Request(base+'/api/library',headers={'X-Workspace-Token':token})
    with urlopen(request,timeout=20) as response:
        return json.load(response)


def verify(ws,out,port):
    lib=Library(ws/'library',ws/'output')
    archive=Archive(ws/'datasheets')
    def previous():
        items=lib.list()
        for item in items:
            item['datasheets']=archive.list(lib.project(item['id']))
        return items
    def batch():
        return lib.catalogue(archive)
    timings={}
    rows=previous()
    for f in (previous,batch):
        samples=[]
        for _ in range(5):
            start=time.perf_counter()
            sample=f()
            samples.append((time.perf_counter()-start)*1000)
            if sample!=rows:
                raise ValueError('Different catalogue or workspace changed during verification')
        timings[f.__name__]=round(statistics.median(samples),2)
    if port:
        view=desktop(port)
        if Path(view['library_path']).resolve()!=lib.root or view['items']!=rows:
            raise ValueError('Different desktop catalogue')
    js="""const vm=require('node:vm'),fs=require('node:fs');
    const scope={window:{addEventListener(){}}}; vm.createContext(scope);
    vm.runInContext(fs.readFileSync('web/library.js','utf8'),scope);
    const items=JSON.parse(fs.readFileSync(0,'utf8'));
    console.log(JSON.stringify(scope.preferredLibraryItems(items).map(i=>i.id)));"""
    old=json.loads(subprocess.check_output(['node','-e',js],input=json.dumps(rows).encode(),cwd=APP))
    if old!=native_ids(rows):
        raise ValueError('Different preferred versions or order')
    missing=[]
    checked=set()
    issues=[]
    for row in rows:
        folder=lib._folder(row['id'])
        for asset in row['files']:
            file=(folder/asset['path']).resolve()
            if not file.is_relative_to(folder) or not file.is_file():
                issues.append((row['id'],asset['path'],'missing'))
                continue
            if file.stat().st_size!=asset['bytes'] or hashlib.sha256(file.read_bytes()).hexdigest()!=asset['sha256']:
                issues.append((row['id'],asset['path'],'mismatch'))
        if not row['datasheets']:
            missing.append(row['device'])
        for pdf in row['datasheets']:
            key=pdf['sha256']
            if key not in checked:
                archive.pdf(key)
                checked.add(key)
    if rows!=batch():
        raise ValueError('Source changed')
    if issues:
        raise ValueError(issues)
    result=rebuild(ws,out)
    return dict(**result,desktop=port,median_ms=timings,unique_pdf_verified=len(checked),
                no_pdf=missing,asset_errors=issues,preferred_order_matches=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--workspace',type=Path,default=APP/'workspace')
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--port',type=int)
    args=parser.parse_args()
    result=verify(args.workspace,args.out,args.port)
    print(json.dumps(result,ensure_ascii=False,indent=2))
