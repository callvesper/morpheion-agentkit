# 参数化头坯

在 `studio` 目录运行以下命令。函数生成需要可用的 Linux C++ 隔离环境。每次从随包曲面和明确输入生成，单位 mm，Z 向上，−Y 朝前。

```sh
./cli generate head --list
./cli generate head --preset oval --multiplier 2 --inspect head-blank --validate
./cli generate head --preset chibi --params '{"midface_height":-2,"lower_face_height":-4}' --multiplier 2 --verbose
```

取成功结果中的 `function_generation.recipe_file` 替换下文的 `FILE`。DSH 中也可将生成回执存为工作目录内的 JSON 文件，再把它传给下一步。

```sh
./cli inspect FILE head-blank --validate
./cli sculpt FILE head --inspect head --validate
```

取第二步的 `sculpt_id` 继续编辑。检查保存后的实际曲面时，使用 `loft D_ID --sample` 返回的 `sample_id` 和 `inspect --delivery SAMPLE.blend --list` 返回的网格名。

```sh
./cli views SAMPLE.blend --quick --gray --angles '[[0,0],[-40,0],[-90,0],[40,-18]]' --output views-01
./cli surface-scan SAMPLE.blend --object '试样 · 头坯' --maps whole-01
./cli surface-scan SAMPLE.blend --object '试样 · 头坯' --view -Y --roi-box -57 -105 72 57 -40 164 --maps face-01
```

## 基底和初始值

`generate head` 默认使用肖像基底的 `oval`。[六个预设](samples/head-presets.json) 提供可独立替换的初值。圆脸 `round`、长脸 `long`、方脸 `square`、心形脸 `heart`、Q 版 `chibi` 使用相同的曲面求值和测量流程。Q 版调整头颅与脸的比例，五官仍由后续雕刻层决定。每个预设都可以用 `--params` 内联对象或 JSON 文件覆盖指定值。用 `--verbose` 查当前值、函数默认值、下限和上限。

`head_basis` 取 0 为肖像控制环，1 为颅面控制曲线。两者共用 [生成函数](samples/head.cpp) 和比例控制。单独用 `--params '{"head_basis":1}'` 保持旧颅面的中性初值。需要带默认五官的颅面起点，可用 `--params '{"head_basis":1,"skull_arc":0.8,"face_width_support":3}'`，再接 `sculpt FILE head`。不同基底的点序含义有别，跨基底时重新放置笔触。旧的 `samples/cranium.cpp` 只负责选择颅面基底，生成器在计算源码摘要前展开内置源码。旧 `samples/head.cpp` 仍支持独立浮雕和试验。

## 27 项连续控制

除倍率、权重和偏侧控制外，下表数字为局部毫米控制量。渐变影响的实际尺寸用截线复查。

| 部位 | JSON 键与范围 | 调整效果 |
|---|---|---|
| 轮廓 | `contour_blend` 0–1，`asymmetry` ±1.5 | 六预设使用 1。肖像基底联动颏侧、下颌到颈部以及颧颞过渡，颅面基底调节颏侧。旧源文件默认 0。偏侧独立调整 |
| 面部比例 | `face_width_scale` 0.88–1.12，`face_height_scale` 0.90–1.10 | 面宽及眉下脸长倍率，眉线基准 Z=164 |
| 三段高度 | `forehead_height` −10 至 12，`midface_height` ±7，`lower_face_height` ±10 | 正值加长，负值缩短。眉上、眉至鼻底、鼻底至颏底分段平滑过渡 |
| 头颅 | `skull_width` −10 至 12，`head_depth` ±12，`model_crown` ±10 | 颅宽、后枕深度和颅顶高度 |
| 颞额 | `skull_arc` 与 `temple_arc` 0–1，`forehead_slope` ±6 | 颅弧、颞弧和额部后倾控制 |
| 颧颊 | `cheekbone_widening` −2 至 9，`lower_cheek_widening` 0–16，`cheek_offset` ±6 | 颧弓、下颊增宽和颧颊横向支撑。颅面基底的前两项以 3 和 7.8 为中性值 |
| 面中 | `face_width_support` −3 至 9，`midface_support` ±5，`cheek_turn` ±5 | 颌至颞侧的横向支撑、面中前后量、颊面转向 |
| 下颌 | `jaw_width_factor` 0.90–1.09，`jaw_offset` ±5，`lower_cheek_taper` ±3 | 下颌倍率、颌角局部宽度和低位下颊收放。收放正值增宽，可与下颊增宽并用 |
| 下巴 | `chin_length_offset`、`chin_width_offset`、`chin_forward` 各 ±4，`chin_arc` 0–4.5 | 颏长、颏宽、前突和颏底弧度 |
| 颈部 | `neck_width_offset` ±4 | 颈宽 |

总的纵向调节需满足 `abs(102*(face_height_scale-1)+midface_height+lower_face_height+chin_length_offset) <= 15`。单项在范围内仍可能出现组合问题。内置五官的纵向落点和检查窗随脸长、面中和下脸高度移动。自定义笔保留作者坐标。后续 `sculpt --lower-face-height` 是追加量，避免把已写入配方的缩短量再次输入。

## 复验与沿用

- `head-blank` 仅测未雕刻的头坯。两侧共 48 条 65 点截线同时查弦凹与外拱，轴向弦凹上限 0.10 mm。另在正负 40° 测双侧颏部八向约 12 mm 弦的法向凹深，筛查上限 0.45 mm。两种长度和投影口径不同。斜向检测单列因掠射或跨面排除的样本。颏底按 3 mm 切线检查，侧颌沿用接续、切线、曲率的双尺度连续跳变规则。查 `head_blank.failed`、`missing_lines`、`oblique_chin` 和 `jaw_single_line_exceedances`。检查不覆盖整个颅面，需辅以全件扫描和同机位对照。
- 生成时加 `--inspect head-blank` 可直接筛查，并用 `--try-params` 给 1–12 组覆盖项，按顺序选择第一个合格的裸坯。全未通过则返回 2，不发布失败配方。`--validate` 复核所选曲面的 Blender 求值结果。
- `sculpt FILE head --inspect head` 加入五官与双耳后再做头面检查。唇下自然转折和颏底缺测窗需单独读。形检合格不代表角色造型通过。
- `--reuse` 要求同一源码摘要，沿用旧参数，不与预设混用。改大形并随形迁移已有雕刻用同基底 `--replace-base`。保存的独立配方和工程不会被新版本自动改写。D 码与工作区和算法版本绑定，跨版重新读取独立配方或生成底坯。
