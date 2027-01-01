# 复盘工具调用成本

命令行日志适合检查本机求值、拦截和重复请求。DSH 导出适合清点一次对话调用了哪些宿主工具。两者有嵌套关系，分开读取，不能相加。以下命令在仓库根运行，不需要启动 Blender。

## 按会话查看

```bash
export MORPHEION_AGENTKIT_SESSION=baseline
./studio/cli plan loft
./studio/cli help loft
export MORPHEION_AGENTKIT_SESSION=candidate
./studio/cli plan loft

./studio/cli audit --sessions
./studio/cli audit --session latest --bottlenecks
./studio/cli audit --compare baseline candidate --days 2
```

上面的两组命令只示范如何分组。做性能对照时，请在相同输入、运行模式和质量要求下各跑一次完整任务。单看耗时或调用量无法说明质量。

- 用 `MORPHEION_AGENTKIT_SESSION` 指定分组标签。记录中只存摘要。未设置时按父进程和本地日期分组，跨终端或频繁切换父进程时请显式设置。PowerShell 用 `$env:MORPHEION_AGENTKIT_SESSION = "baseline"`。
- `--session` 接受分组标签或 `--sessions` 返回的匿名 ID。默认选择窗口中最近有活动的会话。窗口默认 7 个本地自然日，用 `--days` 选择 1–366 天。`--sessions` 列最近 100 组。`--compare A B` 的 `delta` 为 B 减 A。
- 默认读取工具安装目录下的 `.work/activity/`，设置 `MORPHEION_AGENTKIT_LOG_DIR` 可换用当前项目的本地目录。指定目录需可写。设置 `MORPHEION_AGENTKIT_LOG=0` 只关闭写入。日志写入失败不会中断建模。
- `audit` 和 `status --log` 本身不追加记录。历史行没有会话字段时计入 `scan.legacy_events`，仍可通过 [status --log](local_fit.md#自动日志) 读取按日汇总。进程内 API 计数可能嵌套，不加入本报告。

### 如何读结果

`totals` 和 `tools` 给出整体与逐工具统计。`--bottlenecks` 另列累计耗时、错误和重复次数各自最高的五个工具。

| 字段 | 含义 |
|---|---|
| `calls`、`completed` | 观测到的调用和结束数。窗口外的开始或结束、仍在执行的任务、异常中断均可能造成缺口。 |
| `errors`、`blocked` | CLI 退出码 1 和 2。拒绝越界操作可能符合测试预期。 |
| `repeated`、`after_failure` | 同一会话内再次使用完全相同的参数，以及上次相同参数执行失败或被拦截后的重试。不会读取文件内容或标准输入判断是否相同。 |
| `measurements` | 仅汇总回执中存在的计数，如后台启动、明确复用、冷开、网格规模、检查项及未识别子句。顶点和三角面按报告累计，不是唯一网格规模。 |
| `fit` | 局部试修的新算、复用、回读和候选拦截等计数。 |
| `duration_ms` | 记录的执行耗时总和，不包括解释器启动与宿主排队。 |

## 只读核对 DSH 导出

```bash
./studio/cli audit --dsh session.zip --bottlenecks
./studio/cli audit --dsh session.v4.jsonl
```

只读取明确传入的 DSH v4 文件或 ZIP 根目录内唯一的 `session.v4.jsonl`。单文件和指定成员上限均为 128 MiB，单行上限 8 MiB，最多处理十万项调用。不会解压附件、执行命令或输出工具参数、会话正文、推理内容和路径。未知工具统一显示为 `other`。

- 按 `tool/call` 和 `tool/result` 的调用 ID 配对。每次 Bash 批处理计一次，内部子命令不另计。`errors` 仅按回执的 `isError` 统计，不能判定子命令是否成功。
- `tool_wait_ms` 是调用至回执的时间区间并集，排除并行等待的重复部分。`elapsed_ms` 是首次回合开始至最后一次回合结束的跨度，多轮会话包含用户等待。没有时间边界时为 null。
- `usage` 只累加消息顶层提供的用量字段。缓存读取可能在多轮反复计入，不能直接当成独立上下文或实际账单。
- 有图片移出或预算失败时，`image_context` 统计 `events`（移出批次）、`offloaded`（移出图片次数）、`budget_failures`（宿主报告超限的尝试）及 `next_input_tokens`（移出后下一条助手回包记录的输入量之和）。同一步多次移出只统计一次回包。缺少的计数未观察到，不能从相邻请求直接推算节省的费用。
- `unfinished`、`missing_starts`、`scan` 分别提示未配对调用、孤立回执、重复项或损坏行。重复 ID 保留第一条。相同工具、相同序列化参数的请求摘要仅在内存中用于统计重复。
