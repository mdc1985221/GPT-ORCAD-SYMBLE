# symble-foot print-auto 使用说明

Windows EXE 版 · 器件库搜索与恢复更新

## 1. 解压并运行

1. 将 ZIP 完整解压到可写的本地目录，比如 `D:\EDA`。
2. 打开解压出的 `symble-foot-print-auto` 文件夹，双击 **`symble-foot-print-auto.exe`**。
3. 等程序打开浏览器。默认地址是 [http://127.0.0.1:8768/](http://127.0.0.1:8768/)。使用时保持启动窗口打开，退出窗口会停止本地服务。

请把 EXE 和同目录的 `_internal` 一起保留。默认端口被占用时可在 PowerShell 运行 `.\symble-foot-print-auto.exe --port 8769`。

## 2. 需要哪些环境

| 功能 | 环境 |
| --- | --- |
| 双击运行、导入资料、编辑及预览 | Windows 10／11 64 位和 Edge 或 Chrome。主程序已内置 Python 和所需依赖。 |
| 生成 Capture 原理图库 | 本机安装并授权 OrCAD Capture，准备匹配的 Tcl 解释器、Capture 数据库 DLL、依赖目录和源符号库。 |
| 生成 Allegro PCB 封装 | 本机安装并授权 Allegro PCB Editor。开发机验证基线是 Cadence 16.6 P004。 |
| 生成 STEP | 按下方命令安装独立 CadQuery 运行环境。 |
| 识别扫描件或用 AI 补录 | 本机 OCR 使用 Windows 的 OCR 语言功能。若使用外部 AI，则需网络及相应服务商的 API 配置。 |

### Cadence 路径设置

打开左侧齿轮「环境设置」，填入本机实际路径。

- Allegro 程序填 `allegro.exe` 完整路径。
- OrCAD Tcl 填匹配 Capture 的解释器，例如 `tclsh84.exe`。Tcl 与 Capture 数据库 DLL 的位数及版本需要匹配。
- Capture 数据库组件填 `orDb_Dll_Tcl.dll` 完整路径。
- 工具目录填包含所需库文件的本机 `bin` 目录。
- 符号源库填 `MiscLinear.olb` 完整路径。源库器件填 `LM555`。

预填的 `D:/tools/...` 是开发机示例。生成失败时，检查路径、许可证，以及 Cadence 程序能否单独正常启动。

### 安装 STEP 生成环境

需要生成 STEP 时，安装 64 位 Python 3.13 并启用 Python Launcher。在 EXE 同目录打开 PowerShell，执行：

```powershell
py -3.13 -m venv model3d-runtime
.\model3d-runtime\Scripts\python.exe -m pip install -r .\requirements-model3d.txt
```

安装依赖需要联网。安装完后重新打开 EXE。可在 3D 页查看生成能力。

[Python for Windows](https://www.python.org/downloads/windows/)

## 3. 导入、生成、下载

1. 点「导入资料」，上传原版 PDF、引脚 CSV 或项目 JSON。
2. 核对型号、引脚方向和焊盘预览。多个封装时先选对应版本。可在原理符号预览中按 10 MIL 格点调整引脚和框。
3. 选「符号 + PCB」，点「生成并验证」。安装 CadQuery 后，已核对且支持自动 3D 的模板可随联合生成输出 STEP。
4. 点「下载 Cadence 库」。可在器件库查看三件套以及单独打开或下载关联规格书。OLB 用于 Capture，PAD 目录加到 Allegro 的 `padpath`，PSM 和 SSM 目录加到 `psmpath`。

MT3200CP Rev. 0.91 与 VCNL36829UM Rev. 1.0 的已核对 PDF 可用普通入口自动载入参数。文件改名仍能识别。其它版本或陌生 LGA／OLGA 可能需要通过「AI PDF」补录或人工核对焊盘和方向。目标板 DRC 和制造工艺需在实际项目验收。

## 4. 保留旧器件库

新安装默认在程序旁创建 workspace。升级请先备份原工作区，退出新旧服务，将新包解压到单独目录。不要覆盖旧版 workspace。复用旧库时，在新程序所在目录打开 PowerShell，按实际路径修改并运行以下命令。

    .\symble-foot-print-auto.exe --workspace "D:\EDA\旧版\workspace" --port 8766

也可以在桌面快捷方式的目标中给 EXE 追加上述两个参数。启动后在器件库核对路径和版本数。直接双击未带参数的 EXE 使用程序旁的默认工作区。不要从两个服务同时修改同一工作区。原工作区里的 model3d-runtime 会优先复用。当前 Windows 用户的加密 AI 设置继续保留，换电脑或用户时需重新配置。点击「继续上次」可恢复草稿。

## 5. 搜索与恢复

切换「全部版本」可查看被折叠的历史版本。按型号、厂家、封装、引脚数、PDF 名组合搜索，例如 GC5623 35P。输入「缺文件」或「缺资料」可筛选待补记录。更换文件后点击「刷新器件库」。

列表缓存可自动重建。原始文件损坏或误删时请从备份恢复。保留原程序即可回退，先关闭新版，再用旧程序打开原工作区。ZIP 不包含用户资料、API 设置、Cadence 或独立 STEP 运行环境。

## 6. 从源码构建

在 Windows 64 位的 Python 3.13 环境中，从仓库根目录执行以下命令。

    python -m pip install -r orcad-assistant/requirements.txt PyInstaller==6.14.2
    python -m PyInstaller --distpath dist --workpath build exe-packaging/windows/windows.spec
    Copy-Item exe-packaging/windows/README_CN.md,orcad-assistant/requirements-model3d.txt,LICENSE dist/symble-foot-print-auto/

将整个 dist/symble-foot-print-auto 目录一起分发。可选的自定义图标放在 exe-packaging/current-source/symble-foot-print-auto-logo.ico，缺少时使用默认图标。无需打包个人工作区。Rust 优选仍为源码试验项，未内置可执行文件。
