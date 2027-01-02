# morpheion-agentkit · DSH 造型台预设

可选的 Blender 侧栏由[Blender 插件仓库](https://github.com/callvesper/morpheion-blender-addon)独立维护，采用 GPL-3.0-or-later。在插件仓库运行 `python3 -B build.py` 构建安装包。联测时将 `MORPHEION_AGENTKIT_ADDON` 设为主插件 ZIP 的绝对路径。

一个可直接交给 DSH Web 的 npm 组合包，包名 `@local/dsh-morpheion-agentkit`，预设 ID 为 `morpheion-agentkit`。内含造型台、建模技能、说明文档和通用样件。目标机无需克隆开发仓库，无需另装 npm 依赖。角色、历史任务、个人配置和 Blender 程序都不随包分发。分发及使用请遵守包内 `LICENSE`。

## 原画拟合与表情键

用 `search` 查“全身反求”或“眼口拓扑”。在 `execute` 用下面的形式传参。多视图裁框、风格和复验说明在 `runtime/studio/character.md`。读图需系统 Python 3 带 Pillow，原生求值与预览需 Linux。

```json
{"argv":["generate","character","--style","portrait","--front","face.png","--side","side.png","--output","first","--draft"]}
```

用 `viewer_file` 打开离线表情工作台，下载 edits.json 后运行 `generate character --reuse first --params edits.json --output second`。核对 `verified`、`review_required` 和 `measurements`。

## 原生头坯反求

`search` 搜“头坯 标尺”。`execute` 支持一次传入毫米目标，或只给 `fit_view` 输出可编辑的离线三面标尺。颏底和颅顶是绝对 Z，其余为截面全宽或全深。明确指定的生成参数保持不变。示例同时复测裸坯。

```json
{"action":"generate","preset":"round","params":{"jaw_follow":1},"fit":{"chin_z":66,"crown_z":245},"fit_view":"round.html","inspect":"head-blank","validate":true}
```

`head_fit.error_mm` 为实测减目标，`evaluated_error_mm` 为回装复测。超差或形检拦截不提交新模型。页面保存的 `targets.json` 可由 `argv` 传给 `generate head --fit targets.json`。更多用法见 `runtime/studio/head_blank.md`。

## 在另一台机器安装

1. 准备 DSH Web 和它使用的 pnpm、Bash、Python 3.11 或更新版本、Blender 4.5。Windows 需宿主提供 Bash 工具和 PATH 中可用的 python。Windows 独立进程模式及限制见包内 runtime/studio/windows.md。以下安装命令以 Linux 为例，Linux 实测环境为 DSH 0.4.0-rc.2、Node 24.23、pnpm 11、Python 3.12、Blender 4.5.16。按需使用的编译、隔离复验、稀疏求解和桌面功能另有系统依赖，见包内 `runtime/studio/README.md`。
2. 把 `.tgz` 和同名 `.sha256` 放到**运行 DSH 的机器**，例如 `~/.dsh/tools/morpheion-agentkit/`。进入该目录，核对摘要并取得绝对路径。保留安装包，pnpm 重装时还会读取它。

```sh
sha256sum -c dsh-morpheion-agentkit-0.0.14.tgz.sha256
realpath dsh-morpheion-agentkit-0.0.14.tgz
```

3. 在 DSH Web 打开「插件 → 添加插件 → 安装第三方插件」，粘贴上一步输出的绝对路径，确认安装。插件由 DSH 注册并启用。默认 Web 配置下，模块位于 `~/.dsh/profiles/web/node_modules/@local/dsh-morpheion-agentkit/`。如果改过 `DSH_HOME`，请替换目录前缀。
4. 新建会话，选择工作目录和「造型台」。原默认预设不变。已装同名旧版时先切回其他预设，在插件页卸载旧版，再装新版。回退时重新选用旧版包。卸载保留各项目的 `.work/morpheion-agentkit-dsh/`，其中有任务记录和证据。

### Blender 路径

默认先查环境变量，再查 DSH 运行用户的 `~/.config/dsh-morpheion-agentkit/runtime.json`，再查系统 `PATH` 和常见的 Blender 4.5 安装目录。官方 Linux 解压版通常只需让 `blender` 在 `PATH` 中可见，会自动选用随附的 Python 和 NumPy。自定义安装可按实际位置写入以下配置，使用自带解释器时可省略第二项。

```json
{
  "BLENDER": "/opt/blender/blender",
  "MORPHEION_AGENTKIT_PYTHON": "/opt/blender/4.5/python/bin/python3.11"
}
```

## 开始使用

第一句可以试「把抬臂袖口穿手、肩部出现黑线分开建清单，任务名 sleeve。先查工具和需要的输入，不改模型。」换会话后在相同工作目录说「恢复 sleeve，列出待查、未通过和证据变化的项目」。

## 可用能力

- 项目规则、时间、进度、上下文压缩，文件读写、编辑、补丁、搜索和读图，Shell、后台任务、技能、待办、提问和成果展示。看图需路由模型支持图像输入。没有修改模型、全局默认权限或其它预设。
- 子代理能力与 DSH Web 标准预设一致。`subagent` 可独立派单，`subagent_fork` 继承当前会话上下文，`list_subagent_models` 查询可选模型。`list_agents`、`send_message` 和 `wait_agent` 用于查看、沟通和等待。模型权限、并发上限和委派深度沿用宿主配置，预设不启用 `interrupt_agent`。并行建模时给各子代理分配不同的输出路径，主代理统一验收。
- 六个造型台工具通过当前 Agent 的 Bash 工具调用本地适配器，沿用 DSH 的工作目录、权限检查与取消信号。不要授予额外权限来解决缺少输入或测量拦截。超时转为后台时按返回的任务号用 `job_output` 回读。
- 普通待办供当前轮使用。建模记录留在工作目录的 `.work/morpheion-agentkit-dsh/`，默认按会话区分。传入相同 `task` 可跨会话恢复。任务 ID 限英文、数字、下划线和连字符，首次规划可给工作区内的基线文件。换基线另开任务。此目录有本地忽略规则，包含问题文本和实际报告，不能按普通缓存清理。

| 工具 | 用法 |
|---|---|
| `morpheion_agentkit_plan` | 给 `query` 或结构化 `checks`，可给 `task`、`baseline`。多个症状用逗号分开。重复同一句时按入口和子句去重，换说法会追加。仅讨论用 `preview: true` |
| `morpheion_agentkit_search` | 留空取索引，`query` 查关键词。命令、已登记专项、`blender` 和 `version` 可加 `help: true`，例如 `{"query":"inspect --delivery","help":true}` |
| `morpheion_agentkit_execute` | `argv` 逐项给座舱命令和参数，路径相对于会话当前目录。可用 `stdin` 配合 `-`，`output` 保存原始标准输出到新文件。关联复测带 `item` 或结构化清单的 `items`，命名任务同时给 `task` |
| `morpheion_agentkit_diagnose` | `reports` 给工作区内的一份或多份报告文件，或 `measurements` 给通用量测 JSON 字符串。选样用 `sample` |
| `morpheion_agentkit_review` | 给 `item`、`note`、`state`。状态可选待查、已复测、未通过、未覆盖、不适用。已复测还需关联执行成功和 `evidence` 文件列表。记录仍需人工判断是否足够 |
| `morpheion_agentkit_status` | 指定 `task` 恢复，`recent: true` 列最近十项任务，`page` 每页六项，`logs: true` 附工作区工具活动。核对登记的基线和证据文件摘要 |

检查曲面和复诊报告可用两个不同的英文命令。下列 JSON 均交给 `morpheion_agentkit_execute`，按实际输入替换文件和名称。

```json
{"argv":["surface-scan","after.blend","--object","Head","--view","-Y","--reference","before.blend","--roi-box","-50","-110","60","50","-40","165","--maps","pair-01"]}
{"argv":["report-diagnose","--report","pair-01/scan.json"]}
```

`morpheion_agentkit_diagnose` 只读报告，CLI 的旧名 `diagnose` 仍然扫描几何。关键词查询支持“曲面”“光顺”“curvature”“zebra”，详见 `runtime/studio/inspection.md`。输出包含曲率、双尺度折角热图和反射条纹。选框以世界毫米计，保留完整遮挡与邻区。升级前若要跨版本续用 D 码，先在原工作区用原版 `sculpt D_ID --recipe` 导出自足 JSON。

长输出通过「完整结果」路径回读。退出码 2 表示造型台拦截。工具试片、仅排序预筛、其它入口及单独复诊不能覆盖本项拦截。「已复测」只表示操作者按证据记录了复查，不能推断模型通过审美验收、整套动作安全或允许合回。命令和文件指纹无法自动辨认每一份外部输入是否来自试片。清单不会自动修改角色工程。

### 一次调用生成、复查和导出

在 DSH 的 `morpheion_agentkit_execute` 里直接提交下面的对象。文件名必须未占用。也可以继续传 `argv`，两种写法分开使用。

```json
{"action":"generate","type":"head","params":{"eyes":{"position":0.5},"mouth":{"width":1},"nose":{"position":0.3},"ears":{"preset":"elf","left":{"length":34}}},"inspect":"head","validate":true,"preview":"gray","export":"first.blend"}
```

把上一步成功返回的 `model_id` 填入下一次请求。已有五官时直接改量，首次在裸坯上加五官可给 `add_features:true`。

```json
{"model_id":"D_ID","adjust":{"eye_height":1,"mouth_width":2,"nose_position":0.5},"inspect":"head","validate":true,"preview":"gray","export":"second.blend"}
```

结构化请求默认返回摘要和 `full_result`。用 `summary:false` 读取常规回执，超长时仍会保存完整文件。预览看 `preview_sheet`，导出看 `model_results.project` 和 `verified`。形检失败时不继续输出。若编辑成功后输出失败，`edit_committed:true` 表示编辑已经生效，用 `resume_sculpt_id` 直接重试失败的输出，避免重复施加增量。

同一安装及工作区中，`sculpt`、`inspect`、`loft`、`generate head --reuse` 和 `export` 可使用 D 码、配方文件或生成及雕刻的成功回执。支持完整 DSH 外层 JSON 和有模型引用的摘要。保存独立配方请用 `sculpt D_ID --recipe`，把输出另存为 JSON。跨工作区或升级后请优先使用独立配方。失败回执、冲突标识和伪造缓存路径会被拒绝。

### 从专项配方开始

用 `morpheion_agentkit_plan` 预览 `{"object_type":"hair","stage":"create","preview":true}`。将首项 `starter.example_argv` 交给 `morpheion_agentkit_execute`，例如 `{"argv":["example","locks","--pretty"],"output":"locks.json"}`。选未占用的输出路径。再执行 `["plan","--recipe","locks.json","--stage","refine"]`。饰件和材质分别用 `ornament` 和 `material`。静态导出加 `--iterate` 可保留旧工程。

### 组合工程与两稿对照

给 `morpheion_agentkit_plan` 传 `{"task":"assembly","from_spec":"checks.json"}` 登记完整规格，超过 32 项自动分批。执行时传 `{"task":"assembly","bind_spec":true,"argv":["inspect","--delivery","model.blend","--spec","checks.json"]}`。有已登记的成功回执时，用 `reuse_report` 替换 `argv`，填写原 `full_result`。核对 `binding_summary.eligible_count` 和 `incomplete_count`。保留原文件路径与摘要，无需拆分规格。只选部分项目时用 `items` 替代 `bind_spec`。

按对象和限值建项用 `checks[].target`，零件间距用 `assembly_relation`。同机位两稿观察用 `visual_comparison`，复核时同时引用回执与全部对照图片。

### 图片上下文

多机位快览先读 `preview_sheet`，需要细节时打开原图。逐张复核仍应查看并引用全部 `review_images`。每阶段记录图名、观察与未解决项，旧图在上下文里变成占位后，可按原路径重新读取。实际附件保留。状态工具的 `image_context` 显示当前图片次数、按附件估算的 Base64 字节和预设预算。

仅此预设启用 `imageBudget`。默认超过 50 张或估计超过 20 MiB 时，下一步请求前尝试一次降至超限维度预算的 60%。只选择本会话已经过助手回合的旧 `read_image` 结果，跳过用户图片、继承记录、最新一批读图和已移出项。使用宿主的 `image/offload` 投影，不删文件。缺少投影或保护后仍无法满足预算时交由宿主处理。不同路由实际重编码和限额可能不同。可在源码预设里调整 `maxImages`、`maxBytes` 或设 `imageBudget: false`，不改全局路由。离线验证用 `node --test dsh-morpheion-agentkit/image-budget.test.mjs`，依赖本机 DSH 的投影与预算模块，不启动 Web 或请求模型。

### 一次测量，分别复核

用 `morpheion_agentkit_search` 传 `{"capabilities":true,"category":"topology","input":"blend"}` 找可用入口。用 `morpheion_agentkit_plan` 传 `{"task":"qa","checks":[{"category":"dimensional_accuracy"},{"category":"topology"}]}`。按返回的编号，在 `morpheion_agentkit_execute` 传同一 `task`、`items` 和 `argv`。Codex 调用还要逐次提供 `workspace`。

工程检查可用 `["inspect","--delivery","model.blend","--spec","checks.json","--next"]`。逐项核对 `bindings` 中的 `eligible` 和 `missing_evidence`，确认后逐项 `review`。规格只写高度时，拓扑仍缺证据。用 `summary: true` 取摘要，按 `full_result` 取完整回执或把 `report_argv` 传回执行工具分页。超长清单可从 `envelope_file` 或 `full_result` 取回。

执行 `["audit","--sessions"]` 查看工作区内的命令记录，`["audit","--session","latest","--bottlenecks"]` 查最近一组。记录在 `.work/morpheion-agentkit-dsh/.activity/`，默认按宿主会话分组，跨会话恢复同一任务也会单独计数。可设 `MORPHEION_AGENTKIT_LOG=0` 关闭。预览不写清单或日志。

## 从源码制作发行包

在源码仓库根运行以下命令。构建需要 Python、npm 和能运行造型台的 Python 环境。也可在 `dsh-morpheion-agentkit/` 下执行 `npm run bundle`。标准 `npm pack` 通过 `prepack` 生成运行文件，以下脚本还会逐项校验并生成 SHA-256。

```sh
python3 -B dsh-morpheion-agentkit/pack.py
node dsh-morpheion-agentkit/test.mjs
```

分发 `dsh-morpheion-agentkit/dist/` 中的 `.tgz` 和 `.sha256`。构建会重新生成独立工具包，检查技能引用、归档清单、文件摘要和本机路径。更改发行内容时递增 `package.json` 版本，避免覆盖已安装的同版文件。

用户可以把多个词放在一次搜索中，例如 `曲面 光顺 zebra curvature`。查看 `search_ranking` 里的命中顺序。`inspect --delivery MODEL.blend --list` 保留 `mesh_candidates`，同时提供 `mesh_inventory` 的世界毫米尺寸和包围盒。长清单摘要显示到小数点后四位，通过 `full_result` 或 `report_argv` 指定索引取完整值。

用 `["generate","head","--list-ears"]` 查四种耳型、数值范围和轮廓模板。可直接执行 `["generate","head","--features","on","--ear-preset","elf","--ear-length","36","--eye-height",".5","--nose-position",".3","--mouth-width","1","--inspect","head","--validate"]`。左右耳可用 `--ear-left` 和 `--ear-right` 分别传 JSON，`--ear-outline` 接 20 点轮廓文件。用 `sculpt D_ID --eyes off --ears off` 临时关闭，传 `on` 恢复。检查 `ear_surface` 的左右耳根和耳前折角、最小厚度、背隙与缺测项。

搜“参数化 头坯”或 `generate head`。给 execute 传 `["generate","head","--list"]` 查可用脸型和参数。脸型只提供初值，可用短横线选项直接指定参数，选择旧曲线用 --crown-profile legacy，例如 `--head-basis 1 --face-height-scale .72 --midface-height -3 --chin-width-offset .6`。降顶用 `--model-crown -10 --forehead-height -10 --crown-follow .6`，查 `head_blank.vault_outline` 复核后枕转角。大幅缩脸建议用 `--multiplier 2`，先测裸坯再加五官。传 `["generate","head","--preset","chibi","--multiplier","2","--inspect","head-blank","--validate"]` 生成并测量。把成功回执保存到 `blank.json`，用 `["sculpt","blank.json","head","--inspect","head"]` 加五官。具体范围见随包 `runtime/studio/head_blank.md`。

`sculpt INPUT head --style stylized` 适合小鼻、浅颏唇转折的形检。先调比例，再用 `sculpt D_ID --smooth below-lip 6 .35 --passes 4 --style stylized`。同一头坯已有平滑笔时，可在调整比例的命令加 `--reanchor`，回装失败保留原件。首次形检失败可用 `resume_sculpt_id` 和 `retry_argv` 重新开始。只用成功结果的 `sculpt_id` 接续。桥接错误 JSON 带 `exit_code=1`、`error_code` 和 `error_message`，与返回 2 的测量拦截区分。获取原始输出时同时检查进程返回码。

Linux 开发机可另跑 `python3 -B dsh-morpheion-agentkit/head_test.py`。使用已构建的运行包在隔离目录中验证头面续雕、自动摘要、英文笔刷、重放和撤回。可传 `--bundle` 指定已安装插件目录。摘要会保留 `sculpt_id` 与 `model_results.sculpt_id`。失败时查看 `resume_sculpt_id` 和 `model_failed`，不把旧码当成本次产物。

集成测试在当前用户主目录创建独立临时 HOME 和回环 Web 服务，调用原生插件管理器检查、安装和卸载本地包。测试覆盖标准预设隔离、六个专用工具、十五项基础工具、六项子代理工具与标准预设的接口对照、离线创建和续接子代理、技能加载、Blender 放样求值、轮廓超差拦截、跨会话恢复和证据失效。全程只用通用样件，无需模型账号。非默认安装可设 `DSH_INSTALL` 指向 DSH npm 包根目录。在接收机上可用已安装的 `node ~/.dsh/profiles/web/node_modules/@local/dsh-morpheion-agentkit/test.mjs /绝对路径/插件.tgz` 独立复验。

### 本仓库旧链接迁移

原开发版使用 `link:`。本仓库附带的 `install.py` 用于迁移采用 hoisted 布局且锁文件一致的旧 Web 配置，额外需要 PyYAML。构建后在仓库根执行 `python3 -B dsh-morpheion-agentkit/install.py install` 预检，追加 `--apply` 写入。它保留选择顺序和其他插件，将发行包放到 `$DSH_HOME/tools/morpheion-agentkit/`，变更前的清单和锁文件存入 `$DSH_HOME/morpheion-agentkit-backups/`。若已在运行的进程仍缓存旧路径，重启 DSH Web 后生效。接收方直接用插件页安装即可。
