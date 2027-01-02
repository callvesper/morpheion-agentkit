# 造型台整合与复验

可选的 Blender 侧栏由[Blender 插件仓库](https://github.com/callvesper/morpheion-blender-addon)独立维护，采用 GPL-3.0-or-later。在插件仓库运行 `python3 -B build.py` 构建安装包。联测时将 `MORPHEION_AGENTKIT_ADDON` 设为主插件 ZIP 的绝对路径。

从仓库根运行 `./studio/cli help`。下文命令在 `studio` 内执行。目录、可执行文件、命令、选项与随包样例均用 ASCII。中文说明、控制名、角色自有路径和 JSON 数据字段保留原意。已有 JSON 不做批量字符串替换。

[工具索引与侧栏](discovery.md)覆盖各工作台命令、常用子命令和对应复查。用 `./cli help --index` 取短目录，`./cli help --index 减面` 查具体输入。单项帮助的大型配方用 `--verbose` 展开。文字规划中的实模模板和试片分列。

默认 `./cli init` 提供通用建模步骤，`./cli init character` 进入角色流程。Blender 侧栏在「从头起稿」中选择同一套流程。人体建议是独立的可选插件。

新项目的 `progress.json` 记录 `workflow`，取值为 `general` 或 `character`。读取清单时以声明为准，拒绝混用阶段。旧版生成的角色清单、含角色阶段的旧清单和 `init --done head` 仍走角色流程。没有标识和阶段的空清单默认按通用项目解释。可用 `init character --manifest progress.json` 明确指定。只读清单，不改写旧记录。

| 工作台 | 问题 | 入口 |
| --- | --- | --- |
| geometry | 放样、截面变形、修形、衣片与附件 | `./cli plan section-fit` |
| diagnostics | 找到异常并检查邻环、固定区 | `./cli help diagnostics` |
| dynamics | 区分静态、蒙皮和补形 | `./cli plan dynamic-fit` |
| topology | 调整布线、补点、迁移和回传 | `./cli help topology` |
| anatomy | 测量与比例参考 | `./cli figure list` |
| engineering | 起稿、工程、材料与取证 | `./cli help engineering` |

`./cli help --verbose` 给出命令、示例步骤、验证目录。各步骤的内置试片互相独立。处理自己的模型时应提供同一组实测输入。人体建议可单独用 `./figure/cli` 和 [人体结构建议 ZIP（源码构建）](https://github.com/callvesper/morpheion-blender-addon)，建模插件为 [造型台主插件 ZIP（源码构建）](https://github.com/callvesper/morpheion-blender-addon)。两者均不查找角色。

关节动作先用 `./cli plan joint` 与 `./cli plan joint-cases` 查对应结构，再用 [分区验收](overlap.md) 读取同姿轨迹。用 `./cli verify overlap` 复验正例和弯管、塌陷、过平三个反例。

## 后台生命周期

Linux 下，`help`、`plan`、`inspect --delivery --example` 不启动 Blender。`status` 只探测当前环境。默认在首次需要场景求值时启动空场景后台，也可用 `start` 显式预热。相同安装目录、用户、运行目录、PID 与用户命名空间中的后续命令复用后台。不同沙箱若换了命名空间，会各自按需启动。跨进程的本地样件缓存仍加锁串行写入。

空场景后台在接收首条任务前探测环境。通过 `start`、首次 `loft --validate` 或 `status` 查看 `runtime_environment`。只读冷开验收、工程导出和工程快览也返回环境信息。普通热复用不重复附加整份报告。

- `status` 自身不启动 Blender。无报告时返回 `probe_state=not_probed`、`next_argv` 和 `disable_userns_mount`。有报告时 `active` 表示来自运行中的后台，`cached` 表示复用近期结果。
- Linux 上只读查询 `/proc/sys/user/max_user_namespaces` 所在挂载点。`read_only` 只是预警。首次实测后查看 `runtime_environment.cpp.disable_userns` 和 `issues`。`BWRAP_DISABLE_USERNS_READ_ONLY` 表示该路径写入受只读限制，`BWRAP_DISABLE_USERNS_DENIED` 表示访问受限，`BWRAP_DISABLE_USERNS_UNSUPPORTED` 表示选项不支持。工具始终保留 `--disable-userns`，不写宿主机配置。

- `cpp.ready` 表示固定小程序已在与 `generate` 相同的限制下编译并运行。结果最多缓存 15 分钟，`refresh` 在已有后台重新检测。编译阶段不挂载 `/proc`，保留命名空间、资源限制和求值时的系统调用过滤。实际源码仍要独立通过编译、运行和几何检查。
- `devices` 记录实际枚举的 CUDA 和 CPU 设备。探测不渲染、不确认剩余显存。正式渲染仍逐次核实。快览的 `quick_preview.checked` 为 `prerequisites`，只查前置条件。
- 如果容器禁止隔离，按 `issues` 处理或用 `example knob` 查看截面格式，分件执行 `loft recipe.json --validate` 和 `export recipe.json part.blend --verify`，再组装。普通截面配方不能直接传给 `sculpt`。

- `status` 返回 `model_worker`。两次执行 `loft samples/knob.json --validate` 可比较 `process_id`、`launch_count` 和 `request_count`。正常冷启动后首次为 1，复用时为 0。不同沙箱的 PID 数字可能相同。
- `stop` 仅停止当前环境可核验的后台，操作前复核对端 PID。身份不符时不发送停止或写入请求，已发出的操作不会自动重放。升级前请在旧环境先执行旧版 `stop`。新版不接管旧版的套接字。
- 默认等待连接空闲 1800 秒后退出。启动前可用 `MORPHEION_AGENTKIT_IDLE_SECONDS` 设置秒数，0 表示不按空闲时间退出。不会中断正在求值的请求。已有会话需停止再启动以应用新设置。
- 套接字优先放在 `XDG_RUNTIME_DIR` 的用户私有子目录。路径过长、目录缺失或只读时尝试短路径 `/tmp`，继续核验所有者和权限。若收到 `WORKER_*` 错误，检查 `error_code` 和 `recovery`。避免对其他环境的进程执行手动清理。
- `MORPHEION_AGENTKIT_ISOLATED=1` 适用于无常驻后台的环境。每条命令首次求值时才启动私有进程，复合操作内部复用，命令结束后退出。跨命令不保留套接字。Windows 默认采用该模式。
- [工程导出](standalone_export.md)的另存与回读、[交付验收](delivery_check.md)的冷开各用独立进程。可复用的空场景后台不会加载用户工程。`preview --fit` 的按输出目录试修后台仍由其专用状态和停止命令管理。

可在 `studio/` 用带 NumPy 的 Python 执行 `python3 -B -m unittest -v worker_lifecycle_test`。实际跨命名空间验证还需要 Linux、Blender 4.5 和 bubblewrap。

## 按读数选择下一步

[结构化诊断](diagnosis.md) 优先读取已有的测量报告。用 `./cli plan --report report.json`，也可在测量命令末尾加 `--next`。其它系统用 `./cli plan --schema` 查通用量尺和数据单位。缺测与越界分列。未取样时用文字查询首测方法，取得数据后重新诊断。

无实测时可按[检查类别与已有输入](intent_plan.md)筛选能力。DSH 和 Codex 的[逐项复核](task_evidence.md)共用实测回执，已保存结果可[分层读取](report_view.md)。[按会话复盘](audit.md)将宿主等待与命令执行分开统计。

## 实模试修

给定三角网格和局部中心时，用 [preview --rank](rank.md) 在原网做保护和目标预筛。可选数值权重调整复验次序。加 `--validate` 用临时形态键验证当前姿势，加 `--visual` 分别查看提案和回读结果。用 `./cli plan surface-rank` 查看步骤。

用 [preview --fit](local_fit.md) 按区比较目标、独立反例、分层读数、保护和撤回。默认按局部规模和误差预算选择代理密度并输出数值。修改单个姿势后用 `--resume`。需要三向对照页的调用方加 `--visual`。命令、常用 Python 求解与复核的本机记录由 `./cli status --log --days 2` 汇总。

## 采集与盲评

[dataset](dataset.md) 读取指定的静态网格或 `body --capture` 输出的 `faces.npz`。先用 `dataset inspect` 查编号和摘要，再用 `dataset collect` 记录归一化测站并生成符合条件的盲评对照。所有分组集中检查后，用 `dataset export` 复读实物并核对人工选择。自动试修结果不作偏好标签。

## 报告重放

在可写空目录保存报告，以下示例使用本安装缓存。比较四组方案时，求值数据与方案按同一姿势顺序关联，选中后复用该方案读数。导出仍须冷开检查。

```sh
./cli plugins  # 查看独立插件构建与联测指引
./cli weights --compare --example --quiet > run.json
./cli weights --compare --report run.json --quiet > replay.json
cmp run.json replay.json
./cli rig --report run.json --baseline --quiet
./cli rig --report run.json --project --quiet
./cli weights --inverse --example --quiet > inverse.json
./cli weights --inverse --report inverse.json --quiet
./cli stop
```

`--report -` 接收标准输入。重放只读取当前安装发布的摘要文件，检查内容与文件名匹配。换目录或清缓存后请重新提供原始输入。未产生候选时可复查原始输入，不能导出缺失的候选。显式输入与回放共用原检查。报告不能证明发送者身份。

## 维护与迁移

- 执行 `python3 -B inventory.py > inventory.json` 索引交付文件、Python 函数、静态导入、延迟加载模块和 C++ 具名定义。C++ 只做文本索引。重复项按至少六行且参数和函数体语法树一致计算，不包含语义近似实现。
- 统一多边形角点和边索引、稀疏形态求值、逐姿目标对齐、保护区检查、骨架量测、四种衣片的复原检查。验证原有曲面贴合与角色边界，未引入新求解器。
- 迁移前基线为 `e24f5e72`。旧启动文件和无版本号的独立包已移除。回退源码和旧缓存仅供隔离复查。仓库内见 `quarantine/README.md`。新工具只在自身目录建立 `.work`，旧短码和旧报告不会自动导入。旧版历史脚本需要原版本环境。
- 生成和核验都会从临时目录试运行独立包的索引、规划、排序和复诊。发行前运行 `python3 -B release.py` 和 `python3 -B release.py --check`。把 `release/morpheion-agentkit-0.0.1.zip` 解压到新目录，重新检查命令与示例。插件与模型工程分别发布。

## 验证范围

```sh
python3 -B interface_test.py
./cli test
./cli verify
./cli verify protect
./cli verify surface --quiet
./cli verify rig --project --quiet
./cli verify weights --project --quiet
./cli verify compare --sample --quiet
./cli test character
./cli verify character
./cli stop
```

Python 需带 NumPy。上述命令只用独立试片。目录共 84 项，47 个自测名含 1 个共享用例，59 个复验名。独立检查不代表全部桌面交互、连续碰撞或人物观感通过。

`test character` 跑轮廓、观测、眼口、身体和投影规则等合成快检；`verify character` 另跑需要 Linux、g++、Blender 4.5 和系统 Python + Pillow 的独立冷开组。两组互补，不读取已有角色。回执按组列出用例数、耗时和未完成或失败的用例；跳过不算通过。可在本目录用带 NumPy 的 Python 执行 `python3 -B -m unittest -v 用例名` 定位。汇总通过仅表示工具试片达标，不是角色验收。
