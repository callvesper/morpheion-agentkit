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

`generate head` 默认使用肖像基底的 `oval`。[六个预设](samples/head-presets.json) 提供可独立替换的初值。圆脸 `round`、长脸 `long`、方脸 `square`、心形脸 `heart`、Q 版 `chibi` 使用相同的曲面求值和测量流程。Q 版调整头颅与脸的比例，五官由可单独开关的雕刻层决定。每个预设都可以用 `--params` 内联对象或 JSON 文件覆盖指定值。用 `--verbose` 查当前值、函数默认值、下限和上限。

`head_basis` 取 0 为肖像控制环，1 为颅面控制曲线。两者共用 [生成函数](samples/head.cpp) 和比例控制。单独用 `--params '{"head_basis":1}'` 保持旧颅面的中性初值。需要带默认五官的颅面起点，可用 `--params '{"head_basis":1,"skull_arc":0.8,"face_width_support":3}'`，再接 `sculpt FILE head`。不同基底的点序含义有别，跨基底时重新放置笔触。旧的 `samples/cranium.cpp` 只负责选择颅面基底，生成器在计算源码摘要前展开内置源码。旧 `samples/head.cpp` 仍支持独立浮雕和试验。

## 直接输入和微调

脸型仅提供初值。头坯本身支持下方 28 项连续控制和 `--head-basis`。把 JSON 键的下划线换成短横线，加上 `--`。同一条命令中，数值选项与 `--params` 可以混用，同一键只写一次。已生成的裸坯可以用 `--reuse FILE` 沿用参数再改单项。先选定基底，再设置比例和添加五官。

```sh
./cli generate head --preset round --face-height-scale .72 --chin-width-offset 1 --multiplier 2 --inspect head-blank --validate
./cli generate head --reuse FILE --chin-width-offset .8 --inspect head-blank --validate
```

下面是独立输入的短圆脸示例。第一步取回执里的 `function_generation.recipe_file` 替换第二步的 `FILE`。第三步用第二步的 `sculpt_id` 替换 `D_ID`。五官较浅时选用风格化检查。

```sh
./cli generate head --head-basis 1 --skull-arc .8 --face-width-support 4.5 --face-width-scale 1.08 --face-height-scale .72 --midface-height -3 --chin-width-offset .6 --neck-width-offset -1 --multiplier 2 --inspect head-blank --validate
./cli sculpt FILE head --strength 鼻尖 .25 --strength 鼻梁 .18 --strength 鼻翼 .22 --strength 眉弓 .55 --strength 颧颊 .45 --eye-gap 6 --eye-width 4 --eye-tip -1.4 --mouth-width 1 --mouth-corner .8 --style stylized --validate
./cli sculpt D_ID --lower-face-height -2 --chin-width 1 --chin-length -.5 --style stylized --validate
```

建议在生成阶段用 `--face-height-scale` 做整体缩短，再用 `--midface-height`、`--lower-face-height` 和 `--chin-length-offset` 微调。脸长倍率低于 0.90 时，额外缩短以 Z=104 为中心分摊到眉眼和下巴，颌底随动。二次雕刻时的 `--lower-face-height` 是追加量，`--chin-length` 改动已有下巴。检查组和内置笔跟随新的眼、鼻、口、颏位置。自定义笔保留作者坐标。短脸建议用 2 倍密度复核上睑和耳前接区。短脸用肖像基底时，取样前按固定 UV 跨度混合相邻控制环，减轻缩短后聚在一起的浅带。用颅面基底时，随压缩减弱颏尖笔压，保留独立的下唇支撑。

## 五官和耳廓

`generate head` 默认只出裸坯。只给耳型时仅接入双耳。指定五官参数或开关时会加入头面雕刻层，默认带耳。先看耳根和轮廓可只加耳，想检查眼睛下方的底面可单独关闭眼部。以下各行可独立运行。

```sh
./cli generate head --list-ears
./cli generate head --ear-preset elf --ear-length 36 --ear-left '{"ear_elevation":30}'
./cli generate head --features on --eyes off --brows on --mouth on --nose on --ears off
./cli generate head --params '{"features":true,"eyes":false,"eye_height":1,"nose_position":-0.5,"ear_preset":"horizontal"}'
```

`--features` 控制眼、眉、鼻、嘴四组，单项 `on` 或 `off` 可分别覆盖。关闭四组仍保留头面层的颧颊和下巴。眼部包含眼窝、眼球面与上下睑，眉弓单独控制。开关保留笔触和强度，恢复后继续生效。`--ears` 独立控制双耳。头面浮雕只用于塑造表面，独立眼球、眼睑开口和口腔仍需另建。

`--eye-height` 沿 Z 移动眼部，眉弓不动。`--nose-position` 沿 Z 移动鼻梁、鼻尖和鼻翼。两者均为毫米增量，正值向上，分别累计至 ±4 mm。调整鼻尖前突用 `sculpt` 的 `--nose-height`。目标落点已锁定时先用 `--release 名称`，护片冲突时先撤回护片。缩短面部后检查鼻唇和唇颏间距。

带头面层的生成配方可直接用 `sculpt FILE --list` 取得 `sculpt_id`，查看 `feature_groups`、`ears_enabled` 和左右两侧的 `ear_parameters`。如果配方只有头坯或双耳，先用 `sculpt FILE head` 加入头面层再改五官。已有雕刻码时用 `sculpt D_ID` 接同名选项。每次用最新的成功回执替换 `D_ID`。下例接上面关闭眼部和耳廓的配方，先恢复眼和耳，再指定左右耳型，最后让右耳重新跟随共同设置。

```sh
./cli sculpt D_ID --eyes on --eye-height 1 --nose-position -.5 --ears on
./cli sculpt D_ID --ear-preset elf --ear-right '{"ear_preset":"airplane","ear_bend":1}'
./cli sculpt D_ID --ear-right '{}' --list
```

### 耳型和轮廓

用 `generate head --list-ears` 或 `sculpt --list-ears` 单独查目录，`ear_limits` 各行为默认值、下限、上限。`--ear-preset` 可选 `normal` 原耳、`elf` 精灵耳、`horizontal` 横展耳、`airplane` 飞机耳。先选预设再改数值。新预设清除同级原有的耳型数值、自定义轮廓和下级覆盖。单侧传空对象 `{}` 清除该侧覆盖。左右按模型坐标区分，`--ear-left` 为 +X，`--ear-right` 为 −X。

| 选项 | 范围 | 作用 |
|---|---|---|
| `--ear-length` | 0–50 mm | 末端延伸向量的长度。原耳为 0，测量最终耳长还需计入原轮廓 |
| `--ear-sharpness` | 1.5–3 | 延伸权重的指数。数值越大，拉伸越集中在末端 |
| `--ear-width` | 0.7–1.25 | 远端相对耳中心的上下宽度倍率，向根部渐退 |
| `--ear-bend` | ±4 mm | 在延伸段中部增加竖向弯曲，正值向上，两端归零 |
| `--ear-spread` | 50–100° | 选择参与延伸的轮缘区域。耳平面内从上向后量，90° 取后缘，小于 90° 偏上，大于 90° 偏下 |
| `--ear-elevation` | −25 至 45° | 延伸向量相对水平面的仰角，正值向上 |
| `--ear-sweep` | 0–35° | 延伸向量的水平投影从头侧向后偏转的角度，0° 指向外侧 |
| `--ear-rim`、`--ear-bowl`、`--ear-lobe` | 各 0.7–1.25 | 分别乘在原耳轮、耳甲凹面和耳垂的起伏强度上 |

仰角和后偏角在延长量大于 0 时才会移动耳尖。横展角选择拉伸区域，后偏角决定向哪里拉。调整上述耳型时保留耳根焊接环和材料点序。启停耳廓或改变整体耳高可能改变点号，依赖旧点号的笔触需先撤回。

`--ear-params`、`--ear-left` 和 `--ear-right` 接受 JSON 对象或文件，键名用下划线。`--ear-outline file.json` 直接读取 20 对局部坐标组成的数组。从 `--list-ears` 的原轮廓开始，保持后缘起点和逆时针顺序，每点为 `[后向毫米, 上向毫米]`。每个坐标可在原值 ±5 mm 内调整。用 `ear_left` 或 `ear_right` 内的 `ear_outline` 数组可只改一侧。控制点经平滑插值形成自由缘，自交、退化、折返或越界会被拒绝。

```sh
./cli generate head --ear-params '{"ear_preset":"horizontal","ear_width":0.9,"ear_left":{"ear_sweep":15}}'
./cli sculpt D_ID --ear-outline file.json --validate
```

用 `inspect D_ID ear --validate` 核对双侧耳廓。`ear_surface` 的 `left` 和 `right` 分别给出耳根缝环边数、接区转角、耳背最小横向间隙 `gap_x_mm` 与最小轮缘厚度 `rim_thickness_mm`。先看 `missing` 和 `failed`。`free_ear_turn_deg` 单列耳廓自由段相邻三角面的最大转角，方便发现尖端挤折。该值受密度影响，按相同倍率对照。异形耳伸出常规截线窗时，`replaced` 列出改用材料点校验的项目。复验时对照正面、左右斜视和侧面。高仰角、窄耳尖或大幅弯曲组合还要查实际网格的穿插和翻面。

## 颅顶与后枕联动

```sh
./cli generate head --model-crown -10 --forehead-height -10 --crown-follow .6 --multiplier 2 --inspect head-blank --validate
```

`--model-crown` 改动较高处的颅顶，`--forehead-height` 从更靠下的额部开始起效。两项相加决定顶点的高度变化。例中共降低 20 mm。两项保持 0 时，联动系数不改变形体。

`--crown-follow`（JSON 键 `crown_follow`）控制颅宽和前后半径跟随高度变化的程度。默认 0.6，可在 0 至 1 之间连续微调。降顶时系数越大，后枕和颞侧越向内收，额头前缘只轻微跟随。抬高时向外扩张会逐渐减缓。系数 0 关闭横向联动，纵向仍沿颅弧分布。系数是造型参数。单独控制最大宽度或后脑深度可配合 `--skull-width`、`--head-depth`，实际尺寸以回读为准。极端组合仍需复核颅顶拱高。

`head_blank.vault_outline` 从正侧和左右斜后 45° 追踪外轮廓，按弧长取样，能覆盖后枕接近垂直的部分。`half_span_mm` 的 5、10 对应总长 10、20 mm 的两段弦。每个视角的 `peak_deg`、`median_deg`、`at_mm` 分别给出峰值、中位数和峰值位置。两种跨度都出现局部集中时，`review_views_deg` 列出建议复查的视角。该提示保留造型选择。测不到外轮廓时，`missing_views_deg` 和 `failed` 会记录缺测。

## 28 项连续控制

除倍率、权重和偏侧控制外，下表数字为局部毫米控制量。渐变影响的实际尺寸用截线复查。

| 部位 | JSON 键与范围 | 调整效果 |
|---|---|---|
| 轮廓 | `contour_blend` 0–1，`asymmetry` ±1.5 | 六预设使用 1。肖像基底联动颏侧、下颌到颈部以及颧颞过渡，颅面基底调节颏侧。旧源文件默认 0。偏侧独立调整 |
| 面部比例 | `face_width_scale` 0.88–1.12，`face_height_scale` 0.68–1.10 | 面宽及脸长倍率，常规倍率以 Z=164 为基准 |
| 三段高度 | `forehead_height` −10 至 12，`midface_height` ±7，`lower_face_height` ±10 | 正值加长，负值缩短。眉上、眉至鼻底、鼻底至颏底分段平滑过渡 |
| 头颅 | `skull_width` −10 至 12，`head_depth` ±12，`model_crown` ±10 | 颅宽、后枕深度和颅顶高度 |
| 颅顶联动 | `crown_follow` 0–1，默认 0.6 | 颅顶或额高变化时的横向跟随系数 |
| 颞额 | `skull_arc` 与 `temple_arc` 0–1，`forehead_slope` ±6 | 颅弧、颞弧和额部后倾控制 |
| 颧颊 | `cheekbone_widening` −2 至 9，`lower_cheek_widening` 0–16，`cheek_offset` ±6 | 颧弓、下颊增宽和颧颊横向支撑。颅面基底的前两项以 3 和 7.8 为中性值 |
| 面中 | `face_width_support` −3 至 9，`midface_support` ±5，`cheek_turn` ±5 | 颌至颞侧的横向支撑、面中前后量、颊面转向 |
| 下颌 | `jaw_width_factor` 0.90–1.09，`jaw_offset` ±5，`lower_cheek_taper` ±3 | 下颌倍率、颌角局部宽度和低位下颊收放。收放正值增宽，可与下颊增宽并用 |
| 下巴 | `chin_length_offset`、`chin_width_offset`、`chin_forward` 各 ±4，`chin_arc` 0–4.5 | 颏长、颏宽、前突和颏底弧度 |
| 颈部 | `neck_width_offset` ±4 | 颈宽 |

设 `s = face_height_scale`，局部高度 `d = midface_height + lower_face_height + chin_length_offset`。局部合计在 ±15 mm 内，预计颏底高差 `102*(s-1) + 60*max(0, 0.90-s) + d` 在 −28 至 15 mm 内。组合还需实测。过度挤压鼻唇、唇颏空间，笔触侵入颈部保护区或出现翻面时仍会拦截。风格化检查只调整鼻尖、鼻梁和颏唇过渡的造型下限。

## 复验与沿用

- `head-blank` 仅测未雕刻的头坯。两侧共 48 条 65 点截线同时查弦凹与外拱，轴向弦凹上限 0.10 mm。另在正负 40° 测双侧颏部八向约 12 mm 弦的法向凹深，筛查上限 0.45 mm。两种长度和投影口径不同。斜向检测单列因掠射或跨面排除的样本。颏底按 3 mm 切线检查，侧颌沿用接续、切线、曲率的双尺度连续跳变规则。查 `head_blank.failed`、`missing_lines`、`oblique_chin` 和 `jaw_single_line_exceedances`。检查不覆盖整个颅面，需辅以全件扫描和同机位对照。
- `chin_silhouette` 在左右 40° 轮廓分别量 12 和 20 mm 高度跨度的水平弦凹。两档筛查值依次为 0.10 和 0.15 mm。单档越线保留 `exceeded`，同侧两档越线或轮廓缺测会拦截。短脸前颊对角线两端随脸长走，斜向、侧向、轮廓弦长和转角间距维持物理单位。侧颌量尺平移量见 `jaw_shift_mm`。若上颌宽度截线在前区没有独立外轮廓，用 Y=−24 处双侧实际交点量边界，记录在 `clipped_widths_mm`。交点缺失或命中颈部仍报缺测。
- 生成时加 `--inspect head-blank` 可直接筛查，并用 `--try-params` 给 1–12 组覆盖项，按顺序选择第一个合格的裸坯。全未通过则返回 2，不发布失败配方。`--validate` 复核所选曲面的 Blender 求值结果。
- `sculpt FILE head --inspect head` 加入五官与双耳后再做头面检查。唇下自然转折和颏底缺测窗需单独读。形检合格不代表角色造型通过。
- `--reuse` 要求同一源码摘要，沿用旧参数，不与预设混用。改大形并随形迁移已有雕刻用同基底 `--replace-base`。保存的独立配方和工程不会被新版本自动改写。D 码与工作区和算法版本绑定，跨版重新读取独立配方或生成底坯。
