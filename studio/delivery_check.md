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

- 必须指定 `unit` 为 `mm`。当前视图层只有一个网格对象时自动选择。多网格请在顶层增加 `object` 并填入确切对象名。每次只验一个网格，依赖检查覆盖整个文件。
- `dimensions` 和 `geometry` 合计至少一项。只核对明确列出的要求。未知字段、重复字段和非法限值均拒绝。
- 物理尺寸按求值顶点乘求值对象的世界矩阵，再乘场景的 `scale_length × 1000` 换算为毫米。包含对象变换、当前形态和求值修改器。无物理单位或存在孤立顶点时，尺寸要求不予通过。
- `width`、`depth`、`height` 分别测量世界 X、Y、Z 轴方向的包围盒跨度。目标值为正，绝对允差至少为零且小于目标值，全部按毫米计。未旋正的对象会按实际摆放方向测量。
- 圆形区段用以 `_diameter` 结尾的名称，如 `grip_diameter`。输入不含空格的小写英文、数字和下划线。轴线为穿过全件 XY 包围盒中心的世界 Z 平行线。`z_mm` 为距网格底面的下、上界，设为同值可测单个截面。取区间内顶点以及网格三角面与两端平面的交点，计算最大半径的两倍、X 和 Y 跨度。三者与目标的最大偏差必须在预算内。报告的 `actual_mm` 为最大径向直径，`max_error_mm` 为三项最差偏差。适用于同轴圆形外包络。该检查不证明截面圆度，也不衡量最小收腰直径。区段越界或无几何数据会拦截。
- 几何字段均为允许的最大计数。`boundary_edges` 统计单面边，`non_manifold_edges` 统计关联面数不等于 2 的边，含边界和游离边。`loose_edges` 统计无面边，`loose_vertices` 统计未进入三角面的顶点。`degenerate_triangles` 统计零面积求值三角面。`self_intersections` 使用造型台 BVH 统计不共享顶点的相交三角面配对，只在指定时运行。未检测的项目不等同于零缺陷。
- `require_standalone` 默认为 `false`。开启后，Blender 枚举到外链库或未打包外部路径均会拦截。此项不涵盖自动执行脚本在运行时动态查找的资源。

## 判读报告

退出码 0 表示通过所列检查，2 表示至少一项超限或缺少必要证据，1 表示参数、文件或执行错误。实际验收时同时核对退出码和 `passed`。报告附工程和规格的 SHA-256、场景单位、对象名、帧、测量值和 `issues`。更换文件后重新检查。几何和尺寸通过不能代替设计验收。

回归测试可从 `studio/` 运行 `python3 -B -m unittest -v delivery_check_test`，要求 Blender 4.5 与带 NumPy 的 Python。只生成临时空场景试件。
