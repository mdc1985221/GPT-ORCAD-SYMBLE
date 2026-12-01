# Silergy SM8398ARHQ

本例按 Silergy SM8398A Rev. 1.0 第 19 页 Figure 16 排布原理符号。外框为 100 × 100 MIL，引脚采用 Capture Short，端点按 10 MIL 网格对齐。保留 16 个周边脚和接地 EP。

![SM8398A 短引脚符号](SM8398A_SHORT_PREVIEW.svg)

PCB 按第 21 页推荐焊盘生成，脚距为 0.45 mm。阻焊和锡膏采用示例工艺值。STEP 本体为 2.50 × 2.50 mm，总高 0.55 mm，端子和 EP 按机械图建模。[焊盘顶视预览](SM8398A_QFN16_2P5X2P5_P0450_preview.html)

## 重建

准备匹配的 Rev. 1.0 规格书、Python 依赖、Capture、Allegro 和 CadQuery。先在 Web 界面的环境设置中保存本机的 Cadence 路径，再从仓库根目录运行下面的命令。脚本会核对规格书版本并读取已保存的环境设置。

```powershell
python examples/SM8398A/build_sm8398a.py "C:/Datasheets/SM8398A.pdf"
```

完成后可从 `orcad-assistant/workspace/examples/SM8398A` 取得原理和 PCB 预览、回读报告及 `SM8398A_CADENCE_SHORT.zip`。设计包内含 OLB、DRA、PSM、PAD、SSM 和 STEP，文件名与目录使用 ASCII。

该样件已完成 17 脚 Capture 回读、Allegro 毫米与 mil 隔离板放置、STEP 重导入。目标设计的连线、DRC 和装配仍需验收。
