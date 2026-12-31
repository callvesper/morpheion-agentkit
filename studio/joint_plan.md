# 关节意图与案例检索

在造型台目录使用 `./cli plan`。它只返回说明和命令，不查找、打开或改写工程。

```bash
./cli help plan
./cli plan 膝关节
./cli plan 屈膝
./cli plan knee overlap
./cli plan 膝窝搭盖
./cli plan 关节留隙
./cli plan 屈肘时袖口穿手
./cli plan joint-cases
./cli plan joint-cases knee-arc
./cli plan 关节案例 膝 失败
./cli plan joint-cases sleeve success
```

读取 JSON 的 `运动方式`、`判别` 和 `步骤`。步骤按顺序给出 `命令`、`检查` 及适用的 `条件`。命令省略 `./cli` 前缀。先读条件，准备自己的明确输入，再决定是否运行。`工具组合` 与 `按症状选用` 帮助选择专用工具。单独查询手足、旋腕、肩胸比例、关节滚滑、权重或法线仍有各自入口。

## 先判运动方式

关键词用于选择说明。实际测量按配方中的 `运动方式` 和分区执行。仅凭“接触”、相交数量或一张截图无法判断内褶是否允许交叠。未指定、否定、冲突或存疑时保留 `待判断`。

| 运动方式 | 先查什么 |
| --- | --- |
| 刚性 | 核对枢轴和止挡。按 `限值.刚性误差mm` 查两段形状，确认没有意外相穿。 |
| 留隙 | 指定 `分区.间隙两侧` 和正的 `限值.最小间距mm`。独立件还可用 [contact](contact.md) 的近接规则查上下限。 |
| 搭盖 | 指定 `内褶框mm`、分区中的 `搭盖区`、`外露区` 和 `折线mm`，另给 `参照` 或 `应搭盖` 姿势。核对三角面归属和交段两端，复看斜侧外缘及回程。 |
| 待判断 | `只诊断` 为真，实测结果的 `通过` 留空。确认结构意图与证据后再定改法。 |

## 从示例到实测

`示例步骤` 可在空目录中按序运行。下列搭盖试片的正例应通过，反例会分别报告弯管、塌陷和过平，预期退出码为 2。输出目录须未使用。

```bash
./cli help overlap
./cli overlap --example sample
./cli overlap --audit sample/audit.json example-audit
./cli overlap --audit sample/negative.json
```

实测先按 [sections](sections.md) 编写 `track.json` 和 `sections.json`，再按 [overlap](overlap.md) 编写 `audit.json`。两份测量配方用同一 `captured/track.npz`，分别设置取向和测站。各姿势保持点序和三角表，首姿作为静止基准。伸直附近的剖面用固定面。搭盖验收采用屈曲取向时提供 `静止内向`，用固定面则须先对齐半角坐标。

```bash
./cli sections --get-track track.json captured
./cli sections sections.json sections-out
./cli overlap --audit audit.json audit-out
```

从受压或滚滑工具进入时，也可用 `./cli joint --preflight audit.json` 或 `./cli flex --preflight audit.json` 读取同一配方。分开核对原蒙皮、附加修正和最终表面。核对长轴、外弧和内褶后，按症状选择 [flex](flex.md) 检查滚滑与轴线、`joint` 检查主伸缩或 `hinge` 检查共边折角。组合动作还要查相邻衣片和接缝。复切相同测站，按 [protect](protect.md) 复测保护区和撤回。

## 案例和验证

`案例` 中的 `查阅` 可定位单条记录。`plan joint-cases` 支持编号、部位、工具、症状或结果，多个词用空格分开。成功与失败按同一症状配对，成功只覆盖所列诊断或局部修正。`knee-arc` 的 `试片` 提供可复跑命令与预期退出码。其余记录给出复测动作，不携带工程、权重或专用参数。工具自测不替代当前输入的同机位对照和实测。

在带 NumPy 的 Python 3.11 和已配置的造型台环境中运行 `python3 -B -m unittest joint_plan_test interface_test`。测试从空目录调用实际 CLI，检查示例、两种预检、反例拦截、检索和原有专门入口。
