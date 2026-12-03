---
name: cadence-datasheet-intake
description: 核对 Cadence 建库用规格书的完整料号、封装版本、引脚表和机械来源。用于多封装 PDF、引脚提取错误或模板匹配。
---

先读项目的[建库流程](../../规格书到器件库-建库与验收流程.md)。从订货表、封装图和引脚表交叉匹配，文件名用于定位。多封装时先选择对应版本，按页核对脚位集合。结合俯视、底视和推荐 PCB 图确认方向。

逐项记录页码、单位、规格书值、推导值及工艺预设。识别失败进入原 PDF 加 CSV 的补录流程。脚数相等时仍比较脚号集合，尤其检查跨页、EP、缺球和重复脚号。

修改识别逻辑时重点检查 `assistant_core.extract_pdf`、`pcb_workflow.inspect_pdf` 和 `web_app.Workspace`。回归用 SC8238 两版本和单版本 SHC1040，核对页面选择、CSV 恢复和原 PDF 归档。
