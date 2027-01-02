---
name: morpheion-agentkit-modeling
description: 在本仓库用造型台 morpheion-agentkit 和 Blender 从参考图、尺寸或现有网格建模。适用于选择造型方法、通用器物与零件建模、角色素体起稿、局部修形与动态复查，也可用于讲解建模步骤。纯二维绘图和一般软件维护无需加载。
---

# 造型台建模

先判断交付物。用户问做法时，用目标物讲清怎样拆形、第一步建什么、怎样判断做对。用户要求施工时，按授权完成建模和验证。已有模型从指定基线继续，局部修改直接进入对应工序。

从仓库根运行 `./studio/cli`。先读项目规则，按任务查 `studio/INTEGRATION.md` 和对应命令帮助。座舱返回的 `./cli`、`samples/` 示例以 `studio/` 为当前目录。命令和新路径用 ASCII，保留既有数据字段和对象名。工具只接收明确输入，不搜索模型。模型、配方和进度留在各自项目。

- 通用项目用 `./studio/cli init --verbose` 查看流程。需要创建目录时加 `--new project-dir`，只用尚不存在的路径。
- 角色任务读 [角色建模](references/character.md)。道具、建筑构件或独立服饰不自动进入角色流程。
- 续作有清单时用 `./studio/cli init --manifest project-dir/progress.json`。用实际文件和求值结果核实进度。单独执行工具无需先建项目。

## 实模修形与复盘

- 发束、饰件、材质起稿先用 `example locks|ornaments|material --pretty` 任选一项写到新文件。已有配方用 `plan --recipe FILE --stage refine`，完整参数看 `help TOOL --verbose`。静态工程可直接 `export FILE model.blend --iterate`，按回执路径复查。
- 用完整专项名查帮助，如 `help inspect --delivery`。运行环境入口见 `help blender`。多机位 CPU 快览先读 `preview_sheet`，逐张复核仍用全部原图。整份验收规格用 `from_spec` 建项后，执行时用 `bind_spec: true` 一次关联全部检查，核对 `binding_summary`。超过 32 项保留同一份规格和摘要。

- 首次启用 Blender 后按 `runtime_environment` 选路，必要时用 `status` 查看。若容器禁止隔离，改用 JSON 分件放样和组装，保留原隔离要求。验收组合工程可先用 `inspect --delivery model.blend --list`，再按[多对象规格](../../../studio/delivery_check.md)查部件、间隙和接触。

- 在 Linux 和 g++ 环境先用 [CPU 几何快览](../../../studio/fast_preview.md) 检查轮廓、体量与遮挡。放样用 `loft recipe.json --quick`，已有工程用 `views --quick model.blend`。需要同机位对照时加 `--reference`。快览不确认真实光影、透明、纹理和动作。正式出图遵守当前项目的设备要求。

- 组合配方有设计内嵌接时，只在 `allowed_intersections` 写明允许的零件对，核对实际交叉数和其余零件。交付时按实际场景对象名建规格。用 `plan --from-spec checks.json` 拆出检查项。DSH 和 Codex 的 plan 可传 `from_spec`，execute 用 `items` 共用一次冷开检查，漏绑时用同任务 `reuse_report` 引用原回执。关系检查用 `assembly_relation` 和明确的 `target`。同机位两稿观感用 `visual_comparison`，逐张看图后在 review 引用回执、全部对照图并说明观察。表面数值用独立的 `surface_quality`。

- 已知类别时先用 `help --capabilities --category topology` 等查输入，按[结构化意图](../../../studio/intent_plan.md)规划。DSH 和 Codex 可直接向规划工具传 `checks`，同一工程、同一规格用 `items` [一次关联多项](../../../studio/task_evidence.md)。检查 `missing_evidence`，只补缺项，复核时逐项引用回执。
- 已有长报告先用 [report](../../../studio/report_view.md) 读摘要和关键指针，需要明细再分页。保留原始回执，摘要不能代替证据。
- 多个问题放在一起查 `plan`，用逗号分开部位与症状。先看「实模入口」「待查」和「未识别子句」，逐项核对用户目标，关联工具按需选。用 `help --index 关键词` 找输入模板、实件复查和侧栏位置。单项配方用 `help 命令 --verbose`。见[工具索引与侧栏](../../../studio/discovery.md)。
- 有读数时先做[结构化诊断](../../../studio/diagnosis.md)。按帮助中列出的测量模式加 `--next`，已有报告用 `plan --report report.json`，自定义测站按 `plan --schema` 给出数值、单位、阶段和限值。不同测站或基线分组，修前反例与当前稿分样本复诊。
- 先解决保护、运动方式与缺测，复看最高优先级依据，再选专项工具。修后同站重新判读。只有描述时按部位、姿势、症状查 `plan` 找首测方法，未匹配时查 `help --index`。自测与试片只验证工具。
- 已有同拓扑网格和位移锚点时，用 `plan local-fit` 和 [实模试修](../../../studio/local_fit.md) 按同姿取样、分层归因、代理试形、原网保护与撤回。默认按局部规模和 `误差预算mm` 自动选代理密度。连续调整沿用输出目录加 `--resume` 做数值复验，需要三向对照页时加 `--visual`，需要工程副本时加 `--project` 独立冷开复验。用专用入口处理双轴联合应变（`plan coupled`）、布量与垂褶（`plan cloth`）、独立外壳（`plan shell`）和关节搭盖（`plan joint`）。黑线先分解光照、材质和法线。
- 按会话[复盘](../../../studio/audit.md)用 `./studio/cli audit --session latest --bottlenecks`，按日查 `./studio/cli status --log --days 2`，区分试片、实模、模块调用与重复复测。用实测读数和同机位对照判断效果。

## 把目标拆成能编辑的形体

先用一个可靠尺寸定标，统一毫米、原点、朝向和视图投影。用正侧轮廓确定高度、宽度、深度与中心偏移。只有单视图时标明哪些厚度和背面结构是推断。按连接方式拆件，可动件先定转轴和间隙，连续曲面优先保持连续拓扑。

| 观察到的结构 | 优先做法 | 判断依据 |
| --- | --- | --- |
| 沿轴或路径变化的实体 | `help loft`，先在端点、极值和转折处放少量截面 | 检查截面之间的过冲、切向和封口，局部加站 |
| 有独立外形的壳体、护具或鞋楦 | `plan shell`，从正交图外缘放样，固定区和留空区分别设定间距 | 用未参加放样的截线核对外形，再用 `contact` 查相穿与装配。检查使用姿态下的开口、遮挡和落地 |
| 参数重复或能写成函数的曲面 | `help generate`，查 `example patch --source`，仅执行可信代码 | 调整参数后检查边界、接缝和采样误差 |
| 现有网格的轮廓或体量偏差 | `plan section-fit`，先取形变前后的同站截面，再处理局部起伏 | 复查固定区、邻环和另一视角，检查折痕有无转移 |
| 关节弯曲、塌陷或穿入 | 用 `plan joint` 和 `plan joint-cases` 按结构查例，先辨刚性、留隙或内褶搭盖。按 `help overlap` 取同姿轨迹 | 用 `joint --preflight audit.json` 查转角过渡、折返、厚度和实际交段。未定运动方式只诊断 |
| 多件配合或动作变形 | `help assembly`、`help contact`，需要时查 `plan dynamic-fit` | 分开检查静止形体、运动范围和接触，覆盖过渡位置 |
| 换重、滚动、支撑或负重 | `plan balance`，按当前动作与接触面设定质量、摩擦和支撑相 | 检查同点滑移、压力中心余量及实际接触点分力。在换重处补子帧，保持差分时间跨度。换装或改重后重新取样 |

表中参数接在 `./studio/cli` 后。查看 `help geometry`、`help topology`、`help diagnostics` 可继续选工具。先修大形，再修过渡和细节。只有采样不足或布线妨碍造型时才加密。重排点号前核对权重、形态键和已有映射。

## 最小示范

在仓库根用一个独立旋钮演示放样。示例在临时目录写入配方、规格和可编辑工程。执行示范时用新目录，实际项目换用自己的配方。

```bash
work=$(mktemp -d) || exit 1
./studio/cli example knob > "$work/knob.json" &&
./studio/cli loft "$work/knob.json" --validate &&
./studio/cli export "$work/knob.json" "$work/knob.blend" --verify &&
./studio/cli inspect --delivery --example > "$work/spec.json" &&
./studio/cli inspect --delivery "$work/knob.blend" --spec "$work/spec.json"
```

截面每行是高度、全宽、全深。例件高 34 mm，最大直径 26 mm。练习时只改握持段，比较侧面收束，检查底座和总高是否保持。放样的 --sample 返回库样件，正式工程用 export。按目标调整规格，核对实际场景单位、尺寸和拓扑。导出一致与尺寸达标分别看 verified 和 passed。

## 验证与撤回

- **生成器内部算出的指标不算独立验收证据。** 参数回读、裸坯设计截面、眼唇环自检、测试通过和助手自评各有用途，均不能替代最终求值网格、独立原画标注、留出视角和用户接受。用 `inspect --projection` 冷开复测，先看正面，再看侧面，留出 45° 或背面。超差或缺测逐项报告，禁止平均抵消。
- 每轮只定一个主题和交付范围。可编辑素体按结构检查，角色神似度另做外观评审。保留上轮基线，用户明确接受对应稿后才可发布。禁止代填人工接受，未通过不更新 DSH。详见 [独立投影验收](../../../studio/projection.md)。

- 在副本或内存中改动。保持同机位、同尺度和光照，复查关键轮廓、截面、厚度、接缝及相邻件。刻意保留的孔口按设计核对。
- 复查 Blender 求值后的网格、法向、意外开边、自交和保护区。输出工程时冷开复测。命令自测只证明工具试片，用户模型需要独立证据。
- 交付说明改动、证据、未覆盖项和撤回方法。未获准合回时保持原基线。仅结束本次启动的独立后台，不关闭用户窗口。
