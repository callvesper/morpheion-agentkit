# 冷开交付验收

`inspect --delivery` 在新的 Blender 进程中打开明确指定的工程，只读检查保存时刻的求值网格。无需 Blender 侧栏插件，不连接常驻后台。只检查可信文件，冷开禁用脚本自动执行。如果 Blender 报告脚本或驱动执行受阻，验收返回 `AUTOEXEC_BLOCKED`。未保存的编辑、其他姿势、外观和连续碰撞须另行复核。

## 从仓库根目录试用

以下命令使用自带 34 mm 旋钮。请在没有同名文件的目录中生成报告和配方。示例规格只适用于该样件。

```bash
./studio/cli inspect --delivery --example > checks.json
./studio/cli export studio/samples/knob.json knob.blend --verify
./studio/cli inspect --delivery knob.blend --spec checks.json > delivery.json
./studio/cli stop
```

`--example` 只输出规格模板，不启动 Blender。导出核对源与成品是否一致，交付验收额外检查成品是否达到指定物理目标。检查已有工程只需第三条命令。

可在实际检查末尾加 `--next`。命令保留原始读数、工程及规格摘要、独立交付要求和退出码。`measurement_diagnosis` 逐项复算尺寸误差与几何上限。也可用 `plan --report inspection.json` 复诊。缺少单位、对象或高度带需要先补测。DSH 和 Codex 支持[同份回执分项复核](task_evidence.md)。

## 编写检查规格

```json
{
  "unit": "mm",
  "dimensions": {
    "height": {"target": 34, "tolerance": 0.01},
    "base_diameter": {"z_mm": [0, 3.2], "target": 20, "tolerance": 0.01}
  },
  "geometry": {
    "non_manifold_edges": 0,
    "loose_vertices": 0,
    "self_intersections": 0
  },
  "require_standalone": true
}
```

- 必须指定 `unit` 为 `mm`。当前视图层只有一个网格对象时自动选择。从组合工程中单独检查一件时，顶层填 `object` 和确切对象名。检查多件用下文的 `objects`。依赖检查始终覆盖整个文件。
- `dimensions` 和 `geometry` 合计至少一项。只核对明确列出的要求。未知字段、重复字段和非法限值均拒绝。
- 物理尺寸按求值顶点乘求值对象的世界矩阵，再乘场景的 `scale_length × 1000` 换算为毫米。包含对象变换、当前形态和求值修改器。无物理单位或存在孤立顶点时，尺寸要求不予通过。
- `width`、`depth`、`height` 分别测量世界 X、Y、Z 轴方向的包围盒跨度。目标值为正，绝对允差至少为零且小于目标值，全部按毫米计。未旋正的对象会按实际摆放方向测量。
- 圆形区段用以 `_diameter` 结尾的名称，如 `grip_diameter`。输入不含空格的小写英文、数字和下划线。轴线为穿过全件 XY 包围盒中心的世界 Z 平行线。`z_mm` 为距网格底面的下、上界，设为同值可测单个截面。取区间内顶点以及网格三角面与两端平面的交点，计算最大半径的两倍、X 和 Y 跨度。三者与目标的最大偏差必须在预算内。报告的 `actual_mm` 为最大径向直径，`max_error_mm` 为三项最差偏差。适用于同轴圆形外包络。该检查不证明截面圆度，也不衡量最小收腰直径。区段越界或无几何数据会拦截。
- 几何字段均为允许的最大计数。`boundary_edges` 统计单面边，`non_manifold_edges` 统计关联面数不等于 2 的边，含边界和游离边。`loose_edges` 统计无面边，`loose_vertices` 统计未进入三角面的顶点。`degenerate_triangles` 统计零面积求值三角面。`self_intersections` 使用造型台 BVH 统计不共享顶点的相交三角面配对，只在指定时运行。未检测的项目不等同于零缺陷。
- `require_standalone` 默认为 `false`。开启后，Blender 枚举到外链库或未打包外部路径均会拦截。此项不涵盖自动执行脚本在运行时动态查找的资源。

## 多对象与部件间距

```bash
./studio/cli inspect --delivery assembly.blend --list
./studio/cli inspect --delivery --example multi > assembly-checks.json
# 将示例中的对象、限值和单位按设计核实后运行
./studio/cli inspect --delivery assembly.blend --spec assembly-checks.json --next > assembly-result.json
./studio/cli report assembly-result.json --level detail --pointer /relations
```

`--list` 用于编写规格前核对对象与尺度。当前视图层的网格按名称排序，最多列 4096 个，超出时标记 `inventory_truncated`。清单不产生 `passed`，验收需另给 `--spec`。

- `mesh_candidates` 保留原名称数组。`mesh_inventory` 以相同顺序逐件给出 `object`、`dimensions_mm` 和 `bounds_mm`。尺寸依次为宽、深、高，包围盒为两组世界 XYZ 最小值和最大值。两者均使用当前帧的求值顶点、世界变换和场景物理单位。
- 缺少物理单位、场景重名、对象无法求值、空网格、零缩放或孤立顶点等情况会使该行的尺寸和包围盒为 `null`。查看该行的 `issues` 后再决定如何检查。有效平面沿法线方向的跨度可以为零。
- 若适配器只显示摘要，可用 `report FILE --pointer /mesh_inventory/0 --level raw` 读取完整清单文件的第一个对象。把 FILE 换为本次返回的 `full_result` 路径。

例如，检查外壳和嵌件的间隙可用以下规格。

```json
{
  "unit": "mm",
  "require_standalone": true,
  "objects": [
    {"object": "shell", "dimensions": {"height": {"target": 34, "tolerance": 0.1}}},
    {"object": "insert", "geometry": {"non_manifold_edges": 0}}
  ],
  "relations": [
    {"a": "shell", "b": "insert", "min_gap_mm": 0.1, "max_gap_mm": 0.5, "max_intersections": 0}
  ]
}
```

- 每次验 1–256 个不同网格，可选最多 512 对关系。每对关系的 `a` 和 `b` 都必须在 `objects` 中各登记一次。只用于关系检查的端点可简写为 `{"object":"neck"}`。缺项错误会指出具体关系和应补的条目。单件规格与多件规格分开使用。每对至少给一项限值，交换顺序视为同一对。
- `gap_mm` 是两个求值表面的最短距离，包含点面与边边最近点。上限可查悬空，下限可查留白。只要有一处接触，最小间距就为零，不能据此判定整条接缝贴合。完全包在内部而未触面时仍有正间距。
- `intersections` 统计接触或相交的三角面对，包括共面、共边、顶点接触和数值舍入范围内的接触。数量受细分影响，不能直接换算为穿入深度。允许嵌接的部件应按设计选限值。
- 在 `objects` 和 `relations` 中逐项读取 `passed` 和 `issues`。顶层失败项按数组下标从 0 编号。退化表面或计算超限返回 `RELATION_UNRESOLVED`，缺测值为 null。关系检查每个网格最多 25 万三角面，全部配对累计最多 100 万输入面、600 万包围盒对、50 万候选三角面对。大工程可拆分规格。
- `recorded_paths` 包括追加数据记下的来源。仅有来源记录的路径记作 `weak_reference_paths`。仍需读取的外部文件计入 `external_paths`，链接库另计 `linked_libraries`。同路径同时用于真实依赖时仍会拦截独立交付。

## 判读报告

退出码 0 表示通过所列检查，2 表示至少一项超限或缺少必要证据，1 表示参数、文件或执行错误。实际验收时同时核对退出码和 `passed`。报告附工程和规格的 SHA-256、场景单位、对象名、帧、测量值和 `issues`。更换文件后重新检查。几何和尺寸通过不能代替设计验收。

回归测试可从 `studio/` 运行 `python3 -B -m unittest -v delivery_check_test`，要求 Blender 4.5 与带 NumPy 的 Python。只生成临时空场景试件。
