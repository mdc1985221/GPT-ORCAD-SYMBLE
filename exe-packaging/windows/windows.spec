from pathlib import Path

build_dir = Path(SPECPATH)
root = build_dir.parents[1]
app = root / 'orcad-assistant'
icon = root/'exe-packaging/current-source/symble-foot-print-auto-logo.ico'
datas = [
    (str(app / 'web'), 'app/web'),
    (str(app / 'examples'), 'app/examples'),
    *[(str(p), str(p.parent.relative_to(app))) for p in (app/'templates').rglob('*')
      if p.is_file() and p.suffix.lower() in ('.json', '.py', '.dra', '.brd')],
    (str(root / 'LICENSE'), '.'),
]
# Independent CadQuery interpreter runs these as regular Python modules.
for name in ('ocr_windows.ps1', 'model3d_worker.py', 'model3d_details.py',
             'polygon_model3d.py', 'polygon_smd.py', 'standard_smd.py',
             'connector_model3d.py'):
    datas.append((str(app / name), '.'))

analysis = Analysis(
    [str(build_dir / 'launcher.py')], pathex=[str(app)], datas=datas,
    hiddenimports=['81d243bd2c585b0f4821__mypyc', 'pymupdf', 'connector_model3d',
                   'catalogue_cache', 'catalog_index', 'reviewed_lga', 'sc465sl', 'design_brief'],
    excludes=['torch', 'pandas', 'scipy', 'matplotlib', 'tensorflow', 'IPython', 'pytest', 'customtkinter'],
)
if icon.is_file():
    analysis.datas += [('desktop.ico', str(icon), 'DATA')]
pyz = PYZ(analysis.pure)
exe = EXE(pyz, analysis.scripts, [], exclude_binaries=True, name='symble-foot-print-auto',
          console=False, upx=False, icon=str(icon) if icon.is_file() else None)
coll = COLLECT(exe, analysis.binaries, analysis.datas, strip=False, upx=False, name='symble-foot-print-auto')
