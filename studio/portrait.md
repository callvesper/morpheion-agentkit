# 原画拟合、角色网格与曲线工作台

`generate portrait` 从明确给出的原画、像素标注或参数出发，生成可编辑的头部或全身。原来的 `generate head` 继续生成可用 D 码续雕的参数化头坯。两个入口各有自己的配方和点序，不能混用。这里的引擎、基底和样例来自 [toyxyz Face Lab](face_lab/CREDITS.txt)。

在 `studio` 目录执行以下命令。需要 Node.js 20 及以上，读图片还要系统 Python 3 的 Pillow，导出工程需要 Blender 4.5。CLI 沿用造型台的 Python、NumPy 和 Blender 路径设置。运行期不下载依赖，无需 npm install。文件参数相对调用目录解析。请给已存在的父目录和未占用的输出目录。

```sh
./cli help generate portrait
./cli generate portrait --example front --output trial --blend
./cli generate portrait --editor --output marks
./cli generate portrait --schema
./cli generate portrait --schema curve
./cli generate portrait --schema classic
```

内置 `front` 为正面描线，`guided` 为正侧引导，`pair` 为双视图标注，`lines` 演示大张口，`ear` 演示耳廓。样例仅供测试，不自动套用到用户照片。DSH 的 `execute` 直接传 `argv` 数组，例见 [DSH 说明](../dsh-morpheion-agentkit/README.md)。

## 从正面图开始

1. 浏览器打开 `marks/index.html`。初始是教学标点。选图后点“框选面部”，从眉上少许拖到下巴，左右贴脸。自动定位会替换现有标注，可撤回。正面局部估测也可在命令行执行。坐标按图片正向显示后的像素计算，原点左上，X 向右，Y 向下。裁框次序是 X、Y、宽、高，最小 64 × 42，最大 800 万像素。单帧 PNG、JPEG 或 WebP，原图不超过 24 MP 和 32 MiB。
2. 在画面右侧的眼睛标内外眼角、上下睑、虹膜中心与边缘。其余八点是两侧眼高脸缘、颏尖、右下颌、眉、鼻、唇中、右嘴角。拖点、方向键 0.5 px、Shift 加方向键 4 px。滚轮缩放，拖空白平移。眼睑、唇线各有六个节点和六个二次贝塞尔手柄。选择“描线”可从上到下补下颌线，退格删点，回车完成。遮挡部分须人工判断。
3. 有侧面时切到侧面视图并选图。依次点眼高鼻梁、近眼虹膜中心和颏尖，按需要描侧面线。默认 `profileMode` 为 `features`，侧面部分读数仅作参照。严格按整条侧面轮廓求解需在 JSON 设 `profileMode` 为 `exact`，至少给四个按 Y 严格递增的 `silhouette` 点。引导图要与正面姿势、开口程度相符。
4. 保存 `Job.json`，用新目录重新求解。右侧模型可以旋转、切换线框、混合单个表情。网格和误差固定在上次求解时刻，拖点不会即时重建。已有的 `face/Edit.json` 可直接复用，保留 `editDefaults` 能防止未动过的手柄改变原配方。打开旧标注后如需叠原画，需在浏览器再次选图。

```sh
./cli generate portrait --front front.png --roi 100 80 300 260 --output draft
./cli generate portrait Job.json --output first --blend
./cli generate portrait first/face/Fit.json --output cage --stage low --topology fixed --no-expressions
./cli generate portrait first/Job.json --output second --expressions '{"blink":0.96,"smile":0.04,"mouthGap":0.18,"corner":0.025}' --blend
```

可从 `-` 读一份 JSON。`face-landmarks/v1`、`face-pair/v1`、`face-lines/v1` 及 `face-lab/v1` 分别表示正面、正侧、局部曲线和已求解的面部参数。已求解输入只收 `format`、`parameters` 和可选的 `palette`。最后一种没有原画误差读数。输入文件限 2 MiB。选图只在本机使用，交付目录不包含原图，但包含可识别造型的标点、几何及读图时的图像摘要。

## 正侧站姿与身体参数

```sh
./cli generate portrait Job.json --body '{"method":"classic","height_cm":165,"params":{"rib":0.98}}' --output proportion --blend
./cli generate portrait Job.json --body '{"method":"curve","front":"body-front.png","side":"body-side.png","height_cm":165,"rigged":true}' --output figure-fit --blend
./cli generate portrait Job.json --body '{"method":"curve","observations":"figure-fit/body/Observations.json","height_cm":165}' --output figure-review
```

- `classic` 按比例生成静态身体。`curve` 需要站姿正面，侧面可选。使用近正交单人、干净背景或透明轮廓，确保头、足、手和四肢可见。支持 `front_crop`、`side_crop` 的四数裁框，`profile_left`、`stance` 的 `auto`、`A` 或 `T`，以及 `front_pose`、`side_pose` 和测量记录。裁框中的身体标点使用裁后像素坐标。未给身高时保留比例估计。
- `params` 可直接放数值或指向参数 JSON。`--schema curve` 和 `--schema classic` 列出各自键、默认值及滑块范围。`rigged` 仅用于 curve。设为 true 时导出休息姿势骨架、蒙皮和站姿对照。头颈与躯干共用缝环，表情不移动躯干。
- 看 `body/front.svg` 和 `body/side.svg`，从 `body/StandingReport.json` 查轮廓交并比、被遮挡点、误差和复核建议。衣物、头发和大透视可能误导反求。修正 `body/Observations.json` 后可重算。仅有标点时没有像素轮廓交并比。

## 网格与验收

| 文件 | 用途 |
|---|---|
| `Result.json`、`STATIC_ACCEPTANCE_STATUS.json` | 入口结果、复核项和各文件校验值。以实际文件和复测为准 |
| `face/Fit.json`、`face/Report.json`、`face/Overlay.json` | 解析目标面、正侧误差与投影、脸颊弦凹。`estimated` 列出估计项，`clamped` 列出受限参数 |
| `face/Lines.svg`、`face/Profile.svg`、`face/Ear.svg` | 有对应标注时生成的眼唇、侧面或耳廓误差对照 |
| `face/Topology.json` | 两条下颌环的分段转角、相邻边长比、颈环点数及细分回贴位移。回贴位移包含沿表面重排，不能当作误差 |
| `face/low.*`、`face/final.*`、`body/low/`、`body/final/` | 固定版本求解器的中间网格。它们保留原始眼杯与口腔，可能有交叠。适配后的交付以根目录为准 |
| `geometry.json`、`Expressions.json` | 适配后的实际点序、分件、绝对形态键、开合和嘴角测量。大张口重排量见 `skin_adaptation` |
| `portrait.glb` | 米制、Y 向上，保留分件、逐件形态键和选配骨骼。其他软件需自行联动同名键 |
| `portrait.blend`、`Blender.json` | 加 `--blend` 生成。米制、Z 向上，正面朝 −Y。修改主皮肤形态键，眼白、睫毛及口内附件由驱动联动 |

`--stage low` 选择低模，默认 `final` 用全身共享的细分模板再回贴到目标面。`--topology adaptive` 按局部空间选布线，`fixed` 适合重复试参。下颌双环与颊面、颈侧和颏下过渡共同调整。比较同一组表情时保持点序一致。换档、换拓扑或重拟体型后不能跨模型直接拷贝顶点编号。

眼睑连接皮肤，眼白为贴合眼缘的独立眼杯，虹膜、瞳孔、高光、眼线分层。它不提供可任意转动的完整球体眼眶。口腔含内壁、牙弓和舌。`blink` 默认及上限 0.98，可能保留细缝。`smile`、`mouthGap`、`corner` 默认分别为 0.042、0.16、0.03，上限为 0.08、0.28、0.08，下限均为 0。数值按模型归一尺度解释。已张嘴或闭眼的起稿按基础姿势提供对应闭嘴或睁眼键。`--no-expressions` 关闭形态键。

`verified` 表示另起 Blender 进程重开并核对一致。`review_required` 表示存在拟合或几何复核项。直接从原画估算必需复核。`--strict` 遇复核项仍保留证据并返回 2。没有 `--blend` 时不做 Blender 几何验收。验收覆盖基础姿势和每个单键终点的主皮肤、附属件、接口及主皮肤额外一级细分的自身情况。额外细分默认关闭，单独细分皮肤会改变眼杯接缝。头部允许眼缘和颈底开边。附件预期接触、任意多键混合、连续动作、轮廓风格与原画相似度还需人工复查。

## 许可

[Anime Character AI Guide](https://github.com/toyxyz/Anime-Character-AI-Guide/tree/a235c57caf620d84f99f7cd96c681a0c6c723ec9) 由 toyxyz 提供。引擎软件适用 [MIT](face_lab/LICENSE)，模板、数据及其改编适用 [CC BY 4.0](face_lab/LICENSING.md)。对外分享使用这些模板的模型时请附 `CREDITS.txt` 或等效署名、来源、许可证链接和改动说明。Morpheion 自有适配代码单独适用[项目许可](LICENSE)。使用者仍需享有参考图和角色的相应权利。
