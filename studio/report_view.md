# 分层查阅已有报告

`report` 在本机只读分析显式指定的 JSON，不运行 Blender、不执行报告内的建议，也不打开报告指向的其他资源。使用 `plan --report` 可根据支持的测量类型另行诊断。查看结果不会使原任务通过验收。

在仓库根目录运行。下面的命令读取自带配方，可直接验证分层、数组分页和完整取回。

```sh
./studio/cli report studio/samples/knob.json
./studio/cli report studio/samples/knob.json --level detail --pointer /cross_sections --limit 3
./studio/cli report studio/samples/knob.json --level detail --pointer /cross_sections --offset 3 --limit 3
./studio/cli report studio/samples/knob.json --level raw --pointer /cross_sections/3
```

| 层级 | 返回内容 |
|---|---|
| `summary`（默认） | `summary.root` 为根概况，`keys` 提示可继续展开的键，`items` 摘录已有状态、问题、建议、测量和产物路径。每条都有相对于所选子树的指针。 |
| `diagnostic` | 从所选子树逐页列出匹配的状态、指标、异常、建议和产物。只展示已有字段，不推断修形是否成功。 |
| `detail` | 按文件顺序展开一层。对象与数组显示类型和长度，继续用指针查看内容。 |
| `visual` | 列出报告中原有的图片引用，包括文件清单中的图片键。`references_only` 表示不读取、不核实路径是否存在、不重新出图。 |
| `raw` | `data` 为原始 JSON 值。保持标准 JSON 解码后的类型、Unicode 值、数组顺序和完整内容，不分页也不截断。遇到无法通过 CLI 别名无损往返的键时，`data_encoding` 为 `json-text`，用标准 JSON 解析器再解码一次 `data`。不保留源文件排版。 |

## 读取指标及前后变化

把文件名换成自己的报告。以下路径以 `inspect --delivery` 的尺寸结果为例。

```sh
./studio/cli report after.json --level diagnostic
./studio/cli report after.json --pointer /dimensions/height --level detail
./studio/cli report after.json --pointer /dimensions/height/actual_mm --level raw
./studio/cli report after.json --compare before.json --pointer /dimensions --limit 10
./studio/cli report after.json --level visual
```

- `--pointer` 使用源文件的原始键，空指针代表根。按 RFC 6901 将键内的 `~` 写成 `~0`、`/` 写成 `~1`。数组序号从 0 开始。摘要以外的指针均从根开始。
- `--compare BEFORE.json` 在同一指针对比两个文件，返回 `level=changes`。按键和数组下标比较，列出 `added`、`removed`、`changed`。新增或删除整棵子树时只列根差异。可用 `raw` 在对应文件取回。数组顺序或坐标系变化时请先检查样本对应关系，差异不代表改善或退化。
- 每页默认 20 项，`--limit` 允许 1–100 项。以 `next_offset` 作为下一页的 `--offset`，其为 null 时结束。只给分页参数时启用 `detail`。页内另有限长，可能提前换页。长文本以 `truncated` 提示预览，原文请用 `raw`。分页间应核对 `source_sha256` 和比较时的 `before_sha256`。
- 摘要最多检查 8,192 个节点，`scan_limited` 表示扫描未结束，`omitted` 表示存在未列出的条目。摘要按字段名摘录，未出现的指标不能视为零或合格。原报告必须是显式指定、非链接的常规 `.json`，每份最大 64 MiB。解析时拒绝重复键和非有限数值。大型报告优先按指针和分页读取。

在 `studio/` 目录运行 `python3 -B -m unittest -q report_view_test` 验证读取、分页、差异和原值往返。
