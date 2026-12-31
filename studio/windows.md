# Windows 本地运行

在普通用户可写的目录解压 morpheion-agentkit-0.0.1.zip。安装 Python 3.11 或更新版本和 Blender 4.5 x64。确认 PowerShell 能运行 `python --version`。从解压目录执行以下命令，使用通用旋钮试片，不读取角色。

```powershell
.\cli.cmd help --index
.\cli.cmd plan "袖口穿手，皮肤有一条黑线"
.\cli.cmd loft samples/knob.json --validate --next
.\cli.cmd measure --example
.\cli.cmd verify init
```

若使用自选安装目录，把当前终端的 `$env:BLENDER` 设为 blender.exe 的完整路径。默认按环境变量、用户配置、PATH、系统安装目录定位。用户配置文件为 `~/.config/dsh-morpheion-agentkit/runtime.json`，可在 JSON 中用正斜线书写 Windows 路径。优先用官方 Blender 随附的 Python 和 NumPy。另用解释器时，设 `MORPHEION_AGENTKIT_PYTHON` 指向带 NumPy 的 Python 3.11 或更新版本。为避免命令行长度限制和 cmd 特殊字符，请用文件传入复杂配方。自动化程序可直接运行 `python -I -X utf8 -B runtime_paths.py` 并逐项追加参数。输出为 UTF-8 JSON。

## 行为差异

- Windows 在每条命令首次求值时启动独立的空场景 Blender 进程。同一复合命令内复用，结束后退出。start 自检后退出，status 和 stop 不保留常驻后台。Linux 默认使用同用户本地套接字，可设置 MORPHEION_AGENTKIT_ISOLATED=1 测试按次启动。局部试修的 --resume 仍可复用合格的文件证据。
- 使用支持文件锁和硬链接的本地文件系统，建议 NTFS。目录内的 .morpheion_core.lock 是同步标记，进程退出即释放锁，无需删除。
- 用户提供的 C++ 编译求值仍要求 Linux 的隔离设施。dataset render 快渲和 --desktop 自动点击复验也限 Linux。verify init 仅验证 Blender 插件注册、卸载、重装和页面结构。无需 WSL 即可执行常规放样、量测、诊断、数值试修和 Blender 回读。
- Codex 插件需运行其解压目录里的 register.py 来选择 Windows Python 命令并生成开始菜单快捷方式。DSH 宿主仍需提供 Bash 工具。请分别验证宿主能从 PATH 调用 python。插件默认不启用。
- macOS 提供解释器查找与独立进程路径，未做原生验收。

## 复验

在解压目录用安装了 NumPy 的 Python 执行 `python -X utf8 -B -m unittest -v portability_test interface_test discovery_test diagnosis_test loft_test measure_test burst_test rank_diagnosis_test`。可直接使用 Blender 目录下 4.5/python/bin/python.exe。包括实际插件注册、放样、样件输出、回位、量体、局部试修、冷开、续测及拦截。拓扑可另跑 `.\cli.cmd test mesh`。

源码库的 morpheion-agentkit Windows native 工作流只允许手动触发。Windows 运行环境使用官方 Blender 4.5.16，下载后先核对 SHA-256。Linux 上用 Wine 运行相同 Windows 可执行文件用于预检。原生 CI、图形界面和硬件驱动的验收需分别记录。
