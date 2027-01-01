# 曲面扫描与光顺复查

看几何用 `surface-scan`，读测量报告用 `report-diagnose`。旧 CLI `diagnose` 保留曲面扫描功能。旧 DSH `morpheion_agentkit_diagnose` 仍用于报告复诊。DSH 中可直接给 `morpheion_agentkit_execute` 传下列命令的参数数组，省略 `./cli`。查目录用 `search` 搜“曲面”“光顺”“curvature”“zebra”“inspect_surface.scan”，或查 `help surface-scan`。

## 先查裸坯

[参数化头坯](head_blank.md) 用 `inspect FILE head-blank --validate` 检查定长斜截线、颏底、颏侧斜向内凹和双侧下颌跳变。添加五官后再用 `inspect D_ID head`。灰模快览对主光明暗分界使用平滑过渡，折角和曲率仍直接从网格采样。

## 复查雕刻后的 Blender 工程

以下命令从 studio 目录运行。名字、工程路径和选框按实际输入替换。先用 `--list` 确认对象名，输出目录须为新目录。

```bash
./cli inspect --delivery after.blend --list
./cli surface-scan after.blend --object Head --view -Y --maps scan-01
./cli surface-scan after.blend --object Head --reference before.blend --view -Y --roi-box -50 -110 60 50 -40 165 --maps pair-01
./cli report-diagnose --report pair-01/scan.json
```

- 工程在禁用自动脚本的独立 Blender 进程中只读冷开，读取保存时当前帧、当前活动场景与视图层。仅查 `--object` 指定的可求值网格。报告附文件 SHA-256、对象名、帧、单位及求值点和三角面数。原件哈希若在读取时变化会拒收。原始网格与基础形态键相差超过 0.0001 mm 会提示，查 `mesh_basis_delta_mm`。这只说明两者不同，需另看最终求值面。对于二次雕刻和修改器效果，请直接给保存后的工程。报告中的点号属于当前求值网格，不能直接用作原始控制笼点号或 D 码。
- 处理上限为每件 50 万顶点、100 万三角面。遮挡按所选件完整几何分批计算，不计其他物体。指定 `--view` 时排除本件遮挡，可选 X、-X、Y、-Y、Z、-Z。未指定时扫描所有朝向，出图默认从 -Y 看。
- `--roi-box xmin ymin zmin xmax ymax zmax` 使用世界毫米闭区间，只限制测量中心点。保留框外遮挡、法线、邻接和两环、三环支持。拓扑统计仍属整个对象。框内没点会报错，框内全遮挡或受保护时不会判通过。版本与选框、视向、保护条件和几何绑定，工程还绑定源文件、帧和对象。用相同条件追加 `--query 版本/J1` 查候选。选区切开同一折痕时，组号和组数可能改变。
- `--reference` 支持配方、D 码或另一份已配准工程。对照工程默认取同名物体，改名后可另传 `--reference-object NAME`。两稿用同一世界区域和机位，报告 `surface_comparison` 给出前后覆盖、角度峰值、95 分位、曲率均方根和差值。只有点数与三角索引完全一致才列逐点差异，仍须确认材料点序未变。重拓扑后只比较各自区域统计和图像，采样密度变化会影响读数。
- `--maps 新目录` 保存 `curvature.png` 有向曲率、`crease.png` 折角热图、`zebra.png` 反射条纹和 `overview.png` 总览。前后对照左为参照、右为当前。灰色为缺测、紫色为保护、蓝灰为框外。条纹由几何法线计算，着色材质另用 `loft D_ID --render --zebra`。数值报告 `scan.json` 可独立复诊，`result.json` 列出相机、图例和文件摘要。图上像素数与网格测点数分开记录。
- 退出码 2 仍会保存可用报告和图，表示有候选、缺测、拓扑异常或需复核的提示。先查覆盖和相邻截面，勿将牙缝、唇线、设计硬边等自然转折视为自动修复目标。仅扫描不会自动修改模型、执行试修或完成验收。

## 检查独立配方

以下命令使用独立试样。

```bash
./cli generate samples/jaw.cpp --params '{"crease_angle":5,"model_offset":3}' | ./cli diagnose - --validate
./cli generate samples/crease.cpp | ./cli diagnose - --cross-check
./cli generate samples/crease.cpp | ./cli diagnose - --view -Y --guard-sphere 0 0 0 63 --verbose
```

- 使用真实求值结果时加 `--validate`。在 Blender 插件导入同一配方，物体模式选中独立件，打开「造型台 → 求值面诊断」。以相同世界位置、单位和条件运行全表面检查，粘贴 `版本/J1` 后聚焦。离线计算的三角对角线或浮点精度可能不同。输入裸 J1 只用于面板当前报告。
- 核对安装包时按 `./cli plugins` 指引设置 `MORPHEION_AGENTKIT_ADDON`。加 `--cross-check` 分别通过座舱和临时安装的包读入同一配方，比较求值点和面、完整侧颌结果、全表面结果以及选择状态。命令返回 2 表示仍有候选、缺测、拓扑或回装风险。即使两入口一致也可能返回 2。返回 1 时先看错误字段。
- 检查已配准的头部接缝仍用 `inspect D_ID jaw --validate` 对应面板「头坯侧颌」。它量固定截线上的接续差、切向差和曲率差，保留单线异常。新检查量网格局部折角，跨部位找疑点。两个读数含义不同。

## 看图和读数

热力图按两档折角绝对峰着色，蓝到红表示升高。曲率图为局部二次面平均曲率估计，反射条纹按当前视角与几何法线计算。三种图层中灰色表示支持不足，紫色表示保护，黑色表示遮挡。按编号聚焦后切换局部截面，橙线穿过该峰，截平面由横向和法线确定，可能同时穿过附近多层。显示只用视口叠加，清除不会写入材质或网格。

全表面检查从每个顶点出发，在相连的两环、三环邻域中分别建立局部切平面。沿 12 个方向拟合二次基面和 V 形折痕，估计斜率变化。任一尺度超过 2° 就纳入候选。两档一致还要求同号，扣除随半径平方变化的平滑项后仍超限。编号按相连超线点分组并按绝对峰排序。横向为跨越折痕的测量方向，正负号受法线朝向影响。命中自然褶、颏尖、底座边、唇缝等处不能自动判作瑕疵。

覆盖按点计数。默认检查所有朝向，指定视向才排除本件遮挡。保护优先于遮挡。开口、非流形、异常朝向、退化面、极高价点、拟合病态和两档支持不全会留下缺测，保护球附近也可能缺测。覆盖不代表连续曲面的每个位置都已采样。极浅沟可能低于角度灵敏度，宽缓折仍需用总览、截线和条纹复核。检测不能替代相交、厚度、外部挡件和运动验证。
