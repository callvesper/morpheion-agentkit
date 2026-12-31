# 按测量结果选择下一步

从安装目录使用 `./cli`，仓库根改为 `./studio/cli`。有实测结果时优先用本页入口。只有描述时，`plan 主题` 用于寻找首测方法。报告诊断只读结构字段，跳过名称、关键词、原报告的自然语言建议。它不搜索工程，不从报告内的路径继续读取文件，也不执行推荐命令。

## 一次测量，直接诊断

```bash
./cli relay --coupled --example --measure --next
./cli contact --balance --example --next
```

查看结果中的 `实测诊断`。例如双轴试片执行了 169 组量测，18 组超限。命令成功表示量测已完成，超限仍需处理。诊断读取同号材料的单动、组合和留出读数，推荐下一项检查或求解。上面的试片只用于验证流程。

`--next` 保留原操作退出码，遇到拦截仍可能返回 2。先看诊断再决定如何重测。对需要明细的操作，诊断先读取同次运行的完整结果，默认输出摘要。需要存档时加 `--verbose`。没有合适的报告时会提示缺少可用报告。没有此选项时保留原接口。

## 重用已有报告

```bash
./cli plan --report report.json
./cli plan --report shape.json --report contact.json --verbose
./cli plan --report audit.json --sample NAME
./cli plan --report - < report.json
```

显式提供文件、JSON 字符串或标准输入。每个报告算一个独立来源，编号从 1 开始。多个来源只合并问题清单，不跨报告推断同一对象、同一材料或同一姿势。`--sample` 在单份关节审计、试修或排序报告里按名称精确选取目标。比较多版时分别选样，避免把修前反例当作当前状态。摘要没有保留细节时，可能先要求明细。不给名称时会列出各待测样本的问题，跳过参照。文字和报告一同给出时，优先使用报告。

以下演示不接触已有工程。

```bash
dir=$(mktemp -d)
./cli overlap --example "$dir/sample"
./cli overlap --audit "$dir/sample/negative.json" --verbose > "$dir/audit.json" || test "$?" = 2
./cli plan --report "$dir/audit.json" --sample 弯管
./cli plan --report "$dir/audit.json" --sample 塌陷
./cli plan --report "$dir/audit.json" --sample 过平
```

第二个样本缺少有效截面，先补测。其余样本检查滚滑、转角过渡和外弧。换掉名称或解释文字，物理量和结构字段相同就会得到相同的判读。

### 可读报告

| 来源 | 实际依据 |
|---|---|
| `diagnose`、`detail --surface`、`detail --chord` | 原面覆盖、拓扑、双尺度一致性、修前后差分、参照不足和新增异常 |
| `outline` | 目标外缘或标尺的实测偏差、允许偏差和缺测行。没有限值先补标定 |
| `protect --capture`、`protect` | 复原误差、保护和邻环、响应、分层联动、法线及缺测。可读取目录中的 `result.json` |
| `loft --validate`、`loft --sample` | 放样回位、边界、自交和部件交叉。边界需要与设计开口对照 |
| `preview --rank` | 用完整排序报告或同次 `--next` 识别边界、目标、待回装、拦截和实际回读。按任务名选样。旧报告缺目标时要求补测 |
| `preview --fit` | 选中的实际方案或所有强度被拦截的原因。已淘汰方案不影响合格方案 |
| `sections`、`overlap --audit`、`joint/flex --preflight` | 逐姿交点、材料分区、内褶、外露、角度过渡、厚度、截面覆盖。保留缺测 |
| `joint`、`hinge`、`flex` | 翻面、保护偏差、修前后主伸缩和折角、缺测和回位 |
| `weights --compare`、`relay --coupled` | 方案复验和留出误差、同面单轴与组合超线、保护和角度区间 |
| `cloth --motion`、`contact --scan`、`contact --balance` | 固定点偏移、包络余隙、接触失联、相穿、支撑和加密帧 |

以上只接受对应量测结构。配置文件、纯自测结果和任意描述不当作测量证据。只读报告不核实原网格身份，必须先确认来源。未采样位置及观感仍须复查。

## 通用读数

```bash
./cli plan --schema
./cli plan --example | ./cli plan -
./cli plan --input measurements.json
```

可让外部测量工具直接提供以下 JSON。示例只给定一组量尺，名称可以是任意对象或区域的本地编号。

```json
{
  "schema": "formkit.measurements.v1",
  "axes": "dual",
  "readings": [
    {"scope":"p1","metric":"strain","phase":"rest","unit":"ratio","value":1.00,"max":1.50},
    {"scope":"p1","metric":"strain","phase":"axis_a","unit":"ratio","value":1.14,"max":1.50},
    {"scope":"p1","metric":"strain","phase":"axis_b","unit":"ratio","value":1.27,"max":1.50},
    {"scope":"p1","metric":"strain","phase":"combined","unit":"ratio","value":1.56,"max":1.50}
  ]
}
```

- `scope` 由提供者指定，同一编号只代表同一基线、测站、材料与对照组。多处测站或多组角度另起编号。不要拿不同三角面的独立峰值冒充同面四态。
- `metric` 与 `unit` 必须成对。用 `plan --schema` 查完整清单。毫米、角度、曲率和无量纲比值互不替代。主伸长比 1.5 表示原长的 1.5 倍。示例限值不自动推广。
- `value` 给出有限数值，缺测给 `null`。允许只给 `min` 或 `max`，边界包含在内。无上下限时补项目标准，不自动猜合格线。
- `phase` 可选静止、普通姿势、单轴、双轴、回程或留出，枚举见 `--schema`，默认 `pose`。同组同指标同阶段只给一次。静止合格、动作中才出现偏差时，先查分层。回程点位不能复原时先检查驱动恢复。
- `axes` 默认为 `unspecified`。只有声明 `dual`、静止和两次单动都在同一限值内、组合超线时，才从这些应变读数推荐双轴求解。缺单轴要补测，单动已超线先比较权重方案。
- `motion` 可给 `rigid`、`gap`、`fold` 或 `unknown`。未判定的间隙、搭盖或穿入先辨运动方式。内褶许可必须在 [分区审计](overlap.md) 中核对。此字段不豁免任何碰撞。

## 读取结果

`阶段`、`首选工具`、`建议` 给出当前操作。模板中的文件名、点号、单位占位符必须换成本次输入。按 `步骤` 的证据定位原报告，`待前项解决` 为真时先不执行。顺序是保护与回退、运动判别、补测、接触定位、归因、专项处理、复查。优先级表示依赖关系，同级并列。默认显示代表性读数，`--verbose` 展开所有命中。通过保护和碰撞检查仍需独立的形体对照。

`./cli status --log --days 2` 在 `实测首因` 汇总首项规则，在 `推荐` 统计工具。日志不记录原始测点、报告内容和文件路径。试片与实模的用途由调用方区分，首项规则的频次不能证明修复成功。

扩展时将新数据格式接入 `measurement_readers.py`，将新的评价或工具模板加入 `diagnosis.py`。纯文字查例仍由 `planning.py`、`joint_plan.py` 提供。新规则用同一输入只改变一个读数、换名称、缺测、错误单位和反例做回归，见 `diagnosis_test.py`。
