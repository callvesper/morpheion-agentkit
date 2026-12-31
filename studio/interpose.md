# 间帧补样

绝对形态键在两帧之间按直线求值。骨骼转动、缓入缓出、承载面鼓起时，附着件可能抄近路，端点安全仍会在中途相穿。先用[多件碰撞](contact.md)定位，再选随骨或随面，并复查相邻物件。多个彼此贴合的物件若只改一个，可能把问题移到相邻层。

## 独立复验

```sh
./cli plan interpose
./cli interpose --example --project
./cli test interpose
./cli verify interpose
./cli verify interpose --desktop
```

第二条会返回「原片」「工程」「补样表」和「回读记录」。两段摆动中，转板会撞上止销，托台会顶穿盖布。原片保留故障。修正工程带独立补量，可选转板或盖布查看、撤回整批。在每帧 16 次的 33 个时刻复查，原来有 16 个异常时刻，修后为零。另验 28 个保护点、整数帧一致、11 种手改或冲突拦截、第二件创建失败、试算复原、冷开和单撤。

## 处理已有工程

```sh
./cli interpose table.json --verbose
./cli interpose --trial panel.blend table.json
./cli interpose --trial panel.blend table.json --save work.blend
```

只列文件名时检查补样表。试算在独立 Blender 中求值和复原。带 `--save` 时将补量写入新文件，另起进程核对记录、验证撤回，然后保留带补量的工作副本。源文件与已有文件保持原样。只使用可信、本地、无需外部链接库或自动执行脚本的工程。材质贴图与缓存等外部文件不会自动打包。

```json
{
  "display_name": "双件补样",
  "resample": [
    {"model_objects":"转板", "model_load":"铰轴", "model_method":"随骨", "bone_name":"FKO_转轴",
     "time_range":[[1,3,8]], "tolerance_mm":0.18, "displacement_limit_mm":35},
    {"model_objects":"盖布", "model_load":"托台", "model_method":"随面", "protected_groups":"边排",
     "time_range":[[1,3,4]], "near_distance_mm":6, "far_distance_mm":22, "linked_layers":2,
     "face_distance_mm":0.5, "spread_radius_mm":14, "avoidance_limit_mm":2, "tolerance_mm":0.2, "displacement_limit_mm":9}
  ]
}
```

表内名称直接对应当前视图层的物体。需要代号时使用 `{"model_objects":{"model_code":"物体名"},"model_recipe":完整补样表}`，列出所有目标与承载。

- 每个时段给出起始和结束整数帧、每帧采样数（2、4、8 或 16）。支持多个窗口和局部加密。原时钟需要单调、线性且每个所查整数帧都有对应的绝对键。静止物体变换，无反射缩放、父级、修改器或驱动。目标是独立网格，承载可以带自己的动画。
- 「随骨」将两端形态放到指定骨骼的静止坐标，插值后用中间时刻的实际骨骼变换送回。要求刚性姿态，不能有缩放、切变或反射。
- 「随面」在两端平均表面找一次最近三角形，按同一组三角点号与重心权重传递偏离直线的部分。承载上的点序和面序必须稳定。近距内全量传递，过渡到远距时平滑降为零。「同移层数」用于按同样点序连续存放的厚度层。只按首层求位移，其他层跟随同号点。默认单层。保护组内正权重点不跟随，各层的保护点须一一对应。
- 「面距mm」大于零时启用[整面避让](cloth.md)，要求原位造型台裁片、正确的同移层数、承载面方向一致且外侧朝外。先处理中点，把局部修量平滑带到相邻采样，再检查每个指定内插时刻的实际三角面间距下界。保留全部内插样点。间距未决、超预算或超限都停止。
- 没有面距要求时按误差逐次保留偏差最大的内插样点，直到其余样点都在容差内。另以原生求值检查限移、面积、翻面、严格自穿和保护点。单键坐标写回的数值容差为 0.0015 mm。对所查整数帧直接比较安装前后求值数组，不用形态键内的原始坐标替代。

## 插件与撤回

物体模式在 N 面板打开「补样」。单件选目标网格、指定承载、时段和容差。批量选本地补样表。点「试算」，核对峰移和取样峰差后点「装入」。选择任一批次成员可核对、跳到峰值时刻、撤回整批。装入后另用碰撞面板检查邻近饰件、内外层和相关部件，并检查额外时刻。长段建议用命令行和明确的窗口，试算和装入都需要重新求值。

补量用几何节点叠加。逐点位移存在节点直接引用的本地辅助网格中，原绝对键与时间曲线保留。每个保留样点有独立的相对键，权重在左右邻样点或整数帧处为零。可在修改器中进入「逐点补量」节点查看或修改，改动后手动撤销或恢复原文件。不要在修改后依赖自动清除。核对检查原网格、原曲线、补量数据与节点，无法证明承载后来没有改动。改动作后应从干净原片重算。

## Python

```python
from morpheion_core import interpose_scene, contact_scene

def neighbors(context, objects, recipe):
    audit = contact_scene.native(context, check_meshes, contact_spec)
    return contact_scene.require(audit.inspect())

preview = interpose_scene.evaluate(context, objects, spec)
report = interpose_scene.evaluate(
    context, objects, spec, install=True, expected=preview["批次"], validator=neighbors
)
interpose_scene.verify(context, member)
interpose_scene.revoke(context, member)
```

`objects` 包含补样目标和承载，`check_meshes` 是另给的相邻网格。检查回调可读现场、切帧，返回 `False` 或抛出异常时清掉本批补量。检查范围限指定的取样时刻。工具不推断其他物件的接触约定，也不能保证任意未采时刻安全。
