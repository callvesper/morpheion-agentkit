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

脸型仅提供初值。头坯本身支持下方 29 项连续控制，另用 `--head-basis` 选择基底、`--crown-profile` 选择颅顶曲线。把 JSON 键的下划线换成短横线，加上 `--`。同一条命令中，数值选项与 `--params` 可以混用，同一键只写一次。已生成的裸坯可以用 `--reuse FILE` 沿用参数再改单项。先选定基底，再设置比例和添加五官。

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

## 从目标尺寸反求头坯

先在空目录试一种预设。`--fit-view` 会生成可离线打开的 HTML，包含正面、斜侧、侧面的轮廓和八项标尺。点表中任意一行看测量位置。编辑目标值并下载 `targets.json`，不需要参与拟合的行留空。页面仅重画标尺，改变网格需再运行 CLI。

```sh
./cli generate head --preset round --jaw-follow 1 --fit-view first.html
./cli generate head --preset round --jaw-follow 1 --fit targets.json --fit-view next.html --inspect head-blank --validate
```

也可用内联对象一次求解。下面的圆脸示例同时降低颅顶、缩短面部，回装复查后导出新工程。

```sh
./cli generate head --preset round --jaw-follow 1 --multiplier 2 --fit '{"chin_z":66,"crown_z":245}' --fit-view round.html --inspect head-blank --validate --export round.blend
```

各项单位均为毫米。`crown_z` 和 `chin_z` 是从世界原点起算的绝对 Z。较大的 `chin_z` 表示把颏底向上收。其余是截面全宽或全深。所有接点均从三角网格实测，颌宽和颏宽的测量位置随颏底移动。

| 目标 | 取样方法 | 可调整的生成参数 |
|---|---|---|
| `crown_z` | 最高点 | `model_crown`、`forehead_height` |
| `chin_z` | 正面中线附近的最低点，限 \|X\| < 12 且 Y < −54 | `face_height_scale`、`lower_face_height`、`chin_length_offset` |
| `face_width` | Z = 132，Y ≤ −30，左右 X 跨度 | `cheek_offset` |
| `jaw_width` | 从颏底到 Z = 132 的 60% 高度，Y ≤ −30 | `jaw_offset` |
| `chin_width` | 颏底上方 8，Y ≤ −42 | `chin_width_offset` |
| `skull_width` | Z = 205 的 X 跨度 | `skull_width` |
| `skull_depth` | Z = 175 的 Y 跨度 | `head_depth` |
| `neck_width` | Z = 32 的 X 跨度 | `neck_width_offset` |

- 预设和 `--reuse` 的裸坯参数只作初值。本次通过 `--params` 或直接选项指定的控制量固定不动。例中 `--jaw-follow 1` 将局部纵向位移沿颏下、颊侧和前颈逐渐分配。它保持相同的 X、Y 和拓扑。默认 0 保留旧轮廓。对数值过大的改动，仍以实际测量和曲面检查为准。
- 求解器按目标选取关联参数，利用上一次的实际变化更新响应矩阵。每个候选在所选密度重新生成，共用相同的三角连接。`--fit-steps` 限制追加试算次数，默认 6，可选 1 到 12。`head_fit.generator_calls` 含初始一次。高度达到目标但曲面未过时，若下脸和脸长均可调，剩余预算允许再试一次将局部压缩分摊到整体脸长，见 `redistribution`。
- `--fit-tolerance` 默认 0.25 mm，逐项检查。`head_fit.measured_mm` 是实际裸坯读数，`error_mm` 为实测减目标。开 `--inspect head-blank --validate` 时再从 Blender 实际求值三角面量一遍，见 `evaluated_mm` 和 `evaluated_error_mm`。超差或裸坯曲面未通过返回 2，不发布试算模型。已指定的标尺页可用于检查落差。
- 同时要求耳朵或五官时，先拟合裸坯，再加各层。裸坯尺寸不包含耳廓和鼻尖。带层的模型用 `--inspect head` 复核。沿用时请提供加层前的原生头坯。已调整过的头面可走 `sculpt --replace-base` 的同基底迁移流程。拟合不与 `--size`、`--try-params` 或按误差改变采样的方式混用。
- 颏部的 70、80、90 三个原始高度站位随变形移动。投影边不完整时，侧向射线可实测 Y = −24 的宽度交点。独立的自由轮廓仍需逐列覆盖，不能用颈部补缺列。侧颌测区上下缘分别跟随中脸和下颌，保留毫米探针跨度及原有限值。

旧版 `0.0.12` 的外接角色拟合入口和模板已经移出发行包。旧工程及其随附署名保留。原生入口只接受本工具生成参数和上述毫米目标，不能直接读取旧入口的像素标点、绑定或表情文件。

### 一次调用生成、复查和导出

在 DSH 的 `morpheion_agentkit_execute` 里直接提交下面的对象。文件名必须未占用。也可以继续传 `argv`，两种写法分开使用。

```json
{"action":"generate","type":"head","params":{"eyes":{"position":0.5},"mouth":{"width":1},"nose":{"position":0.3},"ears":{"preset":"elf","left":{"length":34}}},"inspect":"head","validate":true,"preview":"gray","export":"first.blend"}
```

把上一步成功返回的 `model_id` 填入下一次请求。已有五官时直接改量，首次在裸坯上加五官可给 `add_features:true`。

```json
{"model_id":"D_ID","adjust":{"eye_height":1,"mouth_width":2,"nose_position":0.5},"inspect":"head","validate":true,"preview":"gray","export":"second.blend"}
```

结构化请求默认返回摘要和 `full_result`。用 `summary:false` 读取常规回执，超长时仍会保存完整文件。预览看 `preview_sheet`，导出看 `model_results.project` 和 `verified`。形检失败时不继续输出。若编辑成功后输出失败，`edit_committed:true` 表示编辑已经生效，用 `resume_sculpt_id` 直接重试失败的输出，避免重复施加增量。

同一安装及工作区中，`sculpt`、`inspect`、`loft`、`generate head --reuse` 和 `export` 可使用 D 码、配方文件或生成及雕刻的成功回执。支持完整 DSH 外层 JSON 和有模型引用的摘要。保存独立配方请用 `sculpt D_ID --recipe`，把输出另存为 JSON。跨工作区或升级后请优先使用独立配方。失败回执、冲突标识和伪造缓存路径会被拒绝。

### 命令行组合

```sh
./cli generate head --features on --ear-preset elf --inspect head --validate --quick --gray --export head.blend
./cli sculpt D_ID --adjust '{"eyes":{"position":1},"mouth":{"width":2},"nose":{"projection":-0.5}}' --inspect head --validate --quick --gray --export tuned.blend
./cli export D_ID next.blend --verify
```

上面每一行都是一次调用。第二、三行请替换 D_ID。给 `--sample` 可保留样件路径，需要时再单独导出。组合快览用 `--preview-size 宽 高`，生成器原有 `--size 参数 轴 毫米` 用于尺寸反算。若想改变颅部或脸型初始值，用裸坯重新生成或同基底换坯。已有头面层不能重复加笔。

| 操作 | 数值含义 |
|---|---|
| 生成时的脸型、颅顶、耳型参数 | 覆盖初值，耳型预设可再次用单项或左右耳数值覆盖 |
| 雕刻时的比例、眼距、口宽与位置 | 在现有值上叠加，单位 mm。生成时的 lower_face_height 是底坯参数，雕刻时同名键是附加改量 |
| `--eye-position`、`--mouth-position`、`--nose-position` | 沿 Z 轴移动。眼和嘴仍可写 `--eye-height`、`--mouth-height` |
| `--nose-projection` | 鼻尖前突增量，旧名 `--nose-height` 仍可用 |
| 组内 strength、耳型数值、分组开关 | 直接设值。对眼鼻嘴或眉弓设置 strength 会统一该组各层强度 |

### 平滑的验收和退回

用 `sculpt D_ID --smooth below-lip 6 .35 --passes 4 --style stylized` 调整唇下。先测请求值。需要降档时每次从同一原件试算，轮次逐步减半至一轮，之后依次试单轮半强度和四分之一强度。通过初筛的候选仍需 Blender 回装。新增越线点或双尺度一致折痕、峰值增大、翻面、保护区移动和邻区退化等仍会拦截。所有档位失败则回到原件。

`smooth_status` 为 requested、reduced 或 rejected。`smooth_attempts` 记录各档轮次、强度、拒绝原因和可测的越线点。`smooth_effect` 分 improved、mixed 和 no_measured_gain。落点变顺且全窗未明显改善时看 mixed 和实际曲面。额外复验可用 `surface-scan` 的 `--reference` 比较同点序原件，分别看原有和新增超限点。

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

`--crown-follow`（JSON 键 `crown_follow`）控制颅宽和前后半径跟随高度变化的程度。当前曲线默认 0.6，可在 0 至 1 之间连续微调。降顶时系数越大，后枕和颞侧越向内收，额头前缘只轻微跟随。抬高时向外扩张会逐渐减缓。系数 0 关闭横向联动，纵向仍沿颅弧分布。系数是造型参数。单独控制最大宽度或后脑深度可配合 `--skull-width`、`--head-depth`，实际尺寸以回读为准。极端组合仍需复核颅顶拱高。

`head_blank.vault_outline` 从正侧和左右斜后 45° 追踪外轮廓，按弧长取样，能覆盖后枕接近垂直的部分。`half_span_mm` 的 5、10 对应总长 10、20 mm 的两段弦。每个视角的 `peak_deg`、`median_deg`、`at_mm` 分别给出峰值、中位数和峰值位置。两种跨度都出现局部集中时，`review_views_deg` 列出建议复查的视角。该提示保留造型选择。测不到外轮廓时，`missing_views_deg` 和 `failed` 会记录缺测。

### 旧配方与曲线版本

`--crown-profile current` 是新建默认值，使用从 `a1cd080` 起的颅顶曲线。横向联动和纵向分布分开控制。设 `--crown-follow 0` 只关闭横向联动，仍沿当前纵向曲线变形。精确重建 `854aca1` 头坯时用 `--crown-profile legacy`，旧曲线只沿 Z 调整，`crown_follow` 省略或给 0。底层参数 `crown_profile` 取 1 表示当前曲线、0 表示旧曲线。

```sh
./cli generate head --preset chibi --crown-profile legacy --multiplier 2 --inspect head-blank
./cli generate head --preset chibi --crown-profile current --multiplier 2 --inspect head-blank
```

两版的预设表相同。以下为两种曲线按同一预设重新生成时的裸坯对比，1 倍、2 倍密度下最大位移读数一致。两版的点序、连接和各预设最高点均一致。

| 预设 | 预设额高增量 mm | 最大顶点位移 mm |
|---|---:|---:|
| `oval`、`square` | 0 | 0 |
| `round` | 2 | 0.846 |
| `long`、`heart` | 3 | 1.246 |
| `chibi` | 6 | 2.383 |

保存的独立配方和工程不受预设更新影响。用 `--reuse FILE` 读取已知版本内置生成器的旧头坯配方时，按源摘要恢复对应曲线。`854aca1` 沿用旧曲线，`a1cd080` 和 `5261a2c` 沿用当前曲线及原联动值。普通头坯与 `cranium.cpp` 适配入口须各用原入口。兼容范围限头坯生成，后期耳廓、独立雕刻笔和外部脚本的结果需单独核对。

`3bc66cd` 与 `242855c` 的原生头坯可用 `--reuse` 继续编辑，沿用时 `jaw_follow` 补 0，保持既有控制点。仅对认可的头坯函数和对应颅面适配器迁移参数。

### 预查颅顶中央拱高

`head_blank.crown_arch` 与加五官后的 `head` 形检都沿 Z 测量 Y=8、−5 mm 两条横截线，从 X=−45 到 +45 mm，每条 65 点，拱高参考范围 14–22 mm。看 `readings_mm`、`bounds_mm`、`passed` 和 `missing`。裸坯阶段允许保留范围外的造型，`head_guidance` 会预告后续超差。截线缺测会使裸坯检查失败。加五官后按该范围验收，`--style stylized` 也保留这项检查。

例如 `--preset round --head-basis 1 --face-height-scale .68` 在 2 倍密度下得到 10.665 和 11.259 mm。保持脸长不变，增加 `--skull-arc .8` 后读数为 18.215 和 18.610 mm。先预查，再用同一组头坯参数复核默认五官。

```sh
./cli generate head --preset round --head-basis 1 --face-height-scale .68 --multiplier 2 --inspect head-blank
./cli generate head --preset round --head-basis 1 --face-height-scale .68 --skull-arc .8 --multiplier 2 --features on --inspect head --style stylized --validate
```

有可尝试的改量时，`generation_retry_argv` 给出重新生成的参数数组。它不会自动修改当前模型。已有自定义雕刻时先看建议所涵盖的范围，再对照原件复核笔触。

## 29 项连续控制

除倍率、权重和偏侧控制外，下表数字为局部毫米控制量。渐变影响的实际尺寸用截线复查。

| 部位 | JSON 键与范围 | 调整效果 |
|---|---|---|
| 轮廓 | `contour_blend` 0–1，`asymmetry` ±1.5 | 六预设使用 1。肖像基底联动颏侧、下颌到颈部以及颧颞过渡，颅面基底调节颏侧。旧源文件默认 0。偏侧独立调整 |
| 面部比例 | `face_width_scale` 0.88–1.12，`face_height_scale` 0.68–1.10 | 面宽及脸长倍率，常规倍率以 Z=164 为基准 |
| 三段高度 | `forehead_height` −10 至 12，`midface_height` ±7，`lower_face_height` ±10 | 正值加长，负值缩短。眉上、眉至鼻底、鼻底至颏底分段平滑过渡 |
| 头颅 | `skull_width` −10 至 12，`head_depth` ±12，`model_crown` ±10 | 颅宽、后枕深度和颅顶高度 |
| 下颌联动 | `jaw_follow` 0–1，默认 0 | 缩放脸高、下脸或颏长时，在颏下、颊侧与前颈分配纵向位移 |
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
- `--reuse` 沿用旧参数，不与预设混用。除上列明确兼容的内置版本外，要求同一源码摘要。改大形并随形迁移已有雕刻用同基底 `--replace-base`。保存的独立配方和工程不会被新版本自动改写。D 码与工作区和算法版本绑定，跨版重新读取独立配方或生成底坯。
