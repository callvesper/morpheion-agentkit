# DSH 与 Codex 的待查项和实测证据

把需要回答的问题拆开，同一次检查只支持它确实测到的部分。示例从一份已导出的旋钮工程开始。以下 JSON 是各工具的调用参数，路径相对于当前工作区。文件名和编号须替换为实际值。

组合工程可在[多对象规格](delivery_check.md#多对象与部件间距)中为每个网格列明要求。报告只支持实际声明并测量的内容。某项未指定的对象不计入该项覆盖。任一部件或关系超限仍会拦截整份回执。`--list` 只查名称。

## 从规格直接建项

在同一个任务里，先给 `morpheion_agentkit_plan` 传以下参数。Codex 调用还需按安装说明提供 `workspace`。

```json
{"task":"assembly","from_spec":"checks.json"}
```

规格里的尺寸、拓扑、对象对和独立交付要求会拆成检查项。`from_spec` 保留整份规格的路径及摘要，按每批最多 32 项自动登记。35 项会得到 32 和 3 两批编号，独立交付只登记一次。核对 `check_count`、`batch_count` 和 `planned_spec_sha256`。无需另存子规格。对原文件执行一次冷开，使用以下参数关联本任务中该规格的所有检查项。

```json
{"task":"assembly","bind_spec":true,"argv":["inspect","--delivery","model.blend","--spec","checks.json","--next"]}
```

已经有本任务登记的完整通过回执时，可以改用以下参数。用实际的 `full_result` 或首次另存的回执路径替换示例。

```json
{"task":"assembly","bind_spec":true,"reuse_report":"inspection.json"}
```

`binding_summary` 返回请求数、已关联数、符合复测条件数和缺项数。检查 `all_eligible` 和 `incomplete_ids`（最多列前八项），明细看 `bindings` 或 `envelope_file`。复用时没有一项可关联会返回 `reused: false`。符合复测条件仍须逐项复核。更换规格路径或内容后重新规划并测量。原始规格已改变、旧稿回执、已重置或已被后续失败覆盖时均不可用原回执放行。

只关联一部分时，改用 `item` 或 `items`，每次最多传 32 个不同编号，不能与 `bind_spec: true` 混用。`item_batches` 按顺序给出编号，过长时仅展示 `first_batch`，全部编号在完整规划回执中。手工建项仍可直接指定要测的对象或对象对。

```json
{
  "task": "assembly-manual",
  "checks": [
    {"category":"dimensional_accuracy","target":{"object":"shell","dimensions":{"height":{"target":34,"tolerance":0.1}}}},
    {"category":"topology","target":{"object":"shell","geometry":{"boundary_edges":0}}},
    {"category":"assembly_relation","target":{"a":"shell","b":"insert","min_gap_mm":0.1,"max_gap_mm":0.5,"max_intersections":0}},
    {"category":"delivery","target":{"object":"insert"}}
  ]
}
```

对象名逐字匹配。交换 `a`、`b` 不改变关系。实测规格必须覆盖所列每一项，允许限值更严格，直径采样带必须一致。实际读数恰好落在更严的范围内也不能弥补规格里漏填或放宽的指标。仅有 `category` 的检查按本次规格声明的类别记录，不代表测了其他目标。配方名称与场景中的网格名可能不同，先用 `inspect --delivery model.blend --list` 核对。

## 一次建项

调用 `morpheion_agentkit_plan`，按返回的 `current_items` 获取各项编号。

```json
{
  "task": "knob-review",
  "checks": [
    {"category": "surface_quality"},
    {"category": "dimensional_accuracy"},
    {"category": "topology"},
    {"category": "deformation"},
    {"category": "delivery"}
  ]
}
```

同一任务重复提交相同检查会复用编号。可加 `goal`、`region`、`constraints`、`poses`、`symptoms` 和 `inputs`，变更范围会建立新项。也可把这些字段连同 `checks` 放入 `intent` 对象，避免与顶层同名字段混用。单项可指定 `region` 和已登记的 `tool`。只想看能力、症状或目标对应的方案时传 `preview: true`。原有 `query` 清单仍可续用。

## 只运行一次工程检查

先按交付约定准备[规格文件](delivery_check.md)。用 `morpheion_agentkit_execute` 将回执关联到多项。单项仍可用 `item`。

```json
{
  "task": "knob-review",
  "items": ["F2", "F3", "F5"],
  "argv": ["inspect", "--delivery", "model.blend", "--spec", "checks.json", "--next"],
  "output": "inspection.json"
}
```

冷开检查可一次关联不同对象及区域，按每项 `target` 单独核对。仅有 `region` 文字无法证明实际覆盖范围。出现 `structured_target_required` 时用 `from_spec` 或明确的 `target` 建项，使用新编号复用该次回执。非交付测量仍按区域分别关联。

冷开检查的 `criteria_met` 单列每项在当前规格下的数值结果。整份规格有超限时，`combined_check_failed` 保留拦截，已满足的单项仍可在报告中查阅。根据超限项修正并复测原规格后再提交复核。

逐项读取 `bindings`。其中 `linked` 表示本次结果是否属于该项，`eligible` 表示现有证据能否提交复核。缺少的内容见 `missing_evidence`，补测入口见 `next_action`。例如，规格只声明高度时，实测通过也仅能支持高度。要复核拓扑，须为关心的几何指标指定明确限值并重测。

| 检查类别 | 可绑定的工具 | 可复核范围 |
| --- | --- | --- |
| `dimensional_accuracy` | `inspect --delivery` | 规格所列的毫米尺寸、目标和容差。直径同时核对两个方向跨度和径向直径。 |
| `assembly_relation` | `inspect --delivery` | 指定对象对的间距和相交限值。已有 `dimensional_accuracy` 也可用对象对 `target`。 |
| `visual_comparison` | `views --quick ... --reference ...` | 两个版本、相同机位及尺度，至少两个观察方向。需另附实际查看的图片及观察说明。 |
| `topology` | `inspect --delivery` | 规格中明确声明上限的几何计数。 |
| `delivery` | `inspect --delivery` | 明确要求 `require_standalone: true`，冷开通过且无外部路径和链接库。 |
| `surface_quality` | `detail --surface recipe.json --trial` | 已配准的当前面与参照面，共同采样点有效且两项试形误差未升高。 |
| `deformation` | `sections recipe.json output-dir` | 至少两种输入姿势，各样本有不同坐标帧，覆盖指定姿势，各刀无交点、缺测和多层歧义。 |

同一帧换名或从多个角度切一次不能证明动作覆盖。坐标不同仍可能只是整体刚性转动，关节是否按目标动作变形须独立复核。

工具选择和证据规则相互独立。指定其他入口可以辅助排查，验收范围仍以表中有实测依据的部分为限。辅助诊断、`report`、`audit`、示例和工具自测不会生成可替代的实测。几何数据无法自动确认区域选择、UV 与权重保护、整体观感或连续动作安全。另行检查这些内容，并留意 `unverified_constraints`。静态旋钮缺少运动要求时可解释原因并将变形项记为「不适用」。

## 补关联，无需再次打开 Blender

执行 `inspect --delivery ... --spec ...` 时漏传编号，或稍后新增待查项，均可给 `morpheion_agentkit_execute` 传原任务、编号及 `reuse_report`。路径可用首次返回的 `full_result` 或同次写出的 `output`。这里不再传 `argv`，也不会另存模型。若新项仅需一份已有回执，可直接在该项首次复核时引用它。

```json
{"task":"knob-review","items":["F2","F3","F5"],"reuse_report":"inspection.json"}
```

`reused` 表示已经读取本任务登记的回执。应逐项看 `bindings` 的 `linked` 和 `eligible`，缺少证据的项目不会覆盖已有判断。仅复用本任务在同一构建下采集的成功冷开检查。核对基线、输入、规格、报告原件、另存输出及对应摘要。外部报告、复制件、其他任务及 `report` 的只读结果不能导入。将检查改记未覆盖后，旧回执不能恢复该项。此前版本未登记来源的回执需先重测一次。`status` 的 `recent_reports` 提供最近登记的路径，使用时会重新核对。

## 复核与恢复

检查原始数值后，用 `morpheion_agentkit_review` 对每一项分别记录。引用此次执行返回的 `full_result` 路径，或同次生成的 `output`。可附补充证据，一般最多六份。[视觉对照](fast_preview.md)可附十份，必须引用回执和 `review_images` 中的全部图片，在 `note` 记录观察。软件核对图片与来源，无法验证人的观看行为或审美结论。

```json
{
  "task": "knob-review",
  "item": "F2",
  "state": "已复测",
  "note": "冷开复核了规格所列高度和底径，其他尺寸未查。",
  "evidence": ["inspection.json"]
}
```

换会话后调用 `morpheion_agentkit_status`，传 `{"task":"knob-review"}`。忘记编号时传 `{"recent":true}`。从 `item_name` 查状态和报告路径，从 `model_unresolved` 找未结项。输入、回执、另存输出或附加证据缺失、内容变动都会使原判断回到「需复核」。用 `changed_files` 定位变化的文件。若任务绑定的 `baseline` 改变，请复核来源并另开任务。主动改记「未覆盖」等状态后，须重新测量才能再标「已复测」。

「已复测」仅记录复核者对当前范围的判断，`acceptance` 保持为 0。工具只信任当前本机安装和工作区任务清单中的执行记录，按路径和 SHA-256 检查文件变化。自行填写结论、另存一份内容相同的文件都不能代替执行回执。清单没有第三方签名。请勿手工改写清单或从不可信来源导入记录。

在配置好 Blender 的源码仓库中运行 `cd studio && python3 -B -m unittest -v task_evidence_test`，可用临时工程复现跨进程恢复、真实冷开检查、局部曲面与多姿势剖面、未覆盖和过期回退。
