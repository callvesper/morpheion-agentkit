# morpheion-agentkit

**0.0.1** · 面向 Blender 的本地三维建模工具台。通过命令行、Blender 侧栏、Codex 或 DSH Web 调用同一套建模与复查工具。

从通用样件开始，按测量结果定位问题，再用同机位对照检查修改。场景求值从空场景启动，只读取显式指定的项目输入。仓库不包含角色工程、训练数据、权重或 Blender 安装文件。

## 快速开始

准备 Python 3.11+、NumPy 与 Blender 4.5。将 Blender 加入 PATH，或设置环境变量 `BLENDER` 指向可执行文件。系统会优先使用 Blender 随附的 Python，也可以用 `MORPHEION_AGENTKIT_PYTHON` 指定带 NumPy 的解释器。

在仓库根目录查看工具，再试一个旋钮样件。

```bash
./studio/cli --version
./studio/cli help
./studio/cli plan loft
./studio/cli example knob > knob.json
./studio/cli loft knob.json --validate
./studio/cli stop
```

请在空目录或确认没有同名文件后生成样件。Windows 使用 `studio\cli.cmd`，详见 [Windows 指南](studio/windows.md)。插件和命令行以当前用户权限运行，只处理可信项目和输入。

## 安装与构建

- [建模与测量手册](studio/README.md)和[工具导航](studio/roadmap.md)介绍命令、依赖和验证范围。
- 运行 `python3 -B studio/release.py` 构建独立工具包。Blender 插件生成在 `studio/plugins/`，可从磁盘安装。
- [Codex 本地插件](codex-morpheion-agentkit/README.md)和 [DSH Web 预设](dsh-morpheion-agentkit/README.md)需要 Node.js 22+ 与 npm。运行 `python3 -B codex-morpheion-agentkit/build.py` 可构建两种发行包。
- [项目技能](.agents/skills/morpheion-agentkit-modeling/SKILL.md)提供面向建模任务的诊断和复验步骤。

## 许可

自有代码、文档与随附样例采用 [MITNC-1.0](LICENSE)，含特定主体使用及再分发限制。请在使用、修改或分发前阅读完整许可。第三方组件保留各自许可。
