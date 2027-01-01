# 导出可编辑 Blender 工程

`export` 将一份放样或专项配方、库样件或本地网格工程另存为独立的 `.blend`。从仓库根目录运行，目标目录需要已存在。使用可信的 Blender 4.5 输入。

```sh
./studio/cli export studio/samples/knob.json knob.blend --verify
./studio/cli export knob.blend copy.blend
./studio/cli stop
```

支持直接传当前工作区的 D 码和带有效模型引用的生成、雕刻成功回执。例如 `./studio/cli export D_ID head.blend --verify`。失败回执请改用显式恢复码。

第一个命令按需调用放样后台生成样件，保留内嵌配方。第二个命令只读取显式输入的工程。两种输入都会另外调用两个独立的 Blender 进程，分别完成另存前测量和另存后冷开复查。临时进程关闭自动脚本执行，用户文件不会送入可复用的后台。默认总是复验，`--verify` 可以省略。

- **专项配方**　`example locks`、`example ornaments` 和 `example material` 的 JSON 可直接导出静态发束、珠饰和材质试片，无需安装侧栏。复合饰组先用 `ornaments` 生成零件配方。运动与插件联测继续使用对应工作台的 `--motion` 或 `--project`。
- **迭代**　`export recipe.json model.blend --iterate` 先尝试原目标名，被占用就依次尝试 `model-v002.blend`、`model-v003.blend`。以回执 `project` 为准。输入工程不能同时指定为输出。

- **选入口**　放样的 `--sample` 返回 `sample_id`，它是库样件的文件路径，可直接作为 `export` 的第一个参数。不要将这个路径或其目录名传给 `project`。后者用于动作样件的 14 位编号，保留逐档回读流程。
- **保留内容**　直接保存 Blender 数据块，不提取顶点重建网格，不应用修改器，不重设比例或改写原始文件。默认同名冲突、非预期扩展名、指向链接的输入或目标、空网格场景、链接库和未打包的外部资源均会阻止导出。工程目录所在文件系统需支持硬链接，以原子方式发布新文件，避免覆盖并发写入。
- **交付回执**　成功时 `verified` 为 true，`project` 是新工程路径。用 `source_sha256` 和 `sha256` 核对输入和交付文件。`worker_starts` 只统计放样后台的启动次数，`cold_processes` 单列两个冷开进程。无需另装 Blender 侧栏。
- **复查范围**　`readback` 包含对象、网格、材质、UV 层、骨架、形态键、修改器及内嵌放样配方的数量或摘要。对比对象名称、父级、世界变换、自定义属性、网格索引与属性、顶点组权重、形态键坐标、UV 数据、骨骼静置关系、材质节点连接与输入默认值，以及当前场景当前视图层当前帧的求值网格。动态驱动、材质着色效果、仿真缓存和全部动画帧仍需专项复验。
- **单位与边界**　`bounds_mm` 和 `dimensions_mm` 取当前视图层网格求值后的世界轴包围盒。坐标应用对象世界矩阵，再乘场景的 `scale_length × 1000`。未指定物理单位时，这个换算只代表场景比例约定。尺寸对照与拓扑验收另用 `inspect --delivery`。另存一致不等于设计尺寸合格。
- **失败处理**　放样返回待复核提示时返回 2。输入错误、外部依赖、冷开失败或摘要不一致时返回 1，均不发布目标。已有放样缓存和源工程保留。

## 有意嵌接的部件

连接销伸入底板时，在组合配方顶层用 `allowed_intersections` 逐对登记。以下是可直接保存为 `joint.json` 的示例。底板和销保留独立网格。

```json
{
  "model_parts": [
    {"display_name":"Plate","model_shape":{"cross_sections":[[0,20,20],[10,20,20]],"ring_points":12,"segments":2,"capped":true}},
    {"display_name":"Pin","model_shape":{"cross_sections":[[7,8,8],[19,8,8]],"ring_points":12,"segments":2,"capped":true}}
  ],
  "allowed_intersections": [
    {"a":"Plate","b":"Pin","max_intersections":40}
  ]
}
```

```sh
./studio/cli loft joint.json --validate --next
./studio/cli export joint.json joint.blend --verify
./studio/cli inspect --delivery joint.blend --list
```

- `a`、`b` 必须精确匹配两个不同的 `display_name`。同一对只能声明一次，反向也算重复。若销还要嵌入顶盖，单独声明销与顶盖。底板与顶盖仍按默认规则检查。
- `max_intersections` 是允许的求值三角面交叉对数上限。省略时允许该对任意数量的交叉。拓扑密度会影响计数，改分段后要重新检查。交叉计数无法确认嵌入深度、连接强度或整体内含。
- 先用 `--validate` 做实际求值。仅离线生成时 `intersections_checked=false`。在 `between_parts` 查看 `crossing_pairs`、首对交叉位置、`intersection_rule` 和 `intersection_status`。状态 `clear` 表示未检出交叉，`allowed` 表示声明范围内的交叉，`exceeded` 表示超出上限。未声明的交叉、超限、自交及其他原有告警继续拦截 JSON 配方导出。
- 声明用于当前静态组合放样，随样件记录和导出场景的 `morpheion_allowed_intersections` 属性保留。独立交付验收仍按实际 Blender 对象名及独立规格检查。请先用 `--list` 核对名称，放样样件的对象名可能带有前缀。运动、其他场景及已有 `.blend` 的另存不自动应用这些声明。

运行 `cd studio && python3 -B -m unittest -q standalone_export_test` 检查放样配方、普通工程、带权重和形态键的毫米制试件、物理尺寸、文件冲突、无效工程及外部资源拒绝。需使用带 NumPy 的 Python 3.11+ 和 Blender 4.5。
