# morpheion-agentkit 造型台 · Codex 本地插件

可选的 Blender 侧栏由[Blender 插件仓库](https://github.com/callvesper/morpheion-blender-addon)独立维护，采用 GPL-3.0-or-later。在插件仓库运行 `python3 -B build.py` 构建安装包。联测时将 `MORPHEION_AGENTKIT_ADDON` 设为主插件 ZIP 的绝对路径。

支持 Linux 与 Windows 本地入口。Linux 实测 Codex CLI 0.177.3。需要 Python 3.11+、Blender 4.5 和 NumPy。桌面应用启动的进程须能从 PATH 找到 codex 及对应系统的 Python。建议将 Blender 加到 PATH 或在 ~/.config/dsh-morpheion-agentkit/runtime.json 里指定 BLENDER 可执行文件。

## 只在需要时加载

将发行 zip 解压到用户可写的目录，保留隐藏目录 .agents。Windows 在解压目录运行 `python -I -X utf8 -B register.py`，Linux 运行 `python3 -I -B register.py`。脚本登记本地来源，并生成不指定项目的快捷方式。Windows 开始菜单快捷方式需要本机支持 codex:// 协议。Windows 的按次求值、限制与复验见包内 plugins/morpheion-agentkit/runtime/studio/windows.md。登记不会启用插件。重新打开桌面应用，在插件目录里选择 morpheion-agentkit，找到 morpheion-agentkit 造型台，按需安装。桌面端可在新对话里用 @ 选择插件或技能。无需单独配置全局 MCP。

停用或卸载后新开会话。命令行卸载可用 `codex plugin remove morpheion-agentkit@morpheion-agentkit-local`。保留本地来源即可再次安装。启用时 Codex 会启动轻量 MCP 进程，技能设为显式调用。只有调用工具才运行座舱，需要场景求值时才启动 Blender。退出前请用 morpheion_agentkit_execute 传入 argv 为 ["stop"] 结束后台。

## 使用

先试「用 morpheion-agentkit，任务 sleeve，给袖口穿手和皮肤黑线分别列出检查方法，先不改模型」。每个工具都需 workspace，填写当前可信项目的绝对目录。可通过 morpheion_agentkit_search 查工具、morpheion_agentkit_plan 拆问题、morpheion_agentkit_execute 执行、morpheion_agentkit_diagnose 复诊、morpheion_agentkit_review 记录证据、morpheion_agentkit_status 恢复。使用相同项目和 task 可与 DSH 共用 .work/morpheion-agentkit-dsh/ 下的清单。

MCP 进程使用本机用户权限，工作目录参数不提供文件隔离。只处理可信输入，留意命令读写路径。工具包不含任何角色、历史任务或 Blender 程序。启动时由 Codex 提供已启用插件的本地来源，校验文件摘要后加载。请保留解压目录。原仓库自带的 morpheion-agentkit-modeling 技能独立存在。

### 从专项配方开始

用 `morpheion_agentkit_plan` 预览 `{"object_type":"hair","stage":"create","preview":true}`。将首项 `starter.example_argv` 交给 `morpheion_agentkit_execute`，例如 `{"argv":["example","locks","--pretty"],"output":"locks.json"}`。选未占用的输出路径。再执行 `["plan","--recipe","locks.json","--stage","refine"]`。饰件和材质分别用 `ornament` 和 `material`。静态导出加 `--iterate` 可保留旧工程。

### 组合工程与两稿对照

已有验收规格时给 `morpheion_agentkit_plan` 传 `{"task":"assembly","from_spec":"checks.json"}`。执行时给同一任务传 `bind_spec: true` 和完整的 `inspect --delivery` 命令，超过 32 项自动分批。已测过时用 `reuse_report` 替换 `argv`，填原 `full_result`，核对 `binding_summary`。选择部分项目时用 `items` 替代 `bind_spec`。每次调用都要附上 `workspace`。

用 `morpheion_agentkit_search` 的 `query` 与 `help: true` 查完整专项，例如 `inspect --delivery`。环境和构建信息分别查 `blender`、`version`。多机位快览可先读 `preview_sheet`，同机位两稿观察用 `visual_comparison`，逐张复核并引用回执与全部对照原图。

### 一次测量，分别复核

用 `morpheion_agentkit_search` 传 `{"capabilities":true,"category":"topology","input":"blend"}` 找可用入口。用 `morpheion_agentkit_plan` 传 `{"task":"qa","checks":[{"category":"dimensional_accuracy"},{"category":"topology"}]}`。按返回的编号，在 `morpheion_agentkit_execute` 传同一 `task`、`items` 和 `argv`。Codex 调用还要逐次提供 `workspace`。

工程检查可用 `["inspect","--delivery","model.blend","--spec","checks.json","--next"]`。逐项核对 `bindings` 中的 `eligible` 和 `missing_evidence`，确认后逐项 `review`。规格只写高度时，拓扑仍缺证据。用 `summary: true` 取摘要，按 `full_result` 取完整回执或把 `report_argv` 传回执行工具分页。超长清单可从 `envelope_file` 或 `full_result` 取回。

执行 `["audit","--sessions"]` 查看工作区内的命令记录，`["audit","--session","latest","--bottlenecks"]` 查最近一组。记录在 `.work/morpheion-agentkit-dsh/.activity/`，默认按宿主会话分组，跨会话恢复同一任务也会单独计数。可设 `MORPHEION_AGENTKIT_LOG=0` 关闭。预览不写清单或日志。

## 移动或升级

先关闭相关会话，已安装时执行 `codex plugin remove morpheion-agentkit@morpheion-agentkit-local`，再用 `codex plugin marketplace remove morpheion-agentkit-local` 取消原登记。移到任意新目录后重新运行包内 register.py，再按需安装。旧版快捷方式若带项目路径，请先移走旧快捷方式。工作区任务与插件目录相互独立。

## 从源码构建与测试

在仓库根执行 `python3 -B codex-morpheion-agentkit/build.py`，构建需要 Node、npm 和上述运行环境。随后运行 `python3 -B codex-morpheion-agentkit/test.py`。安装介质在 codex-morpheion-agentkit/dist/ 下，采用本地插件市场目录格式。
