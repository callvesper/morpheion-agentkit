# 找工具、分开问题和复查实件

在 `studio/` 中运行下列命令。仓库根把 `./cli` 换成 `./studio/cli`。所有示意文件名和大写参数都要换成自己的输入。没有命令会根据描述选择角色或打开工程。

知道类别和输入时，直接用 [help --capabilities 和 plan --intent](intent_plan.md)。同一句中显式指定英文入口时优先保留该入口。若指向样件查询等辅助命令，需另查实件。保护轮廓、UV 和权重的约束要逐一复核。

## 从一个问题开始

```sh
./cli plan "抬臂时袖子穿模，皮肤有一条黑线"
./cli help --index 穿模
./cli help --index "曲面 光顺 zebra curvature"
./cli help --index preview --rank
./cli help --index topology
./cli help cloth
./cli help cloth --verbose
./cli help blender
./cli help inspect --delivery
./cli help figure face --preset
```

- 文字规划先看「实模入口」和「待查」。每项包含命令模板及复查要点。可直接诊断的模板另有 `诊断` 字段。按需补充对象、姿势和材料分区。已知命令可以直接使用。
- 本例要保留两件事。用 `protect` 同姿分离几何、分角法线与光照。用 `contact --scan` 指定袖口和皮肤配对，复现命中时刻。做完一个后，另一项依然待查。
- 「子句」从 1 编号，逗号、分号、换行和部分连接词可分开问题。同一工具在多处出现时合并命令名，原有编号保留。每个部位仍须分别给输入。独立部位尽量用逗号隔开。复杂否定、无标点长句或多个对象的指代可能误判。未识别子句只标编号，补充描述或用索引查找。未显示未识别项也不能保证所有风险都被找到。
- 「工具组合」含关联选项。旧字段「建议」「复查入口」可能指向试片。标入「工具试片」的命令只演练工具。静态提示不写入进度、不替用户验收。实际工作逐项记录已查、未查或不适用的原因。
- `help --index` 看短目录。加中文短名、症状关键词、工作台名、英文命令或子命令可看用途、显式输入、实件复查、相关侧栏与自测。完整目录用 `help --index --verbose`。单条帮助的「展开配方」列明省略的完整字段，加 `--verbose` 取回原配方。座舱会话命令也可以查 `help status` 等。
- 关键词可用空格、逗号或顿号分隔。DSH 的搜索参数可写成 `{"query":"曲面 光顺 zebra curvature"}`。匹配任意一个词即可入选，优先列出命中不同词数更多的工具，再按命令名、用途、关键词和侧栏的匹配程度排序。多词结果按 `search_ranking` 读取顺序，`model_tools` 按工具名查详情。完整的命令和专项名称仍优先精确匹配。
- 需要区分减面和重新布线。已有多姿网格用 `mesh --lod` 的输入和 `--check`，已有迁移 T 码才用 `compare` 追峰。两种结果不能相互代替。
- 已知专项时直接查询完整名称。CLI 支持分词或整体引号，DSH 和 Codex 的 search 用 `{"query":"inspect --delivery","help":true}`。返回模板、必需输入、复查提示与上一级帮助。只接受已登记的专项，不传工程路径或执行参数。查 Blender 环境和插件入口用 `help blender`，查版本用 `help version`。适配器附带的 `build_id` 标识运行清单与适配器代码，单独更改预设配置可能不改变它。

## 有读数后

```sh
./cli loft samples/section-fit.json --validate --next
./cli preview --rank job.json screen --next
./cli plan --report screen/result.json --sample patch
./cli plan --report clearance.json --report normals.json
```

第一条是独立放样试片。核对原开口和实际边界，设计开口可保留。第二条和第三条用自备[排序配方](rank.md)及任务名。只有初筛时，先提供目标和装配做独立回读。未进入回装、全部拦截、当前姿态通过、未检测其它姿态须区分。结果不可直接叠加。

支持范围见 `help plan` 和各命令的「可加 --next」。测量成功和实件达标分别判断。按[实测诊断](diagnosis.md)的证据及优先级处理，多份报告只汇总各自发现的事实。一次诊断无法覆盖没有测量的部位。退出码 2 时保留拦截和诊断。已完成的复核应和本次检查清单逐一对照。

## Blender 侧栏

安装 [造型台主插件 ZIP（源码构建）](https://github.com/callvesper/morpheion-blender-addon)，在三维视图按 N。页签顶部切换工具，关联按钮跨标签跳转。页选择存于窗口管理器，不写入几何或项目进度。多个视图共用选择。切页不会自动取消正在运行的操作。

| 标签 | 页 |
|---|---|
| 造型台 | 起稿、曲面、连雕、通用件 |
| 量测复查 | 保护、量体、扫截、布线、迁移复查 |
| 骨架关节 | 关节、屈伸、骨架复查、联动 |
| 装配动作 | 碰撞、补样、同移、转移 |
| 衣装发束 | 裁片、适衣、改摆、叠片、覆层、扩口、发束、梳理、饰组 |
| 摄影材质 | 摄影、配色、调色 |

起稿页可查看通用或角色流程的每一步工作与复查要求。切换阶段只翻阅说明。完整素体复验在头发、服装、饰品和材质之前。角色比例建议插件仍为可选。旧文档中的单独标签名可按上表查页，也可以在插件偏好中开启「使用旧版独立标签」，保存偏好并重启 Blender。

## 复验

```sh
./cli verify init
./cli verify init --desktop
./cli verify contact --desktop
python3 -B release.py
python3 -B release.py --check
```

第一条从空场景注册、卸载、重装插件，确认新旧布局和面板。第二条用独立 Xvfb 点击六个标签、角色流程、跨页按钮和旋钮撤回。第三条是原有独立标签的碰撞交互检查。其它原有坐标测试仍用兼容布局。生成与核验独立包均逐字节对照本地输入、重新解包、比较索引与诊断命令、运行分流及数值排序复诊。全套检查需要本机 Blender 及带 NumPy 的 Python。桌面结果只针对所测分辨率和操作。
