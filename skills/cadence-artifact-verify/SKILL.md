---
name: cadence-artifact-verify
description: 独立核对 Cadence 原理符号、PCB 封装、STEP 或设计 ZIP，适用于生成后验收和原生软件显示差异。
---

按[验收流程](../../规格书到器件库-建库与验收流程.md)逐阶段记录。Capture 回读脚号、类型、连接点格点及封装名。Allegro 用毫米和 mil 验证板比较实测铜尺寸、坐标、方向、丝印、Place Bound 和高度。STEP 重开后用同一坐标和比例比对 PCB 与模型，按顶、侧、底视检查细节。

ZIP 实际解压并检查需要的 OLB、PSM、PAD 和已生成的 STEP。核对 ASCII 名称和产物版本。用户目标板可用时单独验证放置和 DRC。报告写明每个阶段的用例和实际状态。

Capture 对每个 PART 回读真实 NC 脚的 Passive 类型与 No Connect 标志，核对带 `/NC` 的复用脚类型。临时原理图页上按绝对坐标命中每个连接点。目标工程验证网表时单独记录保留网络名及成功状态。
