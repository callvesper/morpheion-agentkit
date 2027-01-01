# 迭代中的三视图

调整轮廓、体量、配色区域或遮挡时，先从同一份几何生成三视图。要比较真实材质、透光、反射、投影或灯光时，再使用 Cycles。快览需要 Linux、带 NumPy 的 Python、Blender 4.5 和 g++，无需显示器、EGL 或 CUDA。首次运行用 g++ 编译随包的光栅化内核，后续按源码和编译器复用。

## 直接运行

从仓库根目录执行，输出目录必须是新目录。

```bash
./studio/cli loft studio/samples/knob.json --quick --gray --output shape-01
./studio/cli export studio/samples/knob.json knob.blend --verify
./studio/cli views --quick knob.blend --output assembly-01
./studio/cli stop
```

- `loft` 沿用按需启动的空场景后台。每次先进行网格求值，直接使用当前放样和装饰物的求值结果。已有命令也可在 `--render` 后加 `--quick`。保留保护提示和回位检查。
- `views --quick` 在单独的 Blender 进程中只读冷开指定工程，关闭自动运行脚本，一次取出当前帧的网格再画全部视角。只打开可信文件。不会把工程加载到放样后台，不重存工程。
- `images` 列出 PNG 的路径。默认三张独立的 640 × 800 图，按正面、斜面和侧面排列，随图保存 `result.json`。省略 `--output` 时使用造型台本地缓存里的新目录。带 `--output` 的放样快览也会保留后台生成的缓存副本。
- 两个及以上机位同时返回 `preview_sheet`。总览图从本次光栅结果排版，按 `images` 顺序从左到右、从上到下，`sheet_columns` 给出每行的机位数。对照时同一格内左参考、右当前。长边至多 1536 像素，像素总数至多 1536 × 1024。可先用一张图查大形，再打开重点原图。总览可能缩小细节，不能代替 `visual_comparison` 所需的各张原图。单机位保持单图输出。
- 模型代理通过执行工具的 `argv` 传同样的参数，例如 `["views","--quick","model.blend","--output","pass-02"]`。输入是工程文件路径。不要把命令行可执行文件名放进数组。

### 同机位比较

```bash
./studio/cli views --quick after.blend --reference before.blend --size 512 640 --angles '[[0,0],[-45,0],[-90,0]]' --output compare-01
./studio/cli loft after.json --quick --reference before.json --gray --output compare-02
```

使用 `--reference` 时，按参考几何确定中心和统一比例。每张图左侧是参考，右侧是当前稿。若两稿的位置、朝向或物理尺度尚未对齐，先配准再比较。两份工程各冷开一次。

| 选项 | 含义 |
| --- | --- |
| `--angles` | 1–8 组角度，每组为偏航、仰角，单位度。沿用放样的物体转角，0° 正面，−90° 从 +X 看。与 `dataset render` 的相机偏航符号相反。 |
| `--size W H` | 每张单稿的宽高各 64–2048 像素，所有机位合计每稿最多 12 × 1,048,576 像素。 |
| `--gray` | 使用统一灰色材质，减少配色对观察曲面转折的影响。 |

快览按视口依赖图取样，使用可见网格、近似基色、正交相机和深度缓冲。不会求值贴图、透明度、实例或仅在渲染时生效的细分，不重建原场景灯光。几何按三角面重算平滑法线。未定义物理单位时按场景比例换算并标记 `assumed_unit_scale`。如果自动执行脚本被拦截，工程记录会标记 `autoexec_blocked`，依赖脚本的姿势要另验。提供 `--reference` 后出现裁切或画面为空时返回 2，另查 `frames[].measurements`。快览的 `preview_only` 始终为 true，不能替代交付验收、正式光影复核或实测回执。

## 在 DSH 或 Codex 登记视觉对照

用 `visual_comparison` 记录两稿的轮廓、遮挡和转折。以下参数分别传给 `morpheion_agentkit_plan` 和 `morpheion_agentkit_execute`，把 `F1` 换成规划返回的项目编号。两份工程需要是不同版本，输出目录需要是新目录。

```json
{"checks":[{"category":"visual_comparison"}]}
```

```json
{"item":"F1","argv":["views","--quick","after.blend","--reference","before.blend","--gray","--angles","[[0,0],[-90,0]]","--output","compare-03"]}
```

1. 检查 `full_result` 对应的执行回执，逐张查看 `images` 中的左右对照。默认三视图也可直接用。单张预览仍可用于局部观察，登记多角度对照至少要有两个不同观察方向。出现 `multiple_directions` 时，请补一个新方向后在新目录重新出图。
2. 调用 `morpheion_agentkit_review` 时，在 `evidence` 中引用这次执行的 `full_result` 以及实际查看过的全部对照 PNG。在 `note` 里描述各角度观察到的变化、残留问题和取舍。没有看完时保留待查。工具校验文件来源和一致性，无法确认复核人实际看图或认同某个设计。
3. `preview_report_sha256` 关联到同目录的 `result.json`。它记录左右工程摘要、共用相机、角度、每侧覆盖和逐图摘要。工程、对照记录或图片改动后要重新取证。裁切、任一侧无前景或工程脚本被拦截时，先排查构图与姿势。该项始终保留 `preview_only`，数值表面复核另用 `surface_quality`。

## 放样的 Cycles 出图

```bash
./studio/cli loft studio/samples/knob.json --render --gray --samples 4 --angles '[[0,0],[-40,0],[-90,0]]'
```

默认 `--device hybrid`，每次出图前查询在线 CUDA 设备和 CPU。有 RTX 3060 时优先使用该型号，其它 CUDA 显卡也可用。设备不全或渲染失败会停止，不自动切换。需要斑马条纹、曝光、补光、局部机位、精确取面或原材质时，继续使用该路径。默认采样仍为原材质 48、灰模 24、斑马 12。显式 `--samples N` 接受 1–4096，较低值会增加噪点。

在允许纯 CPU 渲染的无显卡机器上可显式选择以下命令。

```bash
./studio/cli loft studio/samples/knob.json --render --device cpu --samples 4 --gray
```

`--device` 和 `--samples` 均只影响本次 Cycles 请求，不可与 `--quick` 混用。渲染记录包含设备列表、`render_policy` 和 `render_samples`。如项目有指定硬件要求，按该项目规则选用。

## 复盘

`audit --session latest --bottlenecks` 中的 `quick_views` 为输出机位数，`raster_ms` 包括绘制和 PNG 写入，首次还包括内核编译。工程冷开和网格求值另计。对比迭代耗时要从启动命令计到图像落盘。检查相同视角、输出分辨率、模型和设备，并区分首次与后续运行。
