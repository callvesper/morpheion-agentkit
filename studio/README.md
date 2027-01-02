# morpheion-agentkit 0.0.1 · 造型台 · 通用建模

可选的 Blender 侧栏由[Blender 插件仓库](https://github.com/callvesper/morpheion-blender-addon)独立维护，采用 GPL-3.0-or-later。在插件仓库运行 `python3 -B build.py` 构建安装包。联测时将 `MORPHEION_AGENTKIT_ADDON` 设为主插件 ZIP 的绝对路径。

[主线与验收范围](roadmap.md) · [工作台与复验](INTEGRATION.md) · [旋钮配方](samples/knob.json) · [角色起稿](#从头开始做角色)

先用 `./cli help --index` 找工具。按症状查 `./cli plan "袖口穿手，皮肤有黑线"`，分别核对「待查」和「未识别子句」。从「实模入口」换入自己的数据。详见[分流、复查和六个侧栏标签](discovery.md)。

检查目标明确时，用 [plan --intent](intent_plan.md) 按类别和已有输入找首测入口。DSH 与 Codex 支持[一次测量关联多项](task_evidence.md)。读已有结果用 [report](report_view.md)，按会话复盘用 [audit](audit.md)。

已有测量先看[按实测结果选工具](diagnosis.md)。`./cli plan --report report.json` 复用现有证据，按命令帮助列出的测量模式加 `--next` 直接返回诊断。文字查询用于选择首测方法。

用 `./cli plan local-fit` 查看[实模试修、代理回传、按区续测和自动日志](local_fit.md)。`./cli status --log --days 2` 汇总近两天调用和试修结果。

用 `./cli help dataset` 查看[测量、盲评与偏好数据分区](dataset.md)。只读指定的 PMX、ZIP 成员或实际求值的 NPZ。用 [dataset render](quickview.md) 同机位复查整体比例、光影、深度及法线差异。参考数据与人工偏好分开保存。

用 `./cli plan knee`、`./cli plan joint` 选择[关节运动方式与案例](joint_plan.md)。用 [overlap --audit](overlap.md) 复验褶内搭盖、外露穿插、转角过渡、折返、外弧和厚度。

用 `./cli plan balance` 查看[支撑、换重和负重试算](contact.md#balance)。`./cli contact --balance --example` 用带载托盘演示质量分组、弹性响应、压力中心和接触分力。

用 `./cli plan hand` 查看[指节与腕掌复查](flex.md#指段反弯与掌根凸起)，按相同测站比较反弯与缺测。5.11.39 增加[带绑定分件](stock.md#带绑定分件)、[原机位局部轮廓](camera.md#沿屏幕折线选边)和[普通网格分区接触](contact.md#普通网格分区)。

用 `./cli plan foot` 查看[裸足踮脚](figure/README.md#足踝测量)。按首帧点号跟踪前掌和足跟，实际倾角相符时再比足底。配方可加 `"curves": true` 测跟弧、后缘收进、足中厚度与内弓落差，使用 `patch_ids` 复测同号点。人体结构建议插件 0.0.1 提供两组测量的比例换算。

用 `./cli plan upper-body` 查看[肩胸比例](figure/README.md#肩胸比例)。座舱可从同一份取样分侧测肩线、肩背横截面、颈根和胸部中心。人体结构建议插件 1.5 可按肩髋垂高换算中心高度差。

用 `./cli plan face-profile` 查看[下半脸剖面与口周检查](figure/README.md#下半脸)。在网格测量或内置参考查询中加 `--patches` 可检查[人中和唇颏的双向曲面](figure/README.md#双向曲面)。座舱输出带方向的局部系数，独立人体建议插件继续换算六项长度。
用 `./cli plan eye-layers` 查看[眼睑合缝与开口遮挡](figure/README.md#唇形与眼睑)和[眼材质](materials.md#眼睑投影)。唇形与眼睑沿用 `figure face`，只读显式提供的预制和网格。

相关工具有[定向抚平](refine.md#定向抚平)、[径向弦高和截面轴线拟合](surface.md#径向弦高和截面轴线拟合)、[投影内隙](#投影内隙)与[手指比例换算](figure/README.md#手指比例)。

这里是通用工具的入口。运行 `python3 release.py` 可生成 [独立工具包](release/morpheion-agentkit-0.0.1.zip)，解压到空目录即可单独使用。座舱从空场景启动，只接收显式提供的函数、数据配方和本安装生成的短码。没有默认角色或模型搜索。桌面插件只操作使用者选中的对象。

## 使用许可

本工具包采用 [MITNC-1.0](LICENSE)（MIT + No Claude，`LicenseRef-MITNC-1.0`）。[上游固定版本](https://github.com/the-shop/mitnc/blob/v1.0/LICENSE)第 2 条排除 Anthropic 及条款列明的相关方。其他用户可按许可商用、修改和再分发，须保留版权声明和完整许可，并遵守转交限制。

本许可仅覆盖本工具自有代码、文档及随附示例。第三方材料保留各自许可。角色工程、模型和原画不在授权范围内。

## 座舱入口

开发前先读[当前主线与新增范围](roadmap.md#当前主线)。

从仓库根运行 `./studio/cli help`，在本目录运行 `./cli help`。六个工作台按问题分组，`./cli help geometry` 查看建模流程，`./cli help loft` 查放样参数。用 `./cli plan section-fit` 查看局部截面修形步骤。用 `./cli plan shell` 从[参考图放样](surface.md#shell)，分别检查外缘与[装配间隙](contact.md#保留间隙的近接)。执行时只接受显式输入。

用 `./cli plan render-style` 查看[如何按原画选择渲染风格](materials.md#render-style)。用 `sample` 比较成对区域的明暗和偏色，再用 `grade` 分材质试调。

`./cli test` 和 `./cli verify` 分别列出离线自测与复验。`./cli help --verbose` 输出完整目录和操作顺序。见[迁移与验证](INTEGRATION.md)。

## 在本目录运行

Windows 原生使用 `cli.cmd`，请读 [Windows 运行与验证](windows.md)。以下示例使用 Linux、Blender 4.5 和带 NumPy 的 Python 3.11。运行入口按环境变量、`~/.config/dsh-morpheion-agentkit/runtime.json`、系统路径的顺序查找 Blender，优先使用 Blender 4.5 随附的 Python。可用 `BLENDER` 和 `MORPHEION_AGENTKIT_PYTHON` 指定可执行文件，详见 `runtime_paths.py`。函数编译与隔离复验还需 C++ 编译器、bubblewrap、prlimit 和 libseccomp。安装包由本地源码生成。

### 做一个旋钮

在本目录或独立包根目录运行。选一个不存在的项目目录。前两条只列出流程并创建项目。随后把旋钮配方写入项目，检查网格并输出可在 Blender 打开的独立样件。

```bash
./cli init --verbose
./cli init --new knob-project
./cli example knob > knob-project/models/knob.json
./cli loft knob-project/models/knob.json --validate
./cli loft knob-project/models/knob.json --sample
./cli stop
```

每行截面依次给出高度、全宽和全深，单位为毫米。这个旋钮高 34 mm，握持处直径 26 mm，底座直径 20 mm。可以改动中段宽深，再运行两条放样命令复查。查看返回的「样件」路径，按需将文件复制到项目中。样件用于外形检查，未设计安装孔或螺纹。

通用项目使用 `references/`、`models/`、`reviews/` 和 `records/`。在 `progress.json` 的「已有」数组填入已完成的阶段代号，再用 `./cli init --manifest knob-project/progress.json` 读取。也可以运行 `./cli init --done scale blockout` 临时查看下一步。进度声明不会写入验收结论。

### 起步配方

`./cli example locks --pretty > locks.json` 生成可直接编辑的单束引导线。也可选 `ornaments` 和 `material`。请用新文件名保存。执行 `./cli plan --recipe locks.json --stage refine` 看下一步，`./cli export locks.json locks.blend --iterate` 直接导出静态工程。完整运动与工程示例见 `./cli help locks --verbose` 和下方命令。

### 各工作台独立用例

[局部环切与骨架权重](weights.md) · [曲面与定形](surface.md) · [邻向截面、多级补点与分段追峰](precision.md) · [沿面展开、局部补点与追峰](advanced.md) · [测站、回传与峰值姿势](review.md) · [局部布线与跨密度迁移](topology.md) · [细检、精修与逐笔复查](refine.md) · [连雕与动作扫段](series.md) · [批量修形、侧视与动作](batch.md) · [诊断读数与面板](inspection.md) · [座舱](cli) · [试样](samples/)

[胯部曲面与随动](figure/hip.md) · [局部保护](protect.md) · [曲线对标](curves.md) · [全身对标](body.md) · [关节剖面](sections.md) · [搭盖回读](overlap.md) · [连续量体](measure.md) · [摄影与灯光](camera.md) · [取色与材质](materials.md) · [翼片与饰组](ornaments.md) · [关节受压](bend.md) · [裁片与布料](cloth.md) · [发束与发片](locks.md) · [骨架与补形](rig.md) · [通用件候选](stock.md) · [量体与贴合](fit.md)

```bash
./cli help geometry
./cli plan section-fit
./cli plugins  # 查看独立插件构建与联测指引
./cli help hip
./cli verify hip
./cli help protect
./cli verify protect
./cli help curves
./cli verify curves
./cli help body
./cli verify body
./cli test faces
./cli verify faces
./cli adaptive --example --validate
./cli motion --try-stroke --example
./cli series --example --validate
./cli verify series
./cli detail --example short --validate
./cli series --example polish --validate
./cli series --example joint-fit --validate
./cli series --example strokes --steps 4 --brief
./cli verify polish
./cli mesh --example subdivide --validate
./cli mesh --example migrate --steps 4
./cli test mesh
./cli verify mesh --intersections
./cli verify mesh --desktop
./cli mesh --example local-loop
./cli test weights
./cli verify weights --project
./cli joint --example knee --project
./cli test joint
./cli verify joint
./cli verify joint --desktop
./cli test rig
./cli rig --example --steps 2 --project --frame-gap 5
./cli verify rig --project --desktop
./cli rim --example
./cli verify rim
./cli cover --example
./cli verify cover
./cli help camera
./cli camera --example --project
./cli verify camera
./cli verify material --lines
./cli help sample
./cli material --example --project --render
./cli test material
./cli verify material
./cli ornaments --example --along --project
./cli ornaments --example --follow --project
./cli ornaments --example --follow-panel --project
./cli ornaments --example --flexible --project
./cli ornaments --example --avoid --project
./cli ornaments --example --ring --project
./cli ornaments --example --layers --project
./cli ornaments --example --arc --project
./cli ornaments --example --hover --project
./cli ornaments --example --motion --project
./cli test ornaments
./cli verify ornaments
./cli verify ornaments --desktop
./cli cloth --example --motion --project
./cli cloth --example --relax --project
./cli cloth --example --allowance --project
./cli cloth --example --recut
./cli test cloth
./cli verify cloth
./cli verify cloth --desktop
./cli locks --example --lattice --project
./cli test locks
./cli verify locks
./cli verify locks --desktop
./cli test stock
./cli verify stock
./cli verify stock --desktop
./cli test measure
./cli verify measure --render
./cli verify measure --desktop
./cli fit --example --steps 4
./cli station --example arc --validate
./cli test station
./cli verify station --expand
./cli refine --example detail --min-angle 24 --steps 4 --locate
./cli test refine
./cli verify refine
./cli compare --example middle --peak-search --steps 16 --dense --peak all
./cli refine --example multilevel --min-angle 24 --steps 4 --locate
./cli compare --example middle --peak-search --split --dense --peak all
./cli test peak
./cli verify peak
./cli compare --example migrate --steps 4 --peak all
./cli test compare
./cli verify compare --desktop
./cli verify batch
./cli verify batch --surface
./cli verify batch --desktop
./cli verify motion
./cli status
```

Blender 从磁盘安装 [造型台主插件 ZIP（源码构建）](https://github.com/callvesper/morpheion-blender-addon)，在三维视图侧栏打开「造型台」。Linux [按需启动并在同一环境复用空场景后台](INTEGRATION.md#后台生命周期)。普通代码更新后运行 `./cli refresh`。会话或通信代码变化时结束本轮再启。收尾运行 `./cli stop`，它只向本安装的独立后台发结束请求。常规使用无须先开 Blender 窗口。

## 迁移复查

[可调试片包](release/review-check.zip) 含 4 份独立工程与 12 份定位文件。也可运行 `./cli verify compare --sample` 重新生成。

[5.10.5 轮廓边](camera.md#5105-轮廓边) 对照截面端点、网格开边和投影转向边。支持逐行复查同屏遮挡，`./cli verify rim --desktop` 可实点摄影侧栏。

[5.10.4 随形细纹](materials.md#5104-随形细纹) 为五种材质增加可编辑亮纹。布料可沿用毫米坐标。`./cli verify material --lines --render` 对照试片。

[5.10.3 机位遮挡](camera.md#5103-所选网格遮挡) 从当前求值网格比较所选各组的前景、遮挡和并列，支持正交和透视。`./cli verify cover --desktop` 测试摄影侧栏。

[5.10.2 摄影与灯光](camera.md) 可保留原场景，按毫米标定机位，在独立摄影场景切换灯光与背景。`./cli verify camera --render` 冷开六种组合，`./cli verify camera --desktop` 实点取景、换灯与撤回。

[5.10.1 曲面沿线纹路](materials.md) 为规则裁片和闭合片轴量取静止距离，支持可撤回的辅助 UV。用 `./cli verify material --along --render` 打开独立试片对照。

[5.10.0 取色与材质](materials.md) 支持逐角 UV 和挂在对象上的独立材质。`./cli verify material` 检查十种原生节点、共享网格与往返形态。加 `--desktop` 实点侧栏，加 `--render` 以 EEVEE 拍摄试片。

[双轴联动与局部应变](bend.md#双轴联动与局部应变) 用零位、两个单轴和双动姿势定位局部过拉，再校准共用权重，检查邻面连续性并保留独立复测角度。入口为 `./cli relay --coupled --example`。

[5.9.6 单键回传](bend.md) 可把屈曲和过渡时的局部受压合并为一个原生形态键。`./cli relay --example knee --project` 可输出可调工程并复开。`./cli verify relay` 核对四件试片。侧栏实点见 `./cli verify hinge --desktop`。

[5.9.5 原骨挂座与独立摆动](ornaments.md) 让挂点直接跟随原骨，保留子摆的相对曲线。`./cli ornaments --example --swing --project` 可查看帧间偏移对照。

[5.9.4 关节折角约束](bend.md) 比较局部折角、受压面积和超限边，支持在体量补形之后追加并单独撤回。`./cli hinge --example knee --project` 可直接复开试片。

[5.9.3 摆件避让和随原骨](ornaments.md) 让吊坠绕开移动障碍，或将硬件直接交给现有骨架。实际工程另查插值时刻和原件保护。

[5.9.2 邻域挂点与柔链](ornaments.md) 可在变形表面跟随选面中心，用相邻材料稳定朝向。刚件和多点柔链共用原生骨架，分别检查边长和接触。

[5.9.1 按截面放量与整面避让](cloth.md) 按前后体表差调整裁片。逐面复查两种对角线，定位顶点之间的穿插，支持静态修改和撤回。

[5.9 翼片与饰组](ornaments.md) 支持沿线生成翼片、圆线和珠链，按三角面排列硬件，以原生骨架实现摆动、收展和悬浮。可指定连接、隔离和最小留空，在整数帧及半帧复查。

[5.8.2 关节受压](bend.md) 在弯曲姿势测截面及面内主伸缩，回补内外弧、体量与褶口。支持多关节同批处理、应变回传、整数帧补形和撤回。

[5.8 裁片与布料](cloth.md) 从三维裁片网格生成共用缝边、带褶内外层和封边，支持厚度、贴体避让、固定行与布面逐帧约束。可修改引导、撤回和另建静态副本。打开动态试片即可播放。

[5.7 发束与发片](locks.md) 从显式曲线生成分层网格和可编辑引导，支持固定发根、宽厚与转角、分丝、形态随骨、逐束动态与多束格架。侧栏可更新、撤回和定位未接入的发根。独立工程以 Blender 原生时间轴播放。

[5.6 骨架与补形](rig.md) 配有[时间轴试片](release/rig-check.zip)。把独立件挂到骨架上，在动作姿势中指定点位修正，导出可编辑时间轴。整数帧逐档检查。中间帧穿插会拦下工程并返回帧号、面号和点号。

[5.6.1 通用件](stock.md) 能从现有网格选面提取手、足、耳或其他单接口零件，保留在场景候选列表。可按左右侧独立预览，在同拓扑选区试装副本。用 `通用件 建库` 将多份单件组成可冷开的独立工程，在插件内一次读入整库。

[5.5 量体与贴合](fit.md) 定位标志点、比例、夹角、闭合围长、体量和最近间距。用定向贴合试算多个部件，核对同档区外点位和部件交叉，再用剖面与侧栏定位复查。

[5.4 骨架权重](weights.md) 在两张网格上分别回装形态键、权重和真实骨架。试姿超差时保留原件和报告。通过后可输出独立工程，配合多视和插件复看。

[5.3 曲面复查](surface.md) 支持曲带、局部散点纵深和体量补偿。用 `定形` 对照原样与独立可动试样。用 `motion --face-angle`、`顺角`、`合缝` 检查形态，用 `多视` 复核相同机位。

[5.2 精度复查](precision.md) 保留缺测方向和止边，另列邻向截面。补点支持多级父边和材料三角面叠合。追峰加 `--split` 可检查分段变化、持续高位与接触提示，密采独立实测。

[5.1 进阶复查](advanced.md) 增加三个入口。用 `station --expand` 对照转折两侧。用 `补点 B_ID` 检查密网细节与保护点需要多少新增材料点。用 `compare T_ID --peak-search --dense` 核对逐段漏峰。安装包的「迁移复查」侧栏可载入三类定位结果。

加密后先用 `测站` 固定原点号和尺度，看缺测与取样方向。密网试笔用 `mesh --relay T_ID dense-trial.json --locate`，拒收时也能按 B 码找回原笔。检查姿势用 `compare T_ID --peak all`，再选一项运行 `compare P_ID --desktop`。在 Blender 的「迁移复查」侧栏选择相应定位文件即可看点、布线和读数。[完整操作与复验](review.md) 包含可直接运行的试片和撤回步骤。

## 布线和迁移

在物体模式用 N 侧栏「布线」选择点与半径、已选面或整件。点击「试算」后可在原线与新线间切换，复制操作，或创建静态副本。含形态键的对象只预览。要保留动作，用 `拓扑` 命令同时提供原配方和原控制。可指定 `--deviation` 与 `--normal-limit`，用拓扑码重放或回到原稿。操作示例、UV 处理、密网修形回传和实测范围见[拓扑](topology.md)。

## 细检与精修

先用 `细检` 记录多尺度转折，再用 `连雕` 试笔。下方工具栏可选择推拉、顺接和七种精修工具，点击历史步骤即可回看。滚轮改半径，Ctrl 加滚轮调强度，F 局部放大并返回，J 尝试联解。命令行加 `--controls` 可以逐笔检查同一组动作。输入格式、局限和复验记录见[精修](refine.md)。

## 连续雕刻

在 N 侧栏打开「连雕」，点击「开始连雕」。Shift 圈选控点，Ctrl 圈选保护点，左键拖动，Z 撤回，Y 恢复。B 切换原面，T 检查反射条纹，Enter 复制重放笔数组，Esc 放弃。会话不改原件。连雕支持曲线、截面、定向缩放、扫量限制及多笔动作复验。详见[连雕与动作扫段](series.md)。

## 批量推拉

在物体模式打开「自适应批量推拉」。输入点号或读取编辑模式留下的选点，设置最大半径和推量，点「联合试算」。在「原面 / 原笔 / 试算」间切换，查看光照、反射条纹或风险颜色。选择「折角」「主伸缩」「反向」等项目后可以聚焦峰点。普通对象只供预览。独立单件可在「试算」页应用，随后由「独立试样」撤回。

命令行见 `./cli help adaptive` 和[用法与复验记录](batch.md)。桌面复验另需 Xvfb、xauth、xdotool 和 ImageMagick 的 `import` 和 `magick` 或 `convert`，使用独立的 1600×1000 显示、出厂设置和空目录。

### 保护点、带笔动作和选区

同向推拉会给作用范围内的保护点尝试额外的缓冲方案。`自适应` 加 `--validate --verbose` 可看保护点两组邻圈的峰边和均方根。给出格纹窗口后，插件可以从试算面把窄带定位到原件选区。橙点表示本次选择，点击「还原选区」恢复原先的点、边和面。

用 `./cli motion assembly.json controls.json --locate` 检查原动作。加 `--try-stroke points.json` 可按同一控制值比较有笔和无笔的几何、长宽和可见窗口，结果不写入模型。若有误带或静区偏移，复位后选中相应网格，复制 JSON 报告，在「自适应批量推拉」按序号「从剪贴板选点」。量尺与视窗参数见 `./cli help motion`。

## 保存为可以直接打开的工程

`motion … --sample` 返回库样件及 14 位样件编号。需要带工作区的普通 Blender 文件时，用 `./cli project sample-id`。可加 `--focus X Y Z 高度mm` 设置正侧两个近景。它只读取本安装的已验配方和回读记录，在单独的导出进程里从空场景重建、保存工程、重新打开并逐档核对。返回的 `工程` 路径可以直接打开，无需插件或启动脚本。

[原画自动拟合、独立眼口拓扑、全身反求与表情键](character.md) 用 `./cli generate character --style anime --output first --draft` 快速起稿。正面原画用 `--front`，侧面用 `--side`。在 first/index.html 调参后，用 `./cli generate character --reuse first --params edits.json --output second` 生成工程并冷开复查。

## 从头开始做角色

角色生成交付可编辑素体初稿。生成器内部数据只用于自检。[独立投影验收](projection.md) 用 `./cli inspect --projection --example` 起草规格，冷开最终工程比较可见轮廓、眼睑和唇线，保留未参与拟合的视角和人工意见。

先做完整素体，再做头发、服装、饰品及其他细节。头部素体包括独立眼球、眶腔、眼睑、口腔内壁和舌体。先核对口周到下颌的连续轮廓，再检查闭唇与张口时的牙弓遮挡、咬合和穿插。复用手足时检查指趾结构、腕踝接缝和代表动作。仅有表面浮雕时登记为「头壳」。

```bash
./cli init character --verbose
./cli init character --new ../new-character
./cli init --manifest ../new-character/progress.json
./cli init character --done head
./cli init character --done head eyes mouth
```

`--new` 只创建此前不存在的目录。已有项目用清单中的 `已有` 数组列明阶段，也可临时用 `--done`。从正侧参考登记尺度和遮挡，接好头颈、躯干、四肢和手足，检查无遮挡全身正侧背视图、材料连接、关节姿势与口眼活动，再开始附加细节。未测项分开写明。进度提示由声明生成，不能证明几何或动作已经过关。`./cli plan character` 和插件「从头起稿」的「角色」选项共用相同顺序。

## 建模与量形

[关节剖面](sections.md) 可以直接从指定 Blender 装配读取网格和三骨链，或用毫米制 NPZ 对比多个不同拓扑的样本。用 `./cli sections --example fold-input` 生成试片，用 `./cli sections fold-input/recipe.json fold-output` 输出可离线查看的同尺剖面和逐站明细。

```bash
./cli generate samples/cranium.cpp --params '{"skull_arc":0.8,"face_width_support":3}' --multiplier 2 | ./cli sculpt - head --validate
./cli loft samples/section-fit.json --verbose
./cli loft samples/sleeve.json --validate
./cli loft samples/sleeve.json --combine samples/forearm.json --recipe | ./cli assembly - --part 暮铃袖 --neighbor 素瓷前臂 --spacing 2
./cli help sculpt
./cli help outline
```

- `函数` 把 C++ 代码在隔离环境中编译、运行，输出被动网格数据。插件只读数据。用 `--params file.json` 加载标量，`--multiplier 2` 加密，`--recipe` 输出自足数据。
- `sculpt 输入 layers.json --ears on` 给匹配的头部材料网格加耳廓。只需大形时省去雕刻。用 `--query 名称` 读首交深度、`--push 名称 mm` 和 `--patch 名称 mm` 联合解算。耳高改变接区拓扑，先撤回依赖旧点号的操作。
- `outline 输入 --rulers ruler.json --reference 基准 --validate --verbose` 对相同正交机位逐行求交，先切三角面再裁剪世界空间盒。偏航、俯仰用度，原点在图上以像素表示，行号向下，坐标用世界毫米。把带装饰的外轮廓和需要保护的底面分开量测。空间盒本身也可能截断轮廓，需回看峰值落点。只测水平偏移，未给限移时只报告变化。
- 用 `loft 配方 --sample` 生成库样件。用 [`export`](standalone_export.md) 另存独立工程，用 [`inspect --delivery`](delivery_check.md) 按规格核验工程。用 `--render --gray --angles '[[0,0],[-26,0],[-90,0],[180,0]]'` 看四视图，加 `--reference 原配方` 固定机位比较。默认逐次确认 CUDA 和 CPU。迭代可用 `loft 配方 --quick` 或 `views --quick model.blend`，无显卡的环境可显式选择 Cycles CPU。见[快览和出图参数](fast_preview.md)。
- `组检` 比较多个独立配方中的同名部件，主动给出 `--neighbor` 做接触检测。层距使用反向射线抽样。遮挡、未命中和邻面距离都要结合形状判断。

### 头面连续精修

生成与雕刻支持组合调用。用 `generate head --features on --inspect head --validate --quick --gray --export head.blend` 生成、形检、预览并冷开复查。取 `model_id` 续雕或直接导出。参见[结构化头面编辑、平滑降档与旧版兼容](head_blank.md)。

[原生头坯尺寸反求](head_blank.md#从目标尺寸反求头坯) 用 `generate head --preset round --fit-view first.html` 打开三面标尺。下载目标后运行 `generate head --preset round --jaw-follow 1 --fit targets.json --fit-view next.html --inspect head-blank --validate`。输入单位为毫米。

[参数化头坯](head_blank.md) 共用 `generate head` 入口。用 `generate head --list` 查六种预设和 29 项形体控制，`generate head --preset heart --inspect head-blank --validate` 可在添加五官前复验曲面。用 `--params` 覆盖预设，`--verbose` 看实际值、默认值和边界。用 `--crown-follow` 联动调整颅顶周围的弧度。两种基底都支持 `lower_cheek_taper` 和 `lower_cheek_widening`。

`generate head` 默认出裸坯。只指定 `--ear-preset elf` 时仅接耳。查四种耳型、轮廓点和控制范围用 `generate head --list-ears`。例如 `generate head --features on --eyes off --brows on --ear-preset elf --ear-length 36 --ear-left '{"ear_elevation":30}'` 保留眉弓并关闭眼部，单独调整左耳仰角。用 `sculpt D_ID --eyes on --eye-height 1 --nose-position -.5` 恢复眼部并移动眼鼻。耳廓可用 `--ears off` 关闭，再用 `--ears on` 恢复。详见[五官和耳廓](head_blank.md#五官和耳廓)。

直接传 `samples/head.cpp` 仍支持旧的 `samples/head-base.json`，`samples/cranium.cpp` 默认选颅面基底。兼容入口默认 `contour_blend=0`，新预设启用轮廓过渡。可编辑粗模使用 `model_blockout=1, portrait=1`，五官后画。该模式不读 `smile`、`model_auricle`、`cheek_volume`、`nose_tip`。单独使用函数浮雕设 `model_blockout=0`，其中微笑和耳廓还要求 `portrait>0`。

下列命令在 studio 目录使用。每步取成功回执中的 `sculpt_id` 替换下一行的 D 码占位符。两个底坯都可用，先检查初始形体，再加局部笔刷。

```bash
./cli generate head --preset oval --multiplier 2 | ./cli sculpt - head --inspect head
./cli sculpt D_BASE --lower-face-height -6 --chin-length -1 --chin-width 3 --chin-roundness 1 --jaw-width 2 --nose-height -1 --mouth-height .5 --inspect head --validate
./cli sculpt D_SHAPED --smooth cheek+x 5 .1 --inspect head
./cli sculpt D_BRUSH --mouth-corner .6 --inspect head --validate
./cli loft D_FINAL --quick --gray --reference D_BASE --angles '[[0,0],[-45,0],[-90,0]]'
./cli loft D_FINAL --sample
./cli export SAMPLE.blend OUTPUT.blend --verify
```

- 改量累加，单位 mm。下脸高度 ±12，颏长 ±5，两者合计 ±13。负值缩短。颏宽 ±10、颌宽 ±12 为左右合计控制量。颏圆度 ±3，正值放圆。嘴部高度 ±4，正值上移。鼻突高度 ±7，正值前突。`--chin-support` 增加唇颏之间的支撑会使弦凹变浅，建议先省略，按截线逐次小幅调整，累计 ±1。控制量带渐变，轮廓实移需另测。先换坯再调比例。
- 要主动增加面颊、颏部等起伏，使用 `brush D_ID push 点号 10 0.05 --form`。`10` 是半径、`0.05` 是推移量，均为 mm；不是平滑强度。也可用 `grab`（给 dX、dY、dZ）、`inflate` 或 `shrink`。**先按你的当前网格复核点号**，尤其是接耳或改倍率后。用新码 `review D_NEW --region` 复验，`layers D_NEW --replay` 核对重放，再[从雕刻稿生成角色](character.md#从雕刻稿继续生成角色)。不要用平滑代替推拉。
- 不加 `--form` 时沿用原笔形和绝对曲面诊断的拒收规则。`--form` 只在同一轻弯凸四边面内部补足对角通路，防止斜网格把近点当成绕行。它把新增起伏和原面已有弯曲分开测：同边增角、有向折角变化、固定材料点上两档位移场折角仍以 2° 为限，另查主伸缩、翻面、缺测、自交、保护点、体量和轮廓。`material_form.measurements` 记录增量；原曲面跨阈点 `surface_crossings`、邻区增角点 `surface_neighbor_rises` 和新增双尺度点 `new_stable_sites` 改为复核信息，不代表无折痕。回执始终要求人工复核，不用于修复、平滑或自动试修。
- 小半径并不一定更安全。同样推 0.05 mm，半径 3 mm 可能形成真实尖角；应按部位选择能容纳平缓过渡的半径，不能越过眼口或耳根保护区。`--keep-outline` 会锁住三向投影的凸包支持线，推下巴轮廓点时可能与目标直接冲突。拒收不登记新码，不自动扩大范围、不叠笔。保护项沿用 `--guard-sphere X Y Z R`、`--max-move mm`、`--keep-volume` 和 `--keep-outline`。
- `--inspect head` 内置截线随五官移动，颏尖起点排除落到颈部的射线。自定义截线和阈值保持原样。`chin_transition` 在 X 为 −20 到 +20 mm 的 11 条竖线上，每 0.5 mm 取样。检查 12 mm 弦中点的最大凹深、位置和中间 5 条线从下向上的最大回凹量。缺测窗单列。这里包括自然唇颏转折，需同时看正面、斜侧、侧面和仰视，不能按零凹深验收。
- 按区域单独成笔，用 `--smooth` 平滑、`--reshape` 拟合外环、`--soften-crease` 在指定范围内找双尺度一致折痕并试减弱。参数依次为区域、半径 2–12 mm、强度 .001–1。区域可选 `cheek+x`、`cheek-x`、`brow-center`、`forehead`、`chin`、`below-lip`、`mouth-corner+x`、`mouth-corner-x`、`lower-cheek+x`、`lower-cheek-x`。面颊按模型 X 正负区分。默认限移 .35 mm，可用 `--max-move`、`--guard-sphere`、`--keep-outline`、`--keep-volume`。已知点号用 `brush D_ID smooth 点号 半径 强度`。局部操作均回装，返回 `curvature_comparison` 的作用区与邻区曲率、`silhouette_delta_mm`、峰值前后对照及新增超限数。去褶可能减小强度，先看实际选点和剩余峰值再决定是否继续。
- `--style stylized` 只改变头面形检的三项设计下限。鼻尖拱高从 9 改为 1 mm，鼻梁从 4 改为 0.25 mm，颏唇交界弦凹从 0.15 改为 0 mm。上限、采样、唇缝、耳廓和接缝等约束不变。这些是造型参考值，不能用来判定审美。每次需要此档都显式传入。雕刻时该选项会启用 `--inspect head`，不会自动改变几何。单独复查看 `inspect D_ID head --style stylized --validate`，报告有 `style_readings`。首次形检拒绝时，`resume_sculpt_id` 指向未施加失败编辑的输入，按 `retry_argv` 重新加头面层。
- 下唇下方可从 `sculpt D_ID --smooth below-lip 6 .35 --passes 4 --inspect head` 开始。嘴角外侧及下颊也随落点和唇线移动，带有眼鼻和唇部保护。检查 `center_mm`，不要把 `chin` 当作嘴周。平滑和去褶支持 `--passes 1` 至 `24`，默认 1。按全笔累计限移，整笔一次撤回。邻区、保护和超限检查仍可能拦截。对照 `surface-scan D_NEW --reference D_OLD --validate --view -Y --roi-box -25 -105 82 25 -45 111 --maps mouth-check`，按实际毫米范围调整。
- 调比例前已有局部笔，默认仍核对原锚点，漂移上限为 1 mm 和 0.15 倍笔半径中的较小值。若决定让单侧平滑、重塑笔随原材料点移动，可用 `sculpt D_ID --lower-face-height -6 --reanchor --inspect head --validate`。只适用于同一头坯、同一采样及三角连接，校验旧落点和邻面翻转、面积变化，保留用户保护球，逐笔回装检查。查看 `replayed_strokes` 中的 `prior_anchor_gap_mm` 和重定位后的 `anchor_drift_mm`。更换底坯或需要重选位置时先撤回旧笔。
- 后续五官编辑会按顺序复测已有约束笔。拓扑不符、锚点失效、保护冲突或检查未过时保留原件。查 `resume_sculpt_id`，需要时用 `sculpt D_ID --undo` 撤回。样件路径取自 `loft --sample` 的 `sample_id`。只能用同工作区、同算法的 D 码续雕，跨安装请先用原版本的 `sculpt D_ID --recipe` 保存自足配方。

### 投影内隙

`outline` 可直接读取离线三角网格。JSON 只含 `v` 和 `f`，分别为毫米顶点和从零起算的三角面索引。该输入不使用 `--validate`。下面的两块试片在三条测线上均相隔 2 mm，在首尾行之间的投影间隙面积为 6 mm²。

```sh
./cli outline '{"v":[[0,0,0],[2,0,0],[2,0,3],[0,0,3],[4,0,0],[6,0,0],[6,0,3],[4,0,3]],"f":[[0,1,2],[0,2,3],[4,5,6],[4,6,7]]}' --rulers '[{"model_rows":[-3,-1,0],"read_gap":true}]'
```

- 行号递增。每行合并投影重叠的线段，量外缘之间每段未覆盖区。可加 `"gap_window_px":[2.5,3.5]` 选择与窗口重叠的完整间隙。窗口只选段，不裁短间隙。换姿势时固定机位、比例、行和窗口。
- 闭合行记 0，缺测行记 `null`。相邻行总宽按梯形法积分，单行或有缺测时面积留空。短于行距的变化可能漏采。投影空隙不代表三维物理间距。
- `--reference` 对照段数变化行、每行总宽和面积。加 `--verbose` 看两组端点及分段宽度。限移仍只检查外缘。可在 `bake --outline` 中使用相同标尺复核各姿势。

## 诊断、试修与复查

二次雕刻后，用 `./cli surface-scan after.blend --object Head --view -Y --reference before.blend --maps compare-01` 对照实际求值面。用 `--roi-box xmin ymin zmin xmax ymax zmax` 限定世界毫米区域。查曲率、折痕和斑马纹见[曲面扫描](inspection.md)。分析报告用 `./cli report-diagnose --report compare-01/scan.json`。

```bash
./cli generate samples/crease.cpp | ./cli preview - --unique --keep-outline --keep-volume
./cli help brush
./cli help layers
```

实际操作把下文的 D 码、版本和 J 号替换为本次输出。`diagnose D_ID --validate` 给出版本和候选。用 `试修 D_ID 版本/J1` 批量试算，按需加 `--guard-sphere X Y Z R`。诊断时给同一保护条件。仅一个疑点时可用 `--unique`。试修失败保留原稿。用 `review 新D_ID --region` 复查原峰、整个窗口、邻区和相同边。用 `layers 新D_ID --replay`、`--undo-layer 1` 或 `--migrate 同源加密配方` 重验，`sculpt 新D_ID --undo` 回到上一步。跨来源、跨拓扑、过期点号不做猜测迁移。

D、R、T、B、P 码和报告在 `.work/`，不同安装或算法版本间用配方交换。退出码 0 表示命令按所选范围成功，2 表示仍有候选、缺测、超限或拒绝试修，1 表示请求或执行错误。逐项看回执和多角度观感。
