# 整组同移

当便于贴合的参照件旁边还有垂片、铭牌、引导等随行件时，单独修正参照件会把穿插挪到旁边。整组同移按同一个刚性变换调整这些物件。它保留各件在当时的相对位置、长度和原有独立运动，不要求它们共享一套上游动画。

## 空场试片

```sh
./cli plan transfer
./cli cohort --example --project
./cli test cohort
./cli verify cohort
./cli verify cohort --desktop
```

转门试片包括绝对形态键、另有骨骼驱动的铭牌、隐藏引导和销座。每帧 16 次的 33 个时刻中，原片有 6 次撞销座。只调门和引导就有 22 次撞铭牌。把铭牌纳入同一轨迹后全部消失。复验在安装前后核对全部成员点之间的距离，保存副本，冷开后单独撤回。另测 0.025 度微转，直接传递完整矩阵，避免细小旋转在分拆与重组时丢失。

## 使用本地副本

```sh
./cli cohort track.json --verbose
./cli cohort --trial panel.blend track.json
./cli cohort --trial panel.blend track.json --save new-project.blend
```

试算用启用的本地 Blender、出厂启动和禁用自动执行。另存时在新进程核对数据和单撤后留下带同移的工作副本。只使用可信的本地工程，链接库、外部依赖和脚本不在复验范围。不会覆盖已有文件。

```json
{
  "display_name": "带铭牌转门",
  "model_group": [
    {
      "display_name": "折页组",
      "model_reference": ["转门"],
      "follow_row": ["铭牌", "引导轴"],
      "skeleton": "摆轴",
      "bone_name": "FKO_圆轴",
      "time_range": [[1, 3, 8]],
      "fit_tolerance_mm": 2.2,
      "angle_limit_deg": 10,
      "displacement_limit_mm": 20
    }
  ]
}
```

- 名称对应当前视图层对象。也可给 `{"model_objects":{"model_code":"物体名"},"model_recipe":完整同移表}`。至少一件参照，每组共 2 至 64 件。组间不重复使用成员，可共用承载骨架。
- 时段用起始和终止整数帧、每帧 2、4、8 或 16 次采样，允许局部加密。每个整数帧的新增变换必须是单位矩阵。成员需为原位的静止物体变换，允许局部形态、已有骨架与格架修改器。承载骨的增量必须刚性。参照点须同序且不共线。
- 对每个中间时刻，将参照网格两端的实际求值位置变到承载骨的静止空间，线性插值后用此刻骨姿送回。用全部参照点等权最小二乘拟合平移和正旋转。随行件不参与拟合。检查参照点残差、整体转角和所有成员的最大位移，超出预算不会装入。拟合残差衡量参照和目标的差距，原生峰差衡量实际回放和拟合变换的差距。
- 每组只有一份控制动作和一个共享节点组。控制轨作为节点数据保存，不额外挂到场景。原生关键帧插值在所给时段以外及所有整数帧保持零增量。装入后原骨架、引导或形态改变需要重算。核对入口保护原网格、形态与部分修改器属性及新增轨迹，不重新认证所有外部驱动和上游约束。

## Blender 侧栏

物体模式选择随行件，最后选择一个参照件。在「同移」面板指定骨架、骨名和时段。多参照、隐藏引导或多组装配用本地同移表。试算后可读参照残差和位移峰帧。装入时会重算，原试算输入有变则拦截。选任一成员可以核对、到峰帧、撤回整批。同一组里已有的冲突会保留。**手工装入后要在碰撞面板复查与外部的接触。** 下面的自动化示例演示怎样在装入时拦截，命令行另存和手工装入不默认假设接触关系。

```python
from morpheion_core import cohort_scene, contact_scene

def validate(context, objects, plan):
    audit = contact_scene.native(context, neighbors, policy)
    return contact_scene.require(audit.inspect())

trial = cohort_scene.evaluate(context, objects, spec)
proof = cohort_scene.evaluate(
    context, objects, spec, install=True, expected=trial["批次"], validator=validate
)
cohort_scene.verify(context, member)
cohort_scene.revoke(context, member)
```

`objects` 显式提供目标和骨架，`neighbors` 是所查网格和相邻部件，`policy` 指定[分段采样与装配条件](contact.md)。装入失败、校验函数返回 `False` 或抛出异常都会移除临时层。编辑保护触发时保留人工改动。逐点自适应修正、整面间隙和厚度层见[间帧补样](interpose.md)。不对未采时刻、不同拓扑或其他机位的观感作保证。
