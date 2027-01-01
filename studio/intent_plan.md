# 按任务和输入选择检查方法

## 起稿和已有配方

```bash
./studio/cli plan --intent '{"object_type":"hair","stage":"create"}' --pretty
./studio/cli example locks --pretty > locks.json
./studio/cli plan --recipe locks.json --stage refine
./studio/cli plan --recipe locks.json --stage preview
```

请给示例选一个未占用的文件名。`--recipe` 只读明确提供的文件，按 JSON 结构识别类型。`.blend` 只识别为场景，不打开工程。起步示例有 `locks`、`ornaments` 和 `material`。返回的 `starter` 提供生成、运行和静态导出参数，`argv_template` 保留带空格的输入路径。请先补齐 `missing_inputs`。预览时若需先导出，再把实际工程路径填入 `after_export`。

也可以直接在 `--intent` 中指定 `object_type` 和 `stage`。支持发束、饰件、材质、服装、放样、函数曲面、组合件和工程，取值见 `plan --intent-schema`。阶段为 `create`、`refine`、`motion`、`preview` 或 `delivery`。指定 `inputs` 时用命令模板中的输入角色名。比如精修发束，已有引导线配方时可直接编辑后跑 `locks`，有工程和调节表时可选 `groom`。显式工具或检查类别优先，仍可在 `specialist` 看专项建议。规划不生成模型或验收证据。

## 按观测和检查项规划

有实际报告时先读报告。尚未测量时，按问题类型、已有输入和保护要求选第一项检查。以下命令从仓库根运行，不打开场景，不改动模型。

```bash
./studio/cli help --capabilities --category topology --input blend --verbose
./studio/cli help --capabilities --tool "detail --surface" --verbose
./studio/cli plan --intent-schema
```

能力目录沿用命令索引。用 `--group` 查工作台，`--tool` 区分具体模式，`--input` 查输入占位名或扩展名。按返回的 `next_offset` 继续 `--offset N --limit 10`。详细结果给出命令模板、输入、输出、是否支持测后诊断和复查提示。模板里的文件名、数值和 ID 须由调用者替换。目录不会扫描项目或核实文件内容。

## 已有验收规格时

先用 `inspect --delivery model.blend --list` 确认实际网格名，填好[多对象规格](delivery_check.md)。再运行 `./studio/cli plan --from-spec checks.json`。规划器只读规格，不启动 Blender。每个对象的尺寸、几何限值分别建项，每对关系各一项，要求独立交付时再加一项。返回完整规格的 `planned_spec_sha256`、检查项列表和批次数。超过 32 项自动分批，DSH 与 Codex 用 `bind_spec: true` 关联一次冷开结果，见[实测证据](task_evidence.md)。

若已有单项任务，在 `checks` 中加 `target`，字段沿用验收规格。关系用 `assembly_relation`。例如以下命令要求两件在当前姿势下满足指定间距且没有相交。

```bash
./studio/cli plan --intent '{"checks":[{"category":"assembly_relation","target":{"a":"shell","b":"insert","min_gap_mm":0.1,"max_gap_mm":0.5,"max_intersections":0}}]}'
```

`visual_comparison` 规划[两稿同机位观察](fast_preview.md)，`surface_quality` 规划独立的表面数值复核。

## 让不同问题共用一次测量

把下面的内容另存为 `intent.json`。

```json
{
  "goal": "核对交付规格并保留已有表面",
  "inputs": ["input.blend", "spec.json"],
  "checks": [
    {"category": "dimensional_accuracy"},
    {"category": "topology"},
    {"category": "delivery"},
    {"category": "surface_quality", "region": "rim"}
  ],
  "constraints": ["preserve_silhouette", "preserve_uv"]
}
```

```bash
./studio/cli plan --intent intent.json
./studio/cli plan --intent - < intent.json
```

前三项指向 `inspect --delivery`。确认对象、范围和[规格](delivery_check.md)相同后，可共用一次冷开。表面质量还需要同站参照和相邻区复查。尺寸合格不能证明 UV 未变。组件接入见[一次绑定多个检查项](task_evidence.md)。

| category | 首测入口 | 判读范围 |
| --- | --- | --- |
| `surface_quality` | `detail --surface` | 按共同采样点比较表面，另看轮廓与保护区 |
| `dimensional_accuracy` | `inspect --delivery` | 按场景单位、世界坐标和规格容差复算 |
| `topology` | `inspect --delivery` | 检查明确给出上限的几何计数 |
| `deformation` | `sections` | 同站比较多个姿势，查缺测、多层与相交 |
| `delivery` | `inspect --delivery` | 冷开核对工程、依赖和规格来源 |

- 每个检查可指定登记过的 `tool` 或 `region`。选择顺序为显式指定、模板所需输入齐备、类别默认。用 `selection_reason`、`missing_inputs` 和 `alternatives` 追溯。输入角色按模板精确匹配，`recipe.json` 只说明有对应配方，具体内容仍要通过该命令校验。
- `goal` 可以描述设计方向。单独查询时支持类别 ID 和 `improve_joint_deformation`。关节问题可列 `poses`，用 `symptoms` 补充 `sharp_transition`、`penetration`、`rest_pose_drift` 等。未识别项保留在 `unresolved_symptoms`，自定义约束须另定判据。完整名单见 `plan --intent-schema`。
- 输入文件上限 64 KiB，最多 32 个检查项。需要更多细节时仍可使用原始工具、全部参数与专项模式。自由文本用 `plan "袖口穿手，腋下黑线"`，文字推荐只用于找首测入口。

## 根据读数决定下一步

```bash
./studio/cli inspect --delivery input.blend --spec spec.json --next > inspection.json
./studio/cli plan --intent intent.json --report inspection.json
./studio/cli report inspection.json --level detail --pointer /dimensions
```

已有报告时，`recommended_tool` 依据 `measurement_diagnosis` 的优先级生成。原有意图仍保留在 `entries`，超限不改变命令的退出码。只检查给定范围，`acceptance` 保持为 0。详情见[测量诊断](diagnosis.md)、[报告分页与比较](report_view.md)和[调用复盘](audit.md)。
