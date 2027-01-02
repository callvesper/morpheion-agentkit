# 原画拟合与可编辑角色

在 Linux 上运行 `./cli help generate character`。本入口使用本仓库的头坯生成器、正交截面和独立眼口曲面。原图分析在本机运行，无需网络、模型权重或外部角色。需要造型台现有的 C++ 隔离运行环境、NumPy、g++ 和 Blender 4.5。读图另需系统 Python 3 在隔离模式下能导入 Pillow。

## 交付边界

这个入口交付可编辑素体初稿。先看位置、比例、拓扑、编辑和回退。神态、眉睫、发型、材质和成品相似度需要另立外观目标。保留独立的原画标注和未用于拟合的 45° 或背面，用 [独立投影验收](projection.md) 冷开最终工程复核。先保正面，再判断侧面深度取舍。

## 从图片起稿

先按 [角色起稿](README.md#从头开始做角色) 确认允许使用的输入。建议正侧同一表情、近正交，留少量透明或单色背景。正脸尽量用特写。全身参考选双足同高、手臂与躯干分开、贴体着装的单人 A 或 T 姿。身高按毫米输入，默认 1650。画面中没有已知标尺时，毫米尺寸依赖这一假设。

```sh
./cli generate character --style portrait --front front.png --side side.png \
  --body-front standing.png --body-side profile.png --height 1650 --output first --glb
./cli generate character --reuse first --params edits.json --output second --draft
./cli generate character --reuse second --output checked --glb
```

多视图可以重复传同一文件，分别用 `--roi`、`--side-roi`、`--body-roi`、`--body-side-roi` 给正脸、侧脸、正身、侧身划框。四个整数依次为左上角 X、Y、宽、高，单位为按 EXIF 摆正后的原图像素。输入支持单帧 PNG、JPEG、WebP，每张至多 32 MiB、2500 万像素，框内最小边 48 像素。分析时框内等比缩小到 1400 × 1600 以内。报告坐标相对分析框，通过 `source_size` 和 `analysis_size` 换算回原图，再加左上偏移。

- 正脸先定位成对色彩显著的红色或蓝色虹膜、唇线和颏底，同时满足位置与比例条件才采用这条路径。从眼部墨色带估算开口高度，原始带宽另记 eye_ink_height。用可见下颌约束裸坯，发顶到颅顶保留估计量，排除头发覆盖的宽度和深度。侧脸按有效画幅高度配准，取鼻尖到唇部的前后差估计鼻部强度。两幅头像须裁到相近的上下界。
- 普通轮廓按边界与局部明暗带估计眼位、口线和截面。正面缺测会保留初值并提示。没有头像时尝试从全身正面截取。复杂背景、偏转、彩妆、瞳孔遮挡、衣物外扩都会引入误差。要看 `reference.features_px`、`excluded`、`limited` 和实际三视图。
- 身体左右取平均。侧面给深度和截面中心，默认朝左，可传 `body.side_facing` 为 `right`。投影交并比按整个输入轮廓计算，头发也计入差异。缺少侧图的深度来自比例估计。身体使用焊接颈圈、简化手掌与足部。贴体色块取自躯干参考色，只有表面材质。分指、骨架、动作、发型、配饰与独立服装另做。
- 只做头用 `--front` 或直接 `--style anime`。无图全身加 `--body`。用 `--multiplier 2` 加密头部，求解和复验耗时随之增加。

## 从明确的像素标注拟合

当分割、虹膜颜色或五官识别不可靠时，在已有入口加 `--observations points.json`。只对单独传入的头像生效；原画仍在本地解码并核对裁框尺寸，但不再自动寻找前景和五官。未标的项目保留预设或由 `--params` 给定，**不是在自动识别上追加几个点**。不传该选项时走原有识别路径。全身站姿图仍按原规则识别。

```sh
./cli generate character --front face.png --observations points.json --output first --draft
./cli generate character --reuse first --params '{"pose":{"Smile":0.3}}' --output replay
```

以下是 400 × 500 裁框的格式示例。不要用独立验收的测站、参考线或留出视图填写。`--schema` 的 `observations` 给出最小示范结构。

```json
{
  "format": "morpheion/observations/1",
  "front": {
    "size_px": [400, 500], "center_x": 200, "crown_y": 30, "chin_y": 470,
    "eyes": [[104, 250, 164, 280], [236, 250, 296, 280]],
    "mouth": [176, 365, 224]
  }
}
```

- `size_px` 为按 EXIF 摆正后、尚未缩小的裁框宽高。坐标相对裁框左上角像素中心，从 0 起，向右、向下递增。正面必填中轴列、颅顶行、颏底行；按 `--head-mm` 或原生头坯高度定标。注册高度只用于定位和颏底求解，不能把可见宽度当成内部裁切量规。
- `eyes` 按画面从左到右给两只眼的 `[左,上,右,下]`；`mouth` 为 `[左,唇缝行,右]`。框和唇线计入两端像素，双眼用对称估计。可给鼻尖行 `nose_y`。至少提供一项五官或侧面标注。眼框不代表完整睑缘或瞳孔形状。
- 若另传 `--side`，同时提供顶层 `side`，如 `{"size_px":[400,500],"crown_y":30,"chin_y":470,"facing":"left","nose":[100,330],"lip":[120,365],"iris":[145,260]}`。方向表示鼻尖朝画面左或右。侧面单独定标，虹膜点可省略。观测摘要、尺度、原始读数和限幅见 `Measurements.json` 的 `reference`。
- 正侧颅顶到颏底均至少 30 px。两视角同时标鼻尖时，正面控制高度，侧面控制深度；换算到正面后有偏差则提示 `nose_y_mismatch`，超过 20 px 与头高 5% 中较大者时拒绝。没有正面眼框时，单凭侧面虹膜不反推眶深。

### 可撤回的正面轮廓带

在上述标注对象的顶层另加 `contour`，沿用[原网格截面修形](surface.md#从正面可见边界生成截面笔)。先确认标的是完整外轮廓还是局部轮廓。以下是 400 × 500 合成夹具、默认 `neutral` 带耳头面的**局部**示例，耳廓另计，耳根附近保留静止测站，只收下颊。不要把示例数字用于另一张脸：

```json
{"target":"face","bounds_y_px":[358,427],"rows_px":[[363,74.745,327.113],[374,81.899,319.926],[386,91.019,311.067],[400,102.975,299.095]],"limit_mm":2,"tolerance_mm":0.13}
```

`bounds_y_px` 锁定上下端；`rows_px` 按行号严格递增，每行 `[行号,左边界,右边界]`，是连续边界坐标，宽度用右减左。遮挡写 `null`。`limit_mm` 为原生头部毫米，默认且最多 3；`tolerance_mm` 默认 0.1，最多 0.5。可选 `pins` 为切眼口之前、已加鼻耳的原生底稿保护点号。

| `target` | 测量和修改的对象 |
|---|---|
| `outline`（省略时） | 完整外轮廓。带内须是独立单闭环；不自动忽略耳朵或颈部。旧例 `[330,417]` 会切到默认耳廓，不能当成带耳头面的单环示例。 |
| `front` | 显式标注的最前方闭环。要求整条带内与后环不连通且 Y 范围严格分离，例如颏与颈在合流前的一小段。若带内合流，需重新选带和测站。 |
| `face` | 只排除由原点号确认、在整带内与主体分离且投影分居外侧的自由耳廓环。焊接区留在头面上，双耳、耳根及相邻原多边面均锁定。若需移动这些点则拒绝。 |

局部目标缺少分离依据时不会回退到全幅。成功时 `contour_partial_target` 提醒复核；`assembled_peak_mm` 仅针对所选部位，`Measurements.json` 的 `contour.assembled[].outline_mm` 另列同站完整装配外界。局部命中不等于整脸命中。

拒绝时先查 `contour.sections.multiple` 的高度、环数、各环 X/Y 范围和 `guidance`，再查 `budget` 的约束侧、测站和最低位移下界。下界超过 `limit_mm` 时不启动试修。先复核标尺、中轴和边界归属；更换目标环须重新量取标注，不删耳、不放宽保护、不分笔绕过限移。即使下界在限移内，站间、保护或翻折检查仍可能拒绝。

先在未开眼口的头面上求解，再在装配后的中性网格按同站复切。沿全带检查原边界的面归属、站间外物侵入和绕序；眼口替换面只能位于轮廓内侧。轮廓缺测或超差时返回 2，不产生目标目录；输入非法或旧基底不匹配返回 1。修订记录跟随 `Character.json`，`Head.json` 仍是修订前的可复用底稿。`--reuse` 从原基底重放一次，并核对点序、面和坐标摘要。用 `--reuse first --drop-contour --output undone` 只移除这次轮廓修订；更换原图或改变基底前先撤回。保留原目录。

轮廓结果是拟合诊断，不是人工接受。`./cli test character` 用合成输入快检，`./cli verify character` 另验工程冷开、修订重放和独立投影的成功与拒收路径。实际交付仍按[独立投影验收](projection.md)执行。

## 从雕刻稿继续生成角色

`--base` 接受原生头坯的同版本 D 码或完整被动配方。例中 `8469` 仅对应**下列一倍采样、带耳圆脸**的右侧画面脸颊；其他头稿必须重新选点。取第一条返回的 `model_id` 替换 `D_HEAD`，第二条成功的 `sculpt_id` 替换 `D_EDIT`。失败时先查原因，不要使用失败回执。

```sh
./cli generate head --preset round --features on --strength 眉弓 0.7
./cli brush D_HEAD push 8469 16 0.25 --form
./cli review D_EDIT --region
./cli generate character --base D_EDIT --style anime --output smile \
  --params '{"eyes":{"iris_blue":1},"pose":{"Smile":0.6,"Mouth_Open":0.5}}'
./cli generate character --reuse smile --params '{"pose":{"Blink_L":0.5}}' --output blink --draft
```

- `sculpt_base.mode=sculpted`：已有头面层或已有耳状态，直接沿用切眼口前的完整形体，不再叠加风格鼻、颊、颏或第二对耳。`brush_then_features`：原生裸坯上仅有 UV 约束笔，保留原笔序后补鼻耳，不额外改变颊和颏。只接收同源、同采样的原生单件头坯及其头面层和约束笔，不能导入外部人脸网格。
- 角色要重新开眼口、加牙舌和表情，开孔内的原浮雕会被替换。`Head.json` 是切口前的底稿；`Blank.json` 是未雕刻函数面。`Measurements.json` 的 `sculpt_transfer` 记录切口与装配前后原顶点的保留数、移除数及保留点最大位移。眼窝内移或接身也可能改变保留点。`sculpt_base_eye_mouth_cut` 提醒核对眼口交界、眉唇层及动作。出现 `sculpt_form_review` 时，另查原笔 `review` 的 `review_reasons` 和 `material_form.witnesses`，尤其检查邻区新增的峰点；冷开成功不代表这些疑点已消失。
- 雕刻稿冻结大形、采样与鼻耳。可调眼、口、表情或接身体；不与 `--front`、`--fit`、改倍率或 `head/nose/ears` 重设合用。原生函数面、网格或复用缓存不匹配时拒绝，不退回裸坯。需要改大形时回到原雕刻流程另存版本，再用新 `--base`。
- D 码绑定安装和算法版本。升级或跨安装前，在原版本用 `./cli sculpt D_EDIT --recipe > edited-head.json` 导出完整配方（或保留已经导出的配方文件）；再用 `--base edited-head.json`。不要改写旧码、摘要或手工复制点号。

## 调参和复用

`--style neutral` 为常规初值，`portrait` 用偏长眼形与更明显的唇色，`anime` 使用大眼短脸。脸型由 `--preset` 指定。也能用 `--base D_ID` 或本工具的头坯、雕刻配方 JSON。三者中 `--preset`、`--base` 和 `--reuse` 只能选一项。切换风格从原画或底稿重新开始。输出目录必须尚未存在，父目录须已存在。

```sh
./cli generate character --schema
./cli generate character --style anime --output study --draft
./cli generate character --reuse study --output adjusted --params '{"eyes":{"iris_red":1,"eye_tip":3},"mouth":{"width":29},"pose":{"Smile":0.55,"Mouth_Open":0.4}}'
```

`--params` 支持内联 JSON 或 JSON 文件。显式参数优先于图像估计和风格初值。

| 组 | 常用控制 |
|---|---|
| head | `generate head --list` 的原生控制。另有 `--fit` 给[八项截面标尺](head_blank.md)，显式头坯参数固定。头部参考尺度用 `--head-mm`，接入身体后按全身头高等比缩放。 |
| eyes | 毫米坐标 `eye_x` 为半眼距，`eye_z` 为眼高位置。开口用 `eye_width`、`eye_height`、`eye_tip`。`recess` 为眼眶相对裸坯内移量，0–16 mm。侧面能定位虹膜时估算，超出范围会提示。另可调 `iris_radius`、`brow_z`、`brow_tilt`、`blink`、`lash`、`roundness`。红蓝权重 `iris_red` 和 `iris_blue` 均在 0–1，和不超过 1。 |
| mouth | `x`、`z`、`width`、`corner` 调整静态唇形，`gap`、`smile`、`lift` 调整张口和嘴角动作幅度。 |
| nose / ears | 鼻部用 `nose_gain`、`nose_position`、`nose_width`。耳廓用 `enabled` 或 [耳形参数](head_blank.md)，支持左右与轮廓。 |
| body | `--schema` 的 body_reuse 列出可局部修改的胸腰臀宽、肩宽、臂长和手臂角度。重定身高时重新提供站姿图。 |
| pose | `Blink_L`、`Blink_R`、`Smile`、`Mouth_Open`、`Mouth_Corner_L`、`Mouth_Corner_R`，每项 0–1。给出 pose 时整组替换，省略项归零。 |

`--reuse` 读取上次目录的被动配方，核对生成器与底稿摘要。眼口、表情或局部身体修改可以跳过重新识图和头坯求值。在回执查 `generator_calls`、`reused_head` 和 `reused_body`。保留上次目录即可回退。仅对本人信任的本地输入使用。

## 身体测站的来源

生成全身后在 `Measurements.json` 的 `standing.provenance` 查各项依据；`Character.json` 顶层的 `body_provenance` 供下一轮复用。身体几何仍由原 `body` 配方决定。按同一索引读取 `torso`（12 站）、`leg`（21 站）、`arm`（17 站）以及 `shoulder_profile`（4 站），另用 `scalars` 查看分段定位、肩宽、臂长和角度。

| `status` | 如何使用 |
|---|---|
| `observed` | 从可用的图像信息得到。`basis` 说明扫描、取中位数或双侧平均的方式。不是人工标注或独立验收真值。 |
| `estimated` | 由比例、对称假设或邻站推算，如臂厚按宽度比例得到、足底按踝部和多个站位重构。 |
| `missing` | 对应观测不可用或旧配方没有来源记录。`reason` 解释缺侧图、遮挡、测量被拒等情况。数值可以来自比例回退，但不得算实测。 |
| `manual` | 显式手调。直接改的测站与被相邻站插值带动的测站以 `basis` 区分。 |

`--reuse` 不因改了腰宽就重新识图，未改部位沿用已记录的来源。旧配方无来源时保留原尺寸并注明缺记录，不能把存档数字推断为图像读数。输入和手调记录均须由调用方确认，不能作为独立证据。

### 肩臂动作试片

`./cli verify character` 用有、无侧面两路合成站姿，取 `arm_path` 的原生截面构造单侧闭合试片，在 Blender 建两骨蒙皮并另开进程。分别检查静止、抬臂、屈肘、半角过渡和复位的求值网格，量体积、上臂保护点与复位误差，检查非邻接三角面相交。用 `python3 -B -m unittest -v character_arm_test` 可单独复验，需要带 NumPy 的解释器与 Blender 4.5。

这里的肘点取路径中间环，末环代表试片末端；不是解剖关节定位。两路共用同一正面臂宽，侧面图并不直接测量臂厚。此示例不为生成的整身工程自动绑骨，不证明肩胸连接、外物碰撞、连续动作或外观达标。

## 眼睑和瞳孔微调

`--style portrait --front` 能识别一对红色或蓝色虹膜时，会在正面图上逐列找上眼线的下缘、下睑与眼白的交界，再对双眼拟合一套镜像参数。估计眼角和睑缘时保持眶位、眼球和眉位不变。瞳宽取两眼中央多行的暗芯宽度，瞳高保留默认值。只有双眼都测到方向一致的近瞳高光时才采用单高光。保留前一版目录可以复测旧造型。对同一张图重新生成时，眼形和瞳孔可能变化。

以下组合可在无图 `anime` 或 `portrait` 初稿上复测。零偏移保持原有形状；非零时闭眼角点从旧基线连续过渡，闭眼中央不随眼角圆度抬高。只调上睑不会连带改变开眼的下睑线。要检查三维穿插，请去掉 `--draft` 正式冷开，不能把参数通过当成验收通过。

```sh
./cli generate character --reuse first --output eye-study --draft \
  --params '{"eyes":{"upper_lid_z":-1.5,"lower_lid_z":0.2,"lid_corner_z":-1,"lower_lid_sweep":-0.4,"lid_taper":0.3,"pupil_width_ratio":0.28,"pupil_height_ratio":0.38,"pupil_glint_deg":90}}'
```

- 五项睑缘参数单位为原生头部毫米，默认 0，输入范围 −8 到 8。正 Z 朝上。`upper_lid_z` 和 `lower_lid_z` 分别移动上、下睑中央，`lid_corner_z` 同时移动两个眼角。`lower_lid_sweep` 正值抬高下睑外段、压低内段。`lid_taper` 正值让上下睑在靠近眼角处向中间收拢。过大组合导致上下睑相交或外侧网格翻折时会拦截。
- `pupil_width_ratio` 和 `pupil_height_ratio` 是瞳孔宽、高各自与虹膜直径的比值，范围 0.15–0.65，默认均为 0.4。`pupil_glint_deg` 指定一个瞳内高光，以正面画面向右为 0°、向上为 90°，范围 −180° 到 180°，按 5° 网格取整。旧配方未设角度时保留原双高光。
- 直接从图生成时，显式指定任一睑缘参数、眼位、眼宽高、眼角倾斜或圆度，会停用整组睑缘推断。指定任一瞳孔参数或虹膜半径，会停用整组瞳孔推断。要在自动结果上只改一个值，先生成一次，再用 `--reuse` 配合 `--params`，省略原图。
- 在 `Measurements.json` 查看 `eye_fit` 的两眼有效列数、暗芯宽度、中央睑缘和实际采用值。缺测或不可靠时记录 `lids_unobserved`、`pupil_unobserved`，疑似翻折时记录 `lids_rejected`，对应组保留原初值。原始 `features_px.eye_center` 与 `eye_height` 用于定位眼眶。采用睑缘拟合后，开口自检改用实测的 `central_rims_px`。这些数值仅用于诊断。可见开口用独立标注和最终工程复查，另看半眨、全闭与斜侧。

## 复核与交付

1. 打开 `index.html` 离线旋转、缩放、看布线和调整六个表情键。下载 edits.json 后交给 `--reuse`。无 WebGL 2 时看静态预览。网页只含求值结果和参数，没有原画。表情图首格使用所选权重，其余格为固定对照。
2. 看 `Measurements.json`、`fit.svg`。眼口误差按中性状态的开口环回投，颌宽按中性装配网格的全幅投影复测。颏颈遮挡无法区分时颏宽记缺测。它们是对已提取目标的残差，识别错位不会自动反映在数字里。原图缺测或超出可调范围看 `warnings`。尺寸解未通过时有 `outline_rejected_base_retained`，仅保留基底。显式 `--fit` 未通过会直接报错。
3. `--draft` 只给预览和配方。正式运行另存 character.blend，并在第二个 Blender 进程冷开，核对几何、边界、绕序、形态键、驱动、退化和接触。查看 `Blender.json` 中的逐状态间距及异常。检测覆盖中性、单键、部分半程和组合样本。连续运动、任意混合和视觉一致性仍需复查。可用 `./cli surface-scan checked/character.blend --object Skin --view -Y --maps maps-01` 复测，再按世界毫米用 `--roi-box` 限定颏、颊或耳根。
4. `verified` 指 Blender 回装和抽测，`review_required` 单列待复核项。几何异常或 `--strict` 下仍有待复核项时返回 2。原始回执在 Result.json。可将 Blank.json 交给头坯工具继续雕刻。角色表情编辑使用完整目录。
5. Blender 在 Skin 上控制键，睫毛、下齿和舌头跟随。可选 `--glb` 输出各部件形态键。GLB 消费端要给所有同名键同步赋值，Blender 驱动关系不会随 GLB 迁移。
