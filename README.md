# morpheion-agentkit

**简体中文** · [English](README.en.md)　|　`0.0.1` · Blender 4.5

在本机用截面或函数生成三维模型，再用 Blender 检查网格与装配。命令行、Blender 侧栏、Codex 和 DSH Web 共用同一套建模工具。

![三个自带样件，从左到右为青釉旋钮、双环手镯和紫釉吊坠](docs/showcase.png)

## JSON 键名

新配方和报告统一使用 ASCII 键名。[旋钮示例](studio/samples/knob.json)用 `cross_sections` 表示截面，`ring_points` 表示每环点数，`segments` 表示分段数，`capped` 控制封口。对象名称等文本值保留原语言。当前源码兼容读取旧中文键，同一字段的新旧键并存时会报错。[字段表](studio/morpheion_core/json_io.py)列出固定键名。未收录的非 ASCII 动态键使用 `__utf8_` 前缀和 UTF-8 十六进制编码，可无损还原。

**Blender 兼容性**　已发布的 4.5-0.0.1 使用旧格式。读取新配方请在[插件仓库](https://github.com/callvesper/morpheion-blender-addon)的 main 分支运行 `python3 -B build.py`，再从磁盘安装。已发布的 ZIP 可使用[旧版旋钮配方](https://github.com/callvesper/morpheion-blender-addon/blob/4.5-0.0.1/tests/fixtures/knob.json)。

## Blender 插件

命令行可独立使用。两个可选侧栏插件的源码、构建和发布由 [morpheion-blender-addon](https://github.com/callvesper/morpheion-blender-addon) 独立维护，采用 GPL-3.0-or-later。本仓库和工具包均不附带 Blender 插件。

[下载 4.5-0.0.1](https://github.com/callvesper/morpheion-blender-addon/releases/tag/4.5-0.0.1) · [造型台主插件 ZIP](https://github.com/callvesper/morpheion-blender-addon/releases/download/4.5-0.0.1/morpheion-blender-4.5-0.0.1.zip) · [人体结构建议 ZIP](https://github.com/callvesper/morpheion-blender-addon/releases/download/4.5-0.0.1/figure-guide-4.5-0.0.1.zip)

版本号前半段是 Blender 版本，后半段是插件版本。在 Blender 4.5 打开「编辑 → 偏好设置 → 插件 → 从磁盘安装」，选择所需 ZIP，无需解压。启用后在三维视图按 N 打开「造型台」。

`./studio/cli plugins` 仅显示下载与联测指引。运行侧栏联测时，将环境变量 `MORPHEION_AGENTKIT_ADDON` 设为上述主插件 ZIP 的绝对路径，再执行 `./studio/cli verify init`。若已启动后台，先运行 `./studio/cli stop` 让下次启动读取新配置。部分带侧栏回放的工程导出也需要该 ZIP。

## 三个可以复现的样件

| 样件与源码 | 可以试什么 | Blender 4.5.16 实测 |
|---|---|---|
| [旋钮](studio/samples/knob.json) | 用 15 道截面控制底座、收腰和顶部圆角 | 高 34 mm，求值后 5,472 个三角面，边界边和自交对均为 0 |
| [双环手镯](studio/samples/bracelet.cpp) | 把横半径从 22 改为 24 mm，观察两个游环随镯身移动 | 镯身宽度从 44 增到 48 mm，调整前后各检查 3 对部件，均未检出相交 |
| [紫釉吊坠](studio/samples/pendant.cpp) | 把瓣高从 13 改为 15 mm，观察扣环位置 | 垂瓣控制网格高度从 14.55 增到 16.55 mm，两个版本均未检出部件相交 |

图中采用默认参数。为方便比较，三个样件按不同倍率展示，材质和灯光为展示设置。表中数据来自静态求值，未测试运动中的连续碰撞。

## 快速开始

准备 Python 3.11+、NumPy 和 Blender 4.5。将 Blender 加入 PATH，或把环境变量 `BLENDER` 设为可执行文件路径。工具优先使用 Blender 随附的 Python，也可以用 `MORPHEION_AGENTKIT_PYTHON` 指定带 NumPy 的解释器。

在仓库根目录运行以下命令。Windows 使用 `studio\cli.cmd`，详见 [Windows 指南](studio/windows.md)。

```bash
./studio/cli --version
./studio/cli help
./studio/cli plan loft
./studio/cli loft studio/samples/knob.json --validate
./studio/cli loft studio/samples/knob.json --sample
./studio/cli stop
```

`--validate` 返回测量结果。`--sample` 生成独立的 Blender 文件并回读检查，在返回的 JSON 中查找 `样件` 字段即可打开。使用完毕后用 `stop` 关闭本次后台。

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

在 `部件` 下比较 `控制网格尺寸mm`，在 `组装` 下查看 `交叉对数`。要在 Blender 里查看模型，可将 `--validate` 换成 `--sample`。

</details>

## 角色案例 · 紫莲翼使

![紫莲翼使全身展示，长发、垂袖和拖尾裙摆](docs/zilian-full.png)

[查看闭唇肖像原图（2400 × 2880）](docs/zilian-portrait.png)

全景和上半身视图采用同一姿势。展示时关闭了翅膀、光环与背景幕布，方便观察头发、肩袖和裙摆的轮廓。下方四张图保持同一正交比例，只改变机位。点击图片可查看细节。

| 正面 · 0° | 斜前 · 36° |
|:---:|:---:|
| [![正面，发冠与领口](docs/zilian-front.png)](docs/zilian-front.png) | [![斜前，鬓发与肩线](docs/zilian-angle.png)](docs/zilian-angle.png) |

| 侧面 · 90° | 背面 · 180° |
|:---:|:---:|
| [![侧面，面部轮廓与发量](docs/zilian-side.png)](docs/zilian-side.png) | [![背面，长发分束](docs/zilian-back.png)](docs/zilian-back.png) |

从正面看发冠与领口的对齐，转到斜前和侧面检查鬓发是否遮住脸部轮廓，再从背面看发束的层次。仓库只提供展示图，不包含角色模型、绑定、贴图或训练数据。

## 安装与构建

- [建模与测量手册](studio/README.md)和[工具导航](studio/roadmap.md)介绍命令、依赖和验证范围。
- 运行 `python3 -B studio/release.py` 构建独立工具包 `studio/release/morpheion-agentkit-0.0.1.zip`。
- [Codex 本地插件](codex-morpheion-agentkit/README.md)和 [DSH Web 预设](dsh-morpheion-agentkit/README.md)需要 Node.js 22+ 与 npm。运行 `python3 -B codex-morpheion-agentkit/build.py` 可构建两种发行包。
- [项目技能](.agents/skills/morpheion-agentkit-modeling/SKILL.md)提供建模诊断和复验步骤。插件和命令行以当前用户权限运行，只处理可信项目和输入。

## 许可

自有代码、文档与随附的通用样例采用 [MITNC-1.0](LICENSE)，含特定主体使用及再分发限制。紫莲翼使的角色设计与展示图不在该工具许可范围内。第三方组件保留各自许可。
