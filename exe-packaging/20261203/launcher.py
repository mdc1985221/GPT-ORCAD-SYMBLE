"""Windows launcher for the bundled Web application."""
import argparse
import ctypes
import json
import os
from pathlib import Path
import sys
import threading
import traceback
import webbrowser
from urllib.request import urlopen

PRODUCT='symble-foot print-auto'
VERSION='2026.12.03'
PORT=8768
ROOT=Path(sys.executable).parent if getattr(sys,'frozen',False) else Path(__file__).parent
RES=Path(getattr(sys,'_MEIPASS',ROOT))
config_file=ROOT/'runtime-config.json'
CONFIG=json.loads(config_file.read_text(encoding='utf-8-sig')) if config_file.is_file() else {}
STATE=(ROOT/CONFIG.get('workspace','workspace')).resolve()
STATE.mkdir(parents=True,exist_ok=True)
sys.stdout=(STATE/'launcher.log').open('a',encoding='utf8',buffering=1)
sys.stderr=sys.stdout
os.environ.setdefault('PYTHONIOENCODING','utf-8')
sys.path.insert(0,str(RES/'app'))
import web_app
import assistant_core as core
web_app.BASE=RES/'app'
web_app.STATE=STATE
import model3d_pipeline
# Keep the sizeable CAD engine separate, so the current-machine EXE does not
# duplicate its 1.1 GB environment. The Web application itself is frozen.
def model_runtime():
    choices=[ROOT/'model3d-runtime/Scripts/python.exe']
    if 'model3d_python' in CONFIG:
        choices.append(ROOT/CONFIG['model3d_python'])
    for candidate in choices:
        if candidate.is_file():return str(candidate)
    raise ValueError('未找到 3D 引擎，请在 runtime-config.json 设置 model3d_python；符号与 PCB 功能不受影响')
model3d_pipeline.runtime=model_runtime
# Recover only this EXE's project; never open or migrate the development session.
original_init=web_app.Workspace.__init__
def initialize(self):
    original_init(self)
    if (STATE/'last-session.json').is_file():
        try:self.project=core.load_project(STATE/'last-session.json')
        except Exception:traceback.print_exc()
web_app.Workspace.__init__=initialize
# Include source/previous EXE records in read-only history discovery.
_original_initialize=web_app.Workspace.__init__
def initialize_with_history(self):
    _original_initialize(self)
    import history_catalog
    roots=[('当前 EXE',STATE/'output'),('源码工作区',ROOT.parents[1]/'orcad-assistant/workspace/output'),('历史验证样例',ROOT.parents[1]/'review')]
    roots += [('旧 EXE · '+p.name,p/'workspace/output') for p in ROOT.parent.iterdir() if p.is_dir() and p!=ROOT]
    self.history_catalog=history_catalog.HistoryCatalog(roots)
web_app.Workspace.__init__=initialize_with_history


def main():
    # Frozen Python adds its DLL folder to child-process lookup. Cadence and
    # the independent CAD Python must load their own DLLs instead.
    ctypes.windll.kernel32.SetDllDirectoryW(None)
    parser=argparse.ArgumentParser();parser.add_argument('--no-browser',action='store_true');parser.add_argument('--port',type=int,default=PORT)
    args=parser.parse_args();url=f'http://127.0.0.1:{args.port}/'
    # A named mutex prevents multiple copies of the EXE from launching servers.
    mutex=ctypes.windll.kernel32.CreateMutexW(None,False,'Local\\GPT_ORCAD_SYMBLE_20261126_EXE')
    if ctypes.windll.kernel32.GetLastError()==183:
        if not args.no_browser:webbrowser.open(url)
        return
    import tkinter as tk
    from tkinter import messagebox,ttk
    root=tk.Tk();root.title(PRODUCT+' · '+VERSION);root.geometry('460x250');root.resizable(False,False)
    root.configure(bg='#f4f6fb')
    label=tk.Label(root,text=PRODUCT,font=('Microsoft YaHei UI',18,'bold'),bg='#f4f6fb',fg='#26334d');label.pack(pady=(22,8))
    status=tk.StringVar(value='正在启动本地界面…')
    tk.Label(root,textvariable=status,font=('Microsoft YaHei UI',10),bg='#f4f6fb',fg='#53627c').pack()
    tk.Label(root,text='本地验证版 · 原理符号 + PCB + 3D + 器件库\n退出此程序将停止 EXE 的本地服务。',font=('Microsoft YaHei UI',9),bg='#f4f6fb',fg='#7b879c').pack(pady=12)
    buttons=ttk.Frame(root);buttons.pack(pady=6)
    open_button=ttk.Button(buttons,text='打开工具界面',command=lambda:webbrowser.open(url),state='disabled');open_button.pack(side='left',padx=5)
    ttk.Button(buttons,text='打开数据目录',command=lambda:os.startfile(STATE)).pack(side='left',padx=5)
    def close():
        if messagebox.askyesno('退出','确定退出并停止本地服务？正在生成时请先等待任务完成。',parent=root):root.destroy()
    ttk.Button(buttons,text='退出程序',command=close).pack(side='left',padx=5);root.protocol('WM_DELETE_WINDOW',close)
    errors=[]
    def serve():
        try:
            # Refuse to attach to another application occupying this port.
            import socket
            with socket.socket() as probe:
                if probe.connect_ex(('127.0.0.1',args.port))==0:raise RuntimeError(f'端口 {args.port} 已被占用，请关闭冲突程序后重试')
            web_app.serve(args.port,False)
        except Exception as exc:errors.append(str(exc));traceback.print_exc()
    threading.Thread(target=serve,daemon=True).start()
    def ready(attempt=0):
        if errors:status.set('启动失败');messagebox.showerror('启动失败',errors[0],parent=root);return
        try:
            with urlopen(url+'health',timeout=.4) as response:health=json.load(response)
            if health.get('application')!='symbol-studio':raise RuntimeError('服务标识错误')
        except Exception:
            if attempt<80:root.after(250,lambda:ready(attempt+1));return
            status.set('启动超时，请查看 workspace/launcher.log');return
        status.set('本地服务已启动 · '+url);open_button.configure(state='normal')
        if not args.no_browser:webbrowser.open(url)
    root.after(250,ready);root.mainloop()
    ctypes.windll.kernel32.CloseHandle(mutex)

if __name__=='__main__':
    try:main()
    except Exception:
        traceback.print_exc()
        ctypes.windll.user32.MessageBoxW(None,'启动失败，请查看工作区 launcher.log',PRODUCT,16)
