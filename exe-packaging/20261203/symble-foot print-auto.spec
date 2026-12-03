from pathlib import Path

build_dir = Path(SPECPATH)
root = build_dir.parents[1]
app = root / 'orcad-assistant'
tk_runtime = root / 'EXE/CadenceAssistant-20261126/_internal'
product = 'symble-foot print-auto'
datas = [
    (str(app / 'web'), 'app/web'),
    (str(app / 'examples'), 'app/examples'),
    (str(app / 'templates'), 'templates'),
    (str(app / 'templates'), 'app/templates'),
    (str(root / 'LICENSE'), '.'),
]
for resource in ('_tk_data', '_tcl_data'):
    if (tk_runtime / resource).is_dir():
        datas.append((str(tk_runtime / resource), resource))
for worker_file in ('ocr_windows.ps1', 'model3d_worker.py', 'standard_smd.py',
                    'model3d_details.py', 'polygon_model3d.py', 'polygon_smd.py'):
    datas.append((str(app / worker_file), '.'))

analysis = Analysis(
    [str(build_dir / 'launcher.py')], pathex=[str(app)], datas=datas,
    hiddenimports=['81d243bd2c585b0f4821__mypyc', 'pymupdf', 'connector_model3d'],
    excludes=['torch', 'pandas', 'scipy', 'matplotlib', 'tensorflow', 'IPython', 'pytest', 'customtkinter'],
)
pyz = PYZ(analysis.pure)
exe = EXE(pyz, analysis.scripts, [], exclude_binaries=True, name=product, console=False, upx=False)
coll = COLLECT(exe, analysis.binaries, analysis.datas, strip=False, upx=False, name=product+'-20261203')
