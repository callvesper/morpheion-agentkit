# 附骨联动

当挡片、悬挂件或其他独立根骨跟主动作挤在一起时，可以给它们错开响应、改变幅度或限制单步位移。本工具使用一份明确指定的骨架、一段原生动作和一个逐帧信号。先试算，再保留原动作并切换到联动副本。播放只使用 Blender 曲线。

## 从空场景试用

```sh
./cli plan response
./cli response --example --verbose
./cli response --example --project
./cli response response.json --verbose
./cli test response
./cli verify response
./cli verify response --desktop
```

第一条示例会返回一份可编辑的 JSON 路径和权重。复制后改参数，保留原缓存。`--project` 构建独立的风口挡片，有左片、右片和风标。仅用于 1 至 49 帧、24 fps、`FKO_左片` 与 `FKO_右片` 的试架。原生工程已经装入副本，可直接在插件中核对、到峰帧、撤回。撤回以后才重新试算。其他骨架可用命令行计算相同格式的表，安装在插件或 Python 接口中完成。

## Blender 侧栏

在物体模式按 N 打开「联动」。选中骨架，或在「指定骨架」明确指定当前视图层中的对象。可用选择器指定隐藏的骨架，无须改动可见性。

1. 打开响应表。可统一缩放角度和支点位移、追加延迟帧或乘以频率倍率。原文件保留。
2. 点「试算」。工具临时切到副本，核对其他通道并切回原动作。读峰值帧和单步增量。试算后改参数会清掉结果，外部改表和改键会在装入前复查。
3. 点「装入副本」。在时间轴查看，点「到峰帧」跳到响应值最大的帧。它只表示最大的控制响应，不能代替遮挡或碰撞检查。
4. 点「核对」「撤联动」可保留原来的时刻和小数帧，撤销整次装入。原动作和副本中任一动作被改键、锁定、静音、共享、增加标记或设置假用户时，自动撤回会拦截。想继续手改时请先保留独立工作副本。

## 响应表

下面的表以 8 个整数帧为例。单轴为右手旋转，毫米位置在骨架的静止空间中给出。

```json
{
  "display_name": "单挡片",
  "start_frame": 1,
  "frame_rate": 24,
  "signal": [0, 22, 50, 60, 35, 10, 0, 0],
  "model_response": [
    {
      "bone_name": "挡片",
      "pivot_mm": [25, 0, 120],
      "translation_mm": [0, 8, 0],
      "model_rotation": [[[0, 0, 1], 16]],
      "model_threshold": [5, 50],
      "frequency_hz": 4.2,
      "damping_ratio": 1,
      "delay_frames": 0.5,
      "end_frame": 2,
      "step_angle_limit_deg": 15,
      "step_displacement_limit_mm": 7
    }
  ]
}
```

- 信号可来自主动作角度、测距或外部控制值，每个整数帧一个值。所有响应骨使用同一时间表。先线性插值延迟，再将门限间的值用平滑三次函数映射到 0 至 1。门限可倒置。
- 频率为零或省略时直接跟随，省略阻尼比。启用弹簧时，频率为固有频率，阻尼比默认 1。按分段线性目标解二阶受迫振子，首帧与目标重合且速度为零。记录未限幅范围，输出限在 0 至 1 内。收尾选项要求延迟后的最后目标为零，在指定帧数内平滑收回。
- 旋转按列向量的矩阵约定依次右乘。各轴共用同一支点，每个角度乘当前权重，最后叠加支点平移。增量右乘到原静止至姿态的刚性变换。单步角限检查分轴转角绝对值之和，位移限检查新增支点位移。两者均不含主动作，也不代表远端最大位移。
- 输出按原时间表写成线性四元数与位置密键。原位移缺省时仅允许绕骨头纯转。空增量、原键缺失、非线性插值、跳向、超限或缩放不符都会拒绝。单骨可用多轴，表内同一骨只出现一次。

## 自动化

```python
from morpheion_core import response_scene
from morpheion_core.response import Response, tune

doc = tune(spec, gain=0.95, delay=0.5, speed=1.0)
weights = Response(doc).summary(detail=True)
trial = response_scene.evaluate(context, rig, doc)
result = response_scene.evaluate(
    context, rig, doc, install=True, expected=trial["试算校验"], validator=inspect_motion
)
response_scene.verify(context, rig)
response_scene.revoke(context, rig)
```

`inspect_motion(context, rig, response)` 是调用方可选的只读检查函数，可切帧、测网格并返回记录。返回 `False` 或抛出异常时恢复原动作、清掉临时副本。省略函数时只核验曲线和骨架表。插件直接使用这套接口，不常驻帧处理器。

## 复验和边界

断网独立试片使用 49 个整数帧和 48 个半帧。两块挡片的基础骨架含斜轴和滚转，半帧另从目标矩阵按四元数归一化插值，核对实际网格和风标保护。另在不同场景单位试验仅有四元数曲线的根骨。覆盖试算复原、过期拦截、故障恢复、冷开、手改保护与单撤。侧栏实测使用隔离显示器。

目前限本地单用户、单槽单层原生曲线。响应骨需独立、无父子、无约束、无缩放，局部位置、四元数旋转。动作不允许 NLA、驱动、时间重映射或曲线修饰器。复制成本与整段动作的曲线数和键数相关。签名包含动作身份、组、数值、手柄和插值等，不比较编辑器选区、颜色或布局。网格、蒙皮、其他对象、骨架外部变换和外部依赖的形变要在实际工程另查。密键之间依照原生插值，离散抽样不能证明连续无相交。
