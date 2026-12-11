# 参与贡献

用过工具后发现问题，或有验证过的建库办法，都可以提交。通过右上角的 **Issues → New issue** 选择「报告建库问题」或「贡献封装规则」。有可合入的代码、模板或测试时，可以 fork 仓库并提交 Pull Request。[选择反馈类型](https://github.com/mdc1985221/GPT-ORCAD-SYMBLE/issues/new/choose)

## 建库资料

- 写明厂家、完整订货料号、封装版本和资料修订版，附可公开的原厂链接及实际 PDF 页码。
- 分开记录引脚、器件机械端子、PCB 铜/阻焊/锡膏和 STEP 尺寸。标明单位、视图方向和依据。区分规格书值、推导值与工艺预设。
- 封装规则应说明适用范围和缺项，尤其是多封装候选、缺球、NC、裸露焊盘及非等距几何。
- 请分享你有权提供的资料。公司库、内部规格书、项目路径、账户凭据和 API 密钥应从提交中移除。

## 检查与合入

1. 维护者确认复现、资料出处及适用范围。同名但尺寸不同的封装分别验证。
2. 能重现的问题加入回归测试。涉及建库规则时，按验收流程检查 10 MIL 接点、脚号、单位、坐标及必要的 CAD 原生回读。
3. 用 PR 展示修改和验证结果。GitHub Actions 执行源码测试。Capture、Allegro、STEP 重导入及目标板验收分别记录。
4. 维护者审查后合入。通过验证的规则随版本发布，用户可用新版复用。

在仓库根目录运行现有回归测试。

```powershell
python -m pip install -r requirements-dev.txt
python -m unittest discover -s orcad-assistant/tests -q
node orcad-assistant/tests/test_library_dedup.cjs
```

现有许可证适用于仓库发布内容，商业使用需另行取得书面许可。[建库与验收流程](规格书到器件库-建库与验收流程.md) · [许可证](LICENSE)
