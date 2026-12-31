# 没有 Windows 设备时如何验证

## Linux 本地预检

从仓库根目录执行。准备 Wine x64、Xvfb、Python 3.11+、Node、npm 和 Linux 版造型台的构建环境。将[官方 Blender 4.5.16 Windows x64 ZIP](https://download.blender.org/release/Blender4.5/blender-4.5.16-windows-x64.zip) 放在 `~/.cache/morpheion-agentkit/` 或用 `--archive` 指定。脚本按固定 SHA-256 校验后解压。Windows Python、NumPy 和 Blender 都来自这份发行包。Wine 不在 PATH 时用 `--wine` 传入可执行文件或设置 WINE 环境变量。

```sh
python3 -B codex-morpheion-agentkit/build.py
xvfb-run -a python3 -B codex-morpheion-agentkit/wine_check.py --quick
xvfb-run -a python3 -B codex-morpheion-agentkit/wine_check.py
```

每次运行使用单独的临时 Wine 前缀，串行进行测试。请预留约 3 GB 空间。快速检查包括插件包内六个 MCP 工具、项目隔离、Windows 命令入口、文件锁、放样、回位、测量、试修、冷开和 Blender 插件重装。完整检查另跑诊断、候选排序、拓扑及局部试修等用例，并比较 Windows Python 重建的 morpheion-agentkit-0.0.1.zip 与本地成品。仅 Linux 常驻进程的复用用例在独立进程模式下跳过。

## 原生验收

仓库内的 `.github/workflows/morpheion-agentkit-windows.yml` 提供手动工作流 morpheion-agentkit Windows native。推送到支持 GitHub Actions 的仓库并在默认分支可见后，可在 Actions 页面手动触发。工作流仅检出工具与技能，运行 Windows x64 环境下的构建、CLI、Blender、六个 MCP 工具与 Codex 后端安装、启停、卸载测试。当前本地任务不推送代码，不调用远程运行器。

Wine 与 Windows CI 都只运行后台测试。Windows 桌面应用里的插件选择、开始菜单链接、DSH 的 Windows Bash 环境、显卡驱动及窗口交互需单独验证。平台限制见[使用说明](../studio/windows.md)。

## 2026-12-31 本地记录

- 在 Deepin 25 x86_64 下以 Wine 11.0 运行官方 Blender 4.5.16 Windows x64 压缩版中的 python.exe 和 blender.exe。串行复验 104 项通过，试修 11 项通过，跳过 Linux 常驻进程专用的 1 项。另有 79 个拓扑用例通过。Linux 对应 116 项通过。
- 跨平台核心检查实际运行 cli.cmd、空场景放样和回位、三档量体、分区试修、冷开复原与续测、插件卸载重装。未测 Windows 图形交互。Wine 输出了字体库警告，未做文字渲染验收。
- Windows Python 在 Wine 中调用已打包 MCP 进程的六个工具，核对写入、诊断、复查和项目隔离。Codex 与 DSH 宿主的完整安装及卸载回归在 Linux 进行。Codex 本机仅登记来源，未启用。DSH 发行包未替换用户正在用的版本。
- 将 Linux 构建的 morpheion-agentkit-0.0.1.zip 交给 Windows Python 执行 release.py --check 和 release.py，重建结果逐字节一致。本轮 Linux 和 Wine 的全套功能测试之后只调整了构建器的排序与 ZIP 主机标记，另用最终包复验核心流程。Windows 原生 CI 未运行。
