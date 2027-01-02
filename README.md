# morpheion-agentkit

**简体中文** · [English](README.en.md)　|　`0.0.1` · Blender 4.5

**morpheion-agentkit 是一套面向 AI 智能体的三维建模与几何编辑工具集，旨在解决 AI 难以精确描述、修改和验证复杂三维形体的问题。**

人体、面部和服装的造型，很大程度上取决于曲面如何从一个区域过渡到另一个区域。人可以用“轮廓更饱满、转折更自然”表达设计意图，但要让 AI 把这种描述落实到网格上，还需要确定修改范围、形变幅度，以及哪些结构必须保留。逐点指定坐标既占用大量上下文，也很难表达这些关系。

morpheion-agentkit 让智能体用**函数、截面和约束**描述形体，把大量顶点的计算交给几何算法。智能体可以在已有模型上尝试多种修改方案，再根据 Blender 实际求值后的几何数据和多视角图像比较结果。建模者可以检查每次修改的依据，决定采用哪一版，或保留原稿。

[快速开始](#快速开始) · [案例展示](#案例展示) · [接入方式](#接入方式) · [建模手册](studio/README.md) · [路线图](#路线图)

[按目标尺寸生成头坯](studio/head_blank.md#从目标尺寸反求头坯)　运行 `./studio/cli generate head --preset round --fit-view first.html`，用三面标尺设定毫米目标，再用 `--fit targets.json` 反求参数。头坯、测量和联动均使用原生造型台。

## 解决什么问题

| 建模难点 | 智能体可以怎样处理 |
|---|---|
| 从单张渲染图难以判断空间结构 | 结合多视角图像、截面和尺寸，区分轮廓变化与前后深度变化 |
| 用大量顶点坐标描述有机曲面，修改成本高 | 用函数定义外形，或用少量截面、控制点和影响范围驱动整片网格 |
| 局部修形容易改变邻区轮廓和体量 | 指定保护区域，比较修改前后的位移、曲面转折和截面变化 |
| 静止时形状正常，换姿势后可能穿插或塌陷 | 在指定姿势和时间点读取变形后的网格，定位相交、接触失效和局部变形 |
| 多轮修改后难以判断哪一步有效 | 保存配方和测量报告，在相同条件下复测不同方案，记录仍未解决的问题 |

## 核心设计理念

**用可调整的规则表达形体。** 从零建模时，可以用函数描述曲面随参数的变化，也可以沿一组截面生成连续外形。编辑已有网格时，可以指定目标轮廓、局部锚点和过渡范围，让算法计算周围顶点如何随之移动。

**让测量参与下一步决策。** 智能体先把设计要求拆成可以检查的问题，再根据实测报告选择下一步工具。每次试改都要同时看目标区域改善了多少、周围结构受到了什么影响。测量结果与视觉判断分开记录，方便回到原始证据复查。

## 核心能力

| 方向 | 能力与文档 |
|---|---|
| 参数化建模 | 用 [JSON 截面配方](studio/samples/knob.json)或 [C++ 函数](studio/samples/bracelet.cpp)生成形体，调整参数并复查部件关系 |
| 复杂曲面编辑 | 在[原网格上调整截面](studio/surface.md)，通过[局部试修](studio/local_fit.md)比较不同形变强度 |
| 人体结构与比例 | [测量身体比例](studio/body.md)，结合[人体结构参考](studio/figure/README.md)分析躯干、四肢和关节的关系 |
| 面部与细节 | 检查[下半脸剖面和口周曲面](studio/figure/README.md#下半脸)，对局部起伏进行[精修与逐笔复查](studio/refine.md) |
| 服装、毛发与饰品 | 处理[裁片](studio/cloth.md)、[发束层次](studio/groom.md)和[饰品装配](studio/ornaments.md) |
| 拓扑与形变 | 检查[网格布线](studio/topology.md)、[骨架与权重](studio/rig.md)，比较多个姿势下的[关节剖面](studio/sections.md) |
| 动态检查 | 定位[多部件穿插和接触失效](studio/contact.md)，复查[修改范围与邻区保护](studio/protect.md) |
| 视觉复核 | 用[多视角快渲](studio/quickview.md)比较轮廓、遮挡和不同版本的整体观感 |

## 工作原理

智能体负责理解目标、选择工具和比较方案。造型台负责执行几何操作、调用 Blender 求值并返回可复查的结果。

```mermaid
flowchart TD
    A[设计目标与模型输入] --> B[智能体拆解任务]
    B --> C[造型台测量或试改]
    C --> D[Blender 求值]
    D --> E[几何报告与多视角图像]
    E --> F{对照目标和保护要求}
    F -->|需要调整| B
    F -->|通过复核| G[保存可编辑工程与复查记录]
    F -->|改动无益或证据不足| H[保留原稿]
```

只有问题描述时，可以用 `plan` 查找首轮检查方法。已有测量报告时，用 `plan --report` [根据实测结果选择下一步](studio/diagnosis.md)。支持 `--next` 的命令也可以在测量后直接给出建议。建议不会自动执行。

尺寸、拓扑和外部依赖可以共用一次工程冷开。用[结构化规划](studio/intent_plan.md)列出检查项，再按[实测证据](studio/task_evidence.md)分别复核。需要追查某项读数时，直接[展开或比较原报告](studio/report_view.md)。[调用日志](studio/audit.md)可用于核对重复请求、后台复用和等待时间。

## 案例展示

### 绑骨后的膝关节 · 多姿势形变检查

屈膝时，膝盖前侧需要保留圆弧和体量，膝窝一侧则要容纳大腿与小腿逐渐贴合形成的褶皱。只看一个姿势，很难判断一次修形能否兼顾两侧。

[![同一绑骨膝关节在 90°、103°、120° 和 135° 屈曲时的侧面形变](docs/knee-flexion.jpg)](docs/knee-flexion.jpg)

从 90° 看到 135°，可以沿着膝盖前侧观察大腿向小腿的轮廓过渡，再看膝窝的折线如何随弯曲加深而延长。四张图展示的是不同姿势。要判断内侧是否穿插，还需要检查变形后的网格。

造型台可以把[不同姿势的关节剖面](studio/sections.md)对齐到同一尺度，分别检查前侧外弧和[膝窝搭盖](studio/overlap.md)，再对照原蒙皮与修正后的结果。运行 `./studio/cli plan knee` 查看检查步骤，或用 `./studio/cli plan joint-cases knee-arc` 查阅常见误判。两条命令只返回指引，仓库未附图中的绑定工程。

### 测试角色 · 多视角造型复核

角色造型需要同时考虑正面的比例、侧面的体量和背面的层次。以下视图演示如何围绕同一角色检查这些关系。

![测试角色全身展示，长发、垂袖和拖尾裙摆](docs/character-full.png)

[查看闭唇肖像原图（2400 × 2880）](docs/character-portrait.png)

全景和上半身视图采用同一姿势。展示时关闭了翅膀、光环与背景幕布，方便观察头发、肩袖和裙摆的轮廓。下方四张图保持同一正交比例，只改变机位。点击图片可查看细节。

| 正面 · 0° | 斜前 · 36° |
|:---:|:---:|
| [![正面，发冠与领口](docs/character-front.png)](docs/character-front.png) | [![斜前，鬓发与肩线](docs/character-angle.png)](docs/character-angle.png) |

| 侧面 · 90° | 背面 · 180° |
|:---:|:---:|
| [![侧面，面部轮廓与发量](docs/character-side.png)](docs/character-side.png) | [![背面，长发分束](docs/character-back.png)](docs/character-back.png) |

从正面看发冠与领口的对齐，转到斜前和侧面检查鬓发是否遮住脸部轮廓，再从背面看发束的层次。仓库只提供展示图，不包含角色模型、绑定、贴图或训练数据。

### Muse · 约 6 分钟，四轮头模迭代

Muse 在四核虚拟机上使用 CPU 渲染，从第一版头坯做到带精灵耳、月桂和百合的静态胸像。第一版头坯高宽比接近 2，显得过长。Muse 将截面配方从 247 × 126 mm 调整到 207 × 138 mm（高 × 宽），随后缩短耳朵、抬高刘海，向外移动百合，让花瓣露出来。

| 正面 | 斜前 | 侧面 |
|:---:|:---:|:---:|
| [![Muse 正面](docs/muse-front.png)](docs/muse-front.png) | [![Muse 斜前](docs/muse-angle.png)](docs/muse-angle.png) | [![Muse 侧面](docs/muse-side.png)](docs/muse-side.png) |

容器限制了 C++ 编译，Muse 改用 `loft` 生成头、颈、肩、头发和耳朵的主要形体，用 `export --verify` 逐件复核，再用自写的 Blender Python 脚本制作五官和饰品、上色并组装。最终工程有 **48 个网格、98,240 个三角面**。

约 6 分钟来自 Muse 操作日志中的四轮迭代，不含环境安装、样件练习和收尾复验。上图是后来用 [CPU 快览](studio/fast_preview.md) 从交付工程重新生成的视图。这个案例展示快速定形，未制作口腔内部、表情绑定或动画。

### 参数化建模 · 三个可复现的样件

![三个自带样件，从左到右为青釉旋钮、双环手镯和紫釉吊坠](docs/showcase.png)

| 样件与源码 | 可以试什么 | Blender 4.5.16 实测 |
|---|---|---|
| [旋钮](studio/samples/knob.json) | 用 15 道截面控制底座、收腰和顶部圆角 | 高 34 mm，求值后 5,472 个三角面，边界边和自交对均为 0 |
| [双环手镯](studio/samples/bracelet.cpp) | 把横半径从 22 改为 24 mm，观察两个游环随镯身移动 | 镯身宽度从 44 增到 48 mm，调整前后各检查 3 对部件，均未检出相交 |
| [紫釉吊坠](studio/samples/pendant.cpp) | 把瓣高从 13 改为 15 mm，观察扣环位置 | 垂瓣控制网格高度从 14.55 增到 16.55 mm，两个版本均未检出部件相交 |

图中采用默认参数。为方便比较，三个样件按不同倍率展示，材质和灯光为展示设置。表中数据来自静态求值，未测试运动中的连续碰撞。

[原画拟合与表情编辑](studio/character.md) 用 `./studio/cli generate character --style portrait --front face.png --output first` 生成可编辑头部。全身正侧图另给 `--body-front` 和 `--body-side`。打开 first/index.html 调表情，用 `--reuse first` 继续。

## 快速开始

准备 Python 3.11+、NumPy 和 Blender 4.5。将 Blender 加入 PATH，或把环境变量 `BLENDER` 设为可执行文件路径。工具优先使用 Blender 随附的 Python，也可以用 `MORPHEION_AGENTKIT_PYTHON` 指定带 NumPy 的解释器。

先用自带的旋钮配方生成一个可编辑的 Blender 工程。这个流程无需安装 Blender 侧栏插件。在仓库根目录运行以下命令。请先确认 `knob.blend` 和 `knob-checks.json` 两个文件名未被占用。Windows 使用 `studio\cli.cmd`，详见 [Windows 指南](studio/windows.md)。

```bash
./studio/cli plan loft
./studio/cli loft studio/samples/knob.json --validate --next
./studio/cli export studio/samples/knob.json knob.blend --verify
./studio/cli inspect --delivery --example > knob-checks.json
./studio/cli inspect --delivery knob.blend --spec knob-checks.json
./studio/cli stop
```

1. `plan loft` 列出放样前后需要检查的内容。放样是沿一组截面生成曲面。
2. `--validate --next` 返回实际网格读数和下一步建议。对照上表，查看 `model_parts.model_loft` 下的 `model_triangles`、`evaluated_boundary_edges` 和 `self_intersections`。
3. [`export`](studio/standalone_export.md) 生成可编辑工程，另存前后分别冷开，比较网格、UV 和配方等数据。`verified` 表示导出复核通过。
4. [`inspect --delivery`](studio/delivery_check.md) 按规格验收工程。示例要求高 34 mm、底径 20 mm，并检查拓扑和依赖。查看 `passed` 和 `issues`。换模型时应按设计修改规格。
5. `stop` 关闭当前运行环境的放样后台。Linux 下首次求值才启动 Blender，后续命令可复用同一后台。不同 PID 命名空间独立运行。详见[运行与隔离](studio/INTEGRATION.md#后台生命周期)。

运行 `./studio/cli status --pretty` 可以查看环境，不会启动 Blender。尚未探测时会显示 `probe_state: not_probed`，并预判 bubblewrap 的 `--disable-userns` 所需路径是否只读。首次求值或 `start` 会实际测试隔离编译与运行。容器若禁止隔离，可用 JSON 截面分件放样再组装。详见[运行环境](studio/INTEGRATION.md#后台生命周期)。

验收组合工程时，先用 `./studio/cli inspect --delivery model.blend --list` 查网格名，再按[多对象规格](studio/delivery_check.md#多对象与部件间距)一次核对尺寸、拓扑、间距和接触。

已经写好规格时，`./studio/cli plan --from-spec checks.json` 会按对象和零件关系列出检查项。DSH 与 Codex 可[共用一次冷开回执](studio/task_evidence.md)。有意让连接轴嵌入外壳时，在[组合配方](studio/standalone_export.md)里只声明允许嵌接的零件对。想看两稿的造型变化，用[同机位对照](studio/fast_preview.md)单独记录观感。

### 从一束头发、一颗珠饰或一个材质球开始

以发束为例。在仓库根目录选用新的配方文件名，生成后可以直接编辑引导线。

```bash
./studio/cli example locks --pretty > locks.json
./studio/cli plan --recipe locks.json --stage refine
./studio/cli locks locks.json
./studio/cli export locks.json locks.blend --verify --iterate
```

换用 `example ornaments` 可生成珠饰配方，`example material` 可生成材质球配方。[规划工具](studio/intent_plan.md)根据配方结构推荐命令。静态导出无需侧栏插件，`--iterate` 遇到重名时保留旧工程，回执给出新路径，如 `locks-v002.blend`。运动与完整工程流程见 `help locks --verbose`。

### 在没有显卡的 Linux 环境看三视图

安装 g++ 后，运行 `./studio/cli views --quick knob.blend --output knob-views`，可以直接查看上面工程的正面、斜面和侧面。迭代配方时可用 `./studio/cli loft studio/samples/knob.json --quick`。两种快览都无需 CUDA 和 EGL。查看[快览与 Cycles 选项](studio/fast_preview.md)，了解如何同机位比较、调整采样或显式选用 CPU。

<details>
<summary>在 Linux 上复现手镯与吊坠的参数对照</summary>

函数生成需要 g++、bubblewrap、prlimit 和 libseccomp。只运行可信的 C++ 源码。以下命令不会改写示例文件。

```bash
./studio/cli generate studio/samples/bracelet.cpp --error 0.015 --validate
./studio/cli generate studio/samples/bracelet.cpp --params '{"horizontal_radius":24}' --error 0.015 --validate
./studio/cli generate studio/samples/pendant.cpp --error 0.015 --validate
./studio/cli generate studio/samples/pendant.cpp --params '{"petal_height":15}' --error 0.015 --validate
./studio/cli stop
```

对比两个版本的部件尺寸和相交检查结果。要在 Blender 里查看模型，可将 `--validate` 换成 `--sample`。

</details>

## 接入方式

| 想怎样使用 | 从哪里开始 |
|---|---|
| 在自己的脚本或自动化流程里调用 | [命令行手册](studio/README.md) · 在仓库根目录运行 `./studio/cli help --index` |
| 让 Codex 操作本地工程 | [Codex 本地插件](codex-morpheion-agentkit/README.md) · 通过 MCP 查询工具、规划、执行、诊断、复查和恢复任务 |
| 在 DSH Web 中管理多轮建模任务 | [DSH Web 预设](dsh-morpheion-agentkit/README.md) · 按项目保存待查项、测量证据和复查状态 |
| 在 Blender 里直接操作 | [独立侧栏插件](https://github.com/callvesper/morpheion-blender-addon) · 手动调整参数、查看模型和复核结果 |

<details>
<summary>Blender 插件构建与安装</summary>

在[插件仓库](https://github.com/callvesper/morpheion-blender-addon)的 main 分支运行 `python3 -B build.py`。安装包生成在 `downloads/`，选择所需的 ZIP 从磁盘安装。

### Blender 插件

命令行可独立使用。两个可选侧栏插件的源码、构建和发布由 [morpheion-blender-addon](https://github.com/callvesper/morpheion-blender-addon) 独立维护，采用 GPL-3.0-or-later。本仓库和工具包均不附带 Blender 插件。

版本号前半段是 Blender 版本，后半段是插件版本。在 Blender 4.5 打开「编辑 → 偏好设置 → 插件 → 从磁盘安装」，选择所需 ZIP，无需解压。启用后在三维视图按 N 打开「造型台」。

`./studio/cli plugins` 仅显示构建与联测指引。运行侧栏联测时，将环境变量 `MORPHEION_AGENTKIT_ADDON` 设为上述主插件 ZIP 的绝对路径，再执行 `./studio/cli verify init`。若已启动后台，先运行 `./studio/cli stop` 让下次启动读取新配置。部分带侧栏回放的工程导出也需要该 ZIP。

</details>

<details>
<summary>JSON 配方与旧文件兼容</summary>

新配方和报告统一使用 ASCII 键名。[旋钮示例](studio/samples/knob.json)用 `cross_sections` 表示截面，`ring_points` 表示每环点数，`segments` 表示分段数，`capped` 控制封口。对象名称等文本值保留原语言。当前源码兼容读取旧中文键，同一字段的新旧键并存时会报错。[字段表](studio/morpheion_core/json_io.py)列出固定键名。需要转义的动态名称放在值中，如 `"$named": [["帽子", 1]]`。仍可读取旧 `__utf8_` 字段。加 `--pretty` 可缩进输出。`report --level raw` 保留原报告的字段名。

</details>

## 当前能力边界

- **设计判断**　工具能测量比例和曲面变化，比较候选方案。角色风格、神态和有意夸张的比例仍需结合设计目标判断。
- **自动化范围**　智能体需要明确的模型、配方或测量输入。局部试修需要指定作用区域和保护要求，部分检查要求前后网格点序与拓扑一致。
- **动态验证**　结论只覆盖已检查的姿势、时刻和部件。采样未发现穿插，仍可能在采样间隔内发生碰撞。

## 路线图

**完整的智能体建模流程目前只在 GPT-6.3 Astra 上跑通。** Muse 的试用验证了截面放样、逐件导出和脚本组装。其他模型独立完成复杂曲面精修和动作复核的能力仍需验证。

### 1. 降低对智能体能力的要求

希望 DeepSeek、Kimi 等模型也能在常见建模任务上达到相近的基础水平。优先把目前依赖模型自行推断的步骤交给工具处理，包括检查输入是否齐全、根据实测结果推荐下一步、拦截超出保护范围的修改，以及在失败后恢复到可继续操作的状态。

我们计划用同一批任务、相同输入和相同工具调用预算做跨模型对照。除了任务完成率，还会记录误改、漏检、返工次数和人工介入次数。遇到证据不足的情况，能说明缺少什么并保留原稿，也是可靠表现的一部分。

### 2. 训练辅助模型，支持建模与质量检查

- **辅助建模**　结合三维结构和多视角图像，识别比例、体量和曲面过渡之间的关系，帮助智能体定位需要调整的区域、估计修改范围并比较候选方案。保留不同造型风格，避免把偏离平均比例直接判为缺陷。
- **质量检查**　结合几何测量与多姿态对照，提示局部塌陷、异常折痕、穿插和邻区误改等风险，并给出可复查的位置、姿势和依据。

辅助模型先提供建议。我们会在未参与训练的模型资产和真实修形任务上，与现有工具单独运行的结果对比，验证能否减少漏检和返工，同时避免增加误改。

## 文档与构建

- [建模与测量手册](studio/README.md)和[工具导航](studio/roadmap.md)介绍命令、依赖和验证范围。
- 运行 `python3 -B studio/release.py` 构建独立工具包 `studio/release/morpheion-agentkit-0.0.1.zip`。
- [Codex 本地插件](codex-morpheion-agentkit/README.md)和 [DSH Web 预设](dsh-morpheion-agentkit/README.md)需要 Node.js 22+ 与 npm。运行 `python3 -B codex-morpheion-agentkit/build.py` 可构建两种发行包。
- [项目技能](.agents/skills/morpheion-agentkit-modeling/SKILL.md)提供建模诊断和复验步骤。插件和命令行以当前用户权限运行，只处理可信项目和输入。

## 许可

自有代码、文档与随附的通用样例采用 [MITNC-1.0](LICENSE)，含特定主体使用及再分发限制。膝关节对照图、测试角色的设计与展示图不在该工具许可范围内。第三方组件保留各自许可。
