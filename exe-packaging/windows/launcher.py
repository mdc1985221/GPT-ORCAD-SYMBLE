"""Run the packaged local application with a Windows control window."""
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

import model3d_pipeline
import web_app

ROOT = Path(sys.executable).resolve().parent
RESOURCES = Path(sys._MEIPASS)
PRODUCT = 'symble-foot print-auto'


def model_runtime():
    runtime = web_app.STATE / 'model3d-runtime/Scripts/python.exe'
    if not runtime.is_file():
        runtime = ROOT / 'model3d-runtime/Scripts/python.exe'
    if not runtime.is_file():
        raise ValueError('需要 STEP 时，请按 README_CN.md 安装 CadQuery 运行环境。')
    return str(runtime)


def main():
    import tkinter as tk
    from tkinter import messagebox, ttk

    # Child Cadence and CadQuery processes must load their own DLLs.
    ctypes.windll.kernel32.SetDllDirectoryW(None)
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8768)
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--workspace', type=Path, help='Existing workspace to reuse on upgrade')
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('Invalid TCP port')
    if args.workspace and not args.workspace.is_dir():
        raise ValueError('指定的工作区不存在，请检查快捷方式路径。')
    url = f'http://127.0.0.1:{args.port}/'

    web_app.BASE = RESOURCES / 'app'
    web_app.STATE = (args.workspace or ROOT / 'workspace').resolve()
    if args.workspace and web_app.STATE.parent.name == 'orcad-assistant':
        web_app.HISTORY_BASE = web_app.STATE.parent.parent
    web_app.STATE.mkdir(exist_ok=True)
    sys.stdout = (web_app.STATE / 'launcher.log').open('a', encoding='utf8', buffering=1)
    sys.stderr = sys.stdout
    model3d_pipeline.runtime = model_runtime
    # Do not silently reuse a different workspace or start a second control window.
    from urllib.error import URLError
    try:
        with urlopen(url + 'health', timeout=1) as response:
            running = json.load(response)
    except URLError:
        running = None
    if running is not None:
        if (running.get('application') != 'symbol-studio'
                or running.get('workspace_id') != web_app.workspace_id()):
            raise ValueError('此端口正在使用。请先退出旧实例，或选择其他端口。')
        if not args.no_browser:
            webbrowser.open(url)
        return
    if args.no_browser:
        web_app.serve(args.port, False)
        return

    window = tk.Tk()
    window.title(PRODUCT)
    if (RESOURCES/'desktop.ico').is_file():
        window.iconbitmap(default=str(RESOURCES/'desktop.ico'))
    window.geometry('460x180')
    window.resizable(False, False)
    ttk.Label(window, text=PRODUCT, font=('Microsoft YaHei UI', 18, 'bold')).pack(pady=(18, 8))
    status = tk.StringVar(value='正在启动本地工具…')
    ttk.Label(window, textvariable=status).pack(pady=(0, 12))
    buttons = ttk.Frame(window)
    buttons.pack()
    browser = ttk.Button(buttons, text='打开工具界面', command=lambda: webbrowser.open(url), state='disabled')
    browser.pack(side='left', padx=5)
    ttk.Button(buttons, text='打开数据目录', command=lambda: os.startfile(web_app.STATE)).pack(side='left', padx=5)

    def close():
        if messagebox.askyesno('退出', '退出会停止本地服务。请先完成正在运行的生成任务。', parent=window):
            window.destroy()

    ttk.Button(buttons, text='退出', command=close).pack(side='left', padx=5)
    window.protocol('WM_DELETE_WINDOW', close)
    errors = []

    def serve():
        try:
            web_app.serve(args.port, False)
        except Exception as exc:
            errors.append(str(exc))
            traceback.print_exc()

    def ready(attempt=0):
        try:
            with urlopen(url + 'health', timeout=.3) as response:
                info = json.load(response)
                if (info.get('application') != 'symbol-studio'
                        or info.get('workspace_id') != web_app.workspace_id() or errors):
                    raise ValueError('本地端口被占用')
        except (OSError, ValueError):
            if errors or attempt >= 60:
                status.set('启动失败，请查看 workspace/launcher.log')
            else:
                window.after(250, lambda: ready(attempt + 1))
            return
        status.set(url)
        browser.configure(state='normal')
        webbrowser.open(url)

    threading.Thread(target=serve, daemon=True).start()
    window.after(250, ready)
    window.mainloop()


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        if sys.stderr is not None:
            traceback.print_exc()
        if '--no-browser' not in sys.argv:
            ctypes.windll.user32.MessageBoxW(None, '启动失败。' + str(exc), PRODUCT, 16)
        sys.exit(1)
