# 造型台整合与复验

可选的 Blender 侧栏由[Blender 插件仓库](https://github.com/callvesper/morpheion-blender-addon)独立维护，采用 GPL-3.0-or-later。请从 [Releases](https://github.com/callvesper/morpheion-blender-addon/releases/tag/4.5-0.0.1) 下载。联测时将 `MORPHEION_AGENTKIT_ADDON` 设为主插件 ZIP 的绝对路径。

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

`./cli help --verbose` 给出命令、示例步骤、验证目录。各步骤的内置试片互相独立。处理自己的模型时应提供同一组实测输入。人体建议可单独用 `./figure/cli` 和 [人体结构建议 ZIP](https://github.com/callvesper/morpheion-blender-addon/releases/download/4.5-0.0.1/figure-guide-4.5-0.0.1.zip)，建模插件为 [造型台主插件 ZIP](https://github.com/callvesper/morpheion-blender-addon/releases/download/4.5-0.0.1/morpheion-blender-4.5-0.0.1.zip)。两者均不查找角色。

关节动作先用 `./cli plan joint` 与 `./cli plan joint-cases` 查对应结构，再用 [分区验收](overlap.md) 读取同姿轨迹。用 `./cli verify overlap` 复验正例和弯管、塌陷、过平三个反例。

## 按读数选择下一步

[结构化诊断](diagnosis.md) 优先读取已有的测量报告。用 `./cli plan --report report.json`，也可在测量命令末尾加 `--next`。其它系统用 `./cli plan --schema` 查通用量尺和数据单位。缺测与越界分列。未取样时用文字查询首测方法，取得数据后重新诊断。

## 实模试修

给定三角网格和局部中心时，用 [preview --rank](rank.md) 在原网做保护和目标预筛。可选数值权重调整复验次序。加 `--validate` 用临时形态键验证当前姿势，加 `--visual` 分别查看提案和回读结果。用 `./cli plan surface-rank` 查看步骤。

用 [preview --fit](local_fit.md) 按区比较目标、独立反例、分层读数、保护和撤回。默认按局部规模和误差预算选择代理密度并输出数值。修改单个姿势后用 `--resume`。需要三向对照页的调用方加 `--visual`。命令、常用 Python 求解与复核的本机记录由 `./cli status --log --days 2` 汇总。

## 采集与盲评

[dataset](dataset.md) 读取指定的静态网格或 `body --capture` 输出的 `faces.npz`。先用 `dataset inspect` 查编号和摘要，再用 `dataset collect` 记录归一化测站并生成符合条件的盲评对照。所有分组集中检查后，用 `dataset export` 复读实物并核对人工选择。自动试修结果不作偏好标签。

## 报告重放

在可写空目录保存报告，以下示例使用本安装缓存。比较四组方案时，求值数据与方案按同一姿势顺序关联，选中后复用该方案读数。导出仍须冷开检查。

```sh
./cli plugins  # 查看独立插件下载与联测指引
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
./cli stop
```

Python 需带 NumPy。上述命令只用独立试片。目录共 79 项，46 个自测名含 1 个共享用例，58 个复验名。独立检查不代表全部桌面交互、连续碰撞或人物观感通过。
