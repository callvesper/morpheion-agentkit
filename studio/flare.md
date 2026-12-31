# 轴向扩口 · 5.11.17

把已经随动作求值的单管或开片改成喇叭口、钟形罩或斜口。原网格的点序、缝合、裁片引导和动作保留。每件有一条独立的逐点位移轨。同批的各件一起试算、装入和撤回。

## 使用

```sh
./cli help flare
./cli flare --example --project
./cli test flare
./cli verify flare
./cli verify flare --desktop
./cli flare --trial source-panel.blend flare.json
./cli flare --trial source-panel.blend flare.json --save new-panel.blend
```

示例含一件缝合厚管、一件开放薄片、两颗屈曲导向灯珠与中轴。装入后转到不同帧，观察朝向灯珠的一侧如何让出空间。另存使用新路径，在新进程重开、复测并在内存中撤回。

在 Blender 的「扩口」侧栏选表试算。改扩径倍数会清空批次。装入后，选同批任一件即可复测、定位最大位移或撤回整批。未给表时，选择左右边已经缝合的单管，按首末行中心自动定轴，首行起点给出正向。可调扩径、扩长和根部保留比例。自动模式只检查该管自身，运动件逐整帧采样。对偏口、开片、邻件或需要更密采样的工程请用表。

## 输入

```json
{
  "model_objects": "衣件 · 左风罩",
  "model_recipe": {
    "display_name": "斜口试件",
    "model_group": [{
      "model_target": "衣件 · 左风罩",
      "axis_origin_mm": [122, 0, 63], "model_axial": [0, 0, -1], "model_forward": [0, -1, 0],
      "mirror_direction": 1, "flare_length_mm": [23, 138], "extension_mm": 19, "diameter_increase_mm": 21,
      "lateral_offset_mm": [6, 4], "back_margin_deg": [22, 67], "inset": [25, 61, 0.22],
      "fold_shape": {"wave_count": 6, "start_phase_deg": 15, "deflection_deg": 32, "oscillation_mm": 2.3},
      "model_clearance": {"direction_deg": -25, "half_angle_deg": [11, 42], "under_release_ratio": 0.28,
              "release_length_mm": [60, 103], "tip_expansion_ratio": 0.72},
      "flexion": {"guide_part": "随动灯珠甲", "bend_mm": 157, "flexion_deg": [23, 85], "half_angle_deg": [27, 98]}
    }],
    "time_range": [[1, 17, 2], [6, 10, 4]], "model_neighbors": ["中轴", "衣件 · 右风罩"],
    "displacement_limit_mm": 54, "principal_stretch_range": [0.5, 2.9], "fit_tolerance_mm": 0.22, "key_tolerance_mm": 0.05
  }
}
```

- 时段逐行给出起帧、止帧和每帧采样数，重叠去重。运动件与屈曲件要覆盖工程首尾。轴原点和方向取首个采样时刻的世界坐标。轴向朝开口，正向与轴向垂直。正向叉乘轴向再乘镜向得到侧向。镜向可取 1 或 −1。
- 尺度用毫米，扩径指半径增量。扩口段起点之前、固定点与后侧保留角以内的原始点号在全段锁定。起止之间按五次平滑函数递增，到终点放足。侧偏分别给扩长、扩径的侧向增量。留背度控制负正向的保留半角和过渡终点，内收控制负侧向的两个半角与缩减比例。褶形围轴循环。
- 让位以指定方向为中心，在两个半角之间平滑过渡。中心区按少放比例扣减轴向放量，径向放量从渐放段起点逐步增至末端比例。屈曲用转折点到导向网格顶点均值的向量与主轴夹角，收起弯曲一侧。实际关节中心需由外部指定。导向件也列入碰撞检查。
- 每帧用全部内面点拟合首帧到当前帧的刚体变换。拟合容差限制该变换与真实内面的最大点差。厚件按新内面法向恢复厚度，保护区沿用原内外层。口沿倍数取末行折线的新旧长度比。主伸缩比较同一姿势裁片改裁前后的内面三角形，不能解释为布料的弹性应变。
- 只接受本地、变换已应用的单张造型台裁片，可保留有效的同移组。上层存在时，直接撤下层会被拦截。手改原件、轨迹、引导或共享关系会保留现场。更换导向、邻件或动作后需复测和重算。装入的是采样后的线性位移轨，修改驱动不会自动重算。
- 逐时刻查原生回读、保护点、翻面、自身严格相穿、同批件及指定邻件间的三角面候选相交。未查未列出的邻件、任意时刻、完全包埋或连续布料物理。强屈曲、宽褶或挤压下应加密采样并看全装多视。
