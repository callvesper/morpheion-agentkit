# morpheion-agentkit

**简体中文** · [English](README.en.md)　|　`0.0.1` · Blender 4.5

在本机用截面或函数生成三维模型，再用 Blender 检查网格与装配。命令行、Blender 侧栏、Codex 和 DSH Web 共用同一套建模工具。

![三个自带样件，从左到右为青釉旋钮、双环手镯和紫釉吊坠](docs/showcase.png)

## Blender 插件在哪里？

两个插件的安装包都生成在仓库根目录下的 **`studio/plugins/`**。GitHub 仓库只跟踪源码，刚克隆时看不到这个目录是正常的。已有独立工具包的用户可以解压工具包，直接在里面的 `plugins/` 目录找到这两个 ZIP。

| 插件 | 源码目录 | 从源码构建后的安装包 |
|---|---|---|
| 造型台主插件 | [`studio/morpheion_agentkit/`](studio/morpheion_agentkit/) | `studio/plugins/morpheion-agentkit.zip` |
| 人体结构建议（可独立安装） | [`studio/figure/figure_guide/`](studio/figure/figure_guide/) | `studio/plugins/figure_guide.zip` |

**从源码构建**　用 Python 3.11 或更高版本，在仓库根目录按需运行。第一条命令生成主插件，第二条生成人体结构建议插件。Windows 上可将 `python3` 换成 `python`。

```bash
python3 -B studio/plugin_build.py
python3 -B studio/figure/build.py
```

**安装到 Blender 4.5**　打开「编辑 → 偏好设置 → 插件」，在右上角菜单选择「从磁盘安装」。直接选择上表中的插件 ZIP，无需解压。确认插件已启用后，在 3D 视图按 `N`，打开「造型台」标签页。若要使用两个插件，请分别安装。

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
./studio/cli generate studio/samples/bracelet.cpp --params '{"横半径":24}' --error 0.015 --validate
./studio/cli generate studio/samples/pendant.cpp --error 0.015 --validate
./studio/cli generate studio/samples/pendant.cpp --params '{"瓣高":15}' --error 0.015 --validate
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
- 运行 `python3 -B studio/release.py` 构建包含两个 Blender 插件的独立工具包 `studio/release/morpheion-agentkit-0.0.1.zip`。
- [Codex 本地插件](codex-morpheion-agentkit/README.md)和 [DSH Web 预设](dsh-morpheion-agentkit/README.md)需要 Node.js 22+ 与 npm。运行 `python3 -B codex-morpheion-agentkit/build.py` 可构建两种发行包。
- [项目技能](.agents/skills/morpheion-agentkit-modeling/SKILL.md)提供建模诊断和复验步骤。插件和命令行以当前用户权限运行，只处理可信项目和输入。

## 许可

自有代码、文档与随附的通用样例采用 [MITNC-1.0](LICENSE)，含特定主体使用及再分发限制。紫莲翼使的角色设计与展示图不在该工具许可范围内。第三方组件保留各自许可。
