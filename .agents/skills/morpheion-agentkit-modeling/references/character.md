# 角色建模

只从本角色的入口取得设计、基线和允许的修改范围。新角色从空场景起稿，不继承其他角色的身份、尺寸、网格或验收结论。局部修形直接检查目标及邻区。

## 从零开始

从仓库根运行 `./studio/cli init character --verbose`，阶段代号以返回结果为准。新建项目可用 `./studio/cli init character --new character-project`。用 `./studio/cli init character --done head eyes mouth` 试查下一步，命令不写进度。

1. **确定比例与头颈。** 先画出全身高度、肩髋宽、胸腰臀深度和主要关节位置，统一正侧视图。再拟合头颈轮廓、颅面体积、下颌与耳根。用 `generate head --list` 查脸型与比例。预设仅给初值，可直接输 `--face-height-scale`、`--midface-height`、`--chin-width-offset`。强缩时用 2 倍密度，在正侧和左右 40° 核实颏侧、下颌和耳前接区。按 `help generate head` 生成，先用 `inspect FILE head-blank --validate` 查裸坯，再用 `sculpt FILE head --inspect head` 添加五官。把五官定位点与连续轮廓分别复查。
2. **完成眼球和口腔。** 验证独立眼球、眼睑开口与眶腔，测试转视及闭眼。做出唇缝、口腔内壁、舌体和设计要求的牙齿，检查张口与闭口。只有头壳时不能声明已经完成眼球或口腔。
3. **连接躯干、四肢和手足。** 先对齐肩带、胸廓、骨盆和关节中心，再沿长轴布置截面。分别检查外轮廓、内侧间隙、前后厚度和关节两端切线。检查中立姿势下的手腕过渡、足底接地与腿轴。用 `help anatomy` 查测量工具。若使用 `figure list`，注明风格、分组、尺度和缺测，不把单一比例当作审美标准。
4. **完整素体复查。** 去掉遮挡，检查正、侧、背、斜视图。按关节功能测试抬臂、屈肘、提膝、屈髋和换重心，检查动作中间帧。记录未通过或未覆盖的区域。完成素体并复查后才进入头发、服装、饰品与材质。
5. **附加层。** 按设计查 `help locks`、`help cloth`、`help ornaments`、`help material`。分别验证固定点、层间间隙和遮挡，再回到整套装配检查动作。不要靠衣物掩盖素体问题。

有正侧图时可用 [角色拟合](../../../../studio/character.md) 的 `generate character --front face.png --side side.png --body-front standing.png --body-side profile.png --output first`。用 `--draft` 快速检查，再用 `--reuse first --params edits.json --output second` 复验。分开看原画缺测、轮廓差与回装抽测。简化手足和未绑定的站姿仍需继续建模。

## 从拟合转到验收

`generate character` 的交付范围是可编辑素体初稿。先冻结正面参考标注和相机，再以侧面约束深度。用 `inspect --projection --example` 建规格，正面眼睑必须从原画独立标注。专门留出未拟合的斜侧面或背面，最终工程用 `inspect --projection model.blend --spec checks.json --output audit-01`。人工意见须与本次 evidence_id 对应。数值通过、用户接受与发布授权分别核对。见[独立投影验收](../../../../studio/projection.md)。

## 分开检查五官和耳廓

需要同时定多项尺寸时，用 `generate head --preset round --jaw-follow 1 --fit-view first.html` 查八项裸坯标尺。把毫米目标写入 JSON，再用同一初值和 `--fit targets.json --fit-view next.html --inspect head-blank --validate` 求解。`chin_z`、`crown_z` 是绝对高度。看 `head_fit.evaluated_error_mm` 和 `surface_failures`。先测裸坯，再添加五官并重新验收。详见 `studio/head_blank.md`。

生成或雕刻可同传 `--inspect head --validate --quick --gray --export head.blend`。用上次成功的 `model_id` 或回执文件续雕。失败看 `head_guidance` 和 `generation_retry_argv`。若已返回 `edit_committed`，只重试输出。平滑后看 `smooth_status`、`smooth_effect` 和 `smooth_attempts`，混合结果需复查邻区与原峰。

`generate head` 默认只出裸坯。只加耳时用 `generate head --ear-preset elf`，先看轮廓和耳根。需要头面层时用 `generate head --features on --eyes off --ears on`，保留眉弓、鼻和嘴，先查眼周底面。已有头面层用 `sculpt D_ID --eyes on --eye-height 1 --nose-position -.5` 恢复眼部，眼部上移 1 mm、鼻部下移 0.5 mm。眉、鼻、嘴可分别用 `--brows`、`--nose`、`--mouth` 开关。眼球面和唇部浮雕仅代表头壳。

用 `generate head --list-ears` 查四个耳型和轮廓控制点。`--ear-left` 指模型 +X，`--ear-right` 指 −X。按[五官和耳廓](../../../../studio/head_blank.md#五官和耳廓)先选预设，再改长度和朝向。横展角选择要拉伸的轮缘部位，仰角与后偏角决定延伸方向。换预设会清除该级耳型调整及下级覆盖。用 `--ear-left '{}'` 让左耳恢复跟随共同设置。复查左右耳根、接区、耳背间隙和轮缘厚度，避免正面轮廓遮住耳后穿插。

## 局部异常怎么定位

四肢先用 `plan body-curves` 和 `studio/curves.md` 核对实际驱动骨。腕部以掌面配准，在腕点两侧加站，分别看掌轴夹角和宽厚。小腿沿膝踝轴比较四缘弦高、宽厚峰位与踝上收束，另查裸足和穿鞋的世界高度。转用九站预制时按其坐标重测。保护膝窝、肘窝和相邻挂件，动作中核对折叠和复位。

头发看起来断层时，按 `plan groom` 和 `studio/groom.md` 分查连通块与环序、截面变化、定向遮挡和材质。先保留原束名、固定段、接缝与引导。仅对确认缺失的段做续接，新层复开试梳并撤回。静止和转头用相同机位看正、背、侧后、俯视，灰模与着色分别记录。

肩颈、肩顶或胸部比例看着不协调时，先查 `plan upper-body`。用 `body --capture` 取双侧肩、肘、髋和无遮挡皮面，运行 `figure upper --capture capture`。按外展角匹配姿势，分段看肩线，再看肩高横截面和颈根。用各自的肩髋垂高比较五层面积中心，另列最前点和下缘。缺面时保留空项。保留肩臂代理和素体的同号映射，逐层核对撤回。静态改动后，用 `contact` 单独检查外衣、内衬与前胸饰件，比较原动作及异常附近的半帧。发根固有接触和发梢新穿插分区核对。

嘴部显凸、像贴上去或有坑时，先用 `plan face-profile` 查正中唇颏纵剖、斜侧下颌与唇缝两端。按 `studio/figure/README.md` 的眼颏高和固定测点取样。把口周整体倾斜与上下唇局部起伏分开，确认问题位置再决定改脸型还是闭唇修形。不要用嘴宽、鼻尖定标的极值或样本中位数决定唇厚。口角用相同步长、同一测窗复查，保留自然转折，缺面记为缺测。用同机位灰模看正、斜、侧，另查默认露牙、微笑、张口、收圆与中间帧。单独撤回本次修形，核对基线。

人中或颏部显凸时，在皮面测量中加 `--patches`。同半径对照中线和两侧的横纵弯曲、混合项与拟合残差。检查唇下纵向转折是否随高度换向，避免把整段压成同一条弧。闭唇时检查折返面自交，闭唇修形退出时检查横影。将几何与唇下色层拆开看。

关节屈伸先用 `plan joint` 或 `plan knee`，用 `plan joint-cases` 按部位和症状查正反例。按 [关节分区复验](../../../../studio/overlap.md) 取伸直、将接触、深屈和回程轨迹。同角度对齐现状和可用参照，先跑 `joint --preflight audit.json` 或 `flex --preflight audit.json`。意图未定时只诊断。按结构分别定刚性、留隙或搭盖。允许搭盖时把内褶、禁穿和外露点固定在原网格，区外和同侧穿入仍需拦截。

用 `overlap --audit audit.json report` 对照内外缘转角过渡宽、材料折返方向、交点轨迹、随骨厚度和外弧峰位。零交点也要检查是否留下弯管状开口。多圈分开核实来源，缺测保留。先查轴心、权重和滚滑，再按成因选择受压或折角工具。重复补形前先查原蒙皮与补形开关，避免把膝窝和肘窝磨平。修后同姿复测，并从侧面和后外侧看过渡。

旋腕时若前臂变细，按 `plan twist` 用原始同号点和骨轴排查截面积损失。先分配轴扭，再叠加屈腕。核对两侧、手指接触、区外点和回位。

精修手部先用 `plan hand`。以腕点、中指根和掌面定标。用 `figure convert --style anime --sex female --type general --region hand --input index_length=80` 可查该分类的指节比例。先核对指根和末端位置，再检查两个转轴。掌背到指根收得太急时，先保留关节起伏，再用 `studio/refine.md` 中的定向抚平沿指轴修顺，复查指缝和侧面厚度。改变指尖位置时同步检查甲片和收放拳中间帧。握拳时对齐指骨纵剖，观察拳峰、外弧和内褶。即使无穿插，仍用 `plan sections` 在近节和中节做多角度复切。同一位置对照两缘、中线和厚度，检查反弯有没有移到邻段，失测单列。等厚反弯可在 `plan flex` 的关节表试用 `轴线偏移mm`。掌背鼓包需绕腕掌轴复切，区分掌根凹陷与局部增厚，排除手套和饰件干扰。用 `outline` 标尺的「读间隙」比较虎口多行开口，同时核对后方手指遮挡。分件时用 `contact` 声明甲床接合。若整手共用一张网格，需按手指归属另查跨指穿插。松拳、分指及复位时复查两手，记录最小间隙和未测动作。

精修脚部先用 `plan foot` 和 `studio/figure/README.md` 的足踝测量。按膝踝段长定标，保留实际前掌宽和足长。取同号前掌与跟部标点，按实际足底倾角对齐，分开检查后伸、抬高、接地点滑动和踝部新增折角。旋平足底比较足腰、跟宽和内外弓峰。后跟显厚或足弓像切断时，给测量配方加 `"curves": true`，把后跟弧高、后缘收进量、足中厚度和内弓横向落差分开看。同拓扑前后复用 `patch_ids`，换角色重新标点。直立提踵时核对小腿平移残差，另查半帧、自交和回落，先验裸足再穿鞋。单独比较脚趾时才按前掌宽归一。分趾处至趾尖各自定轴，用 `morpheion-agentkit.sections.fit_section_axes` 拟合中段后重切。分别看宽度、厚度、趾腹上收、甲床倾角与外缘收束。趾根至足背出现凹影时，按 `studio/surface.md` 复核径向弦高与平滑着色。保护自然趾缝，复查左右脚落地、蹬离及中间帧的拉伸、甲片贴合和跨趾接触。

同一部位用相同截面位置、相同姿势和相同尺度对照。先判断异常出在哪一层。

| 现象 | 检查和处理 |
| --- | --- |
| 静立已经有凹沟、棱角或体量不足 | 用 `plan section-fit` 对照纵剖和连续横剖。调整相邻面，保护自然起伏和轮廓 |
| 静立正常，转动后出现塌陷 | 在副本上对照原形、仅蒙皮和开启补形。用 `help sections` 查转折，用 `help overlap` 区分内部搭盖与露在外面的穿插 |
| 补形开关改变了邻区或产生新坑 | 先查作用域、驱动强度和两侧过渡。用 `plan local-protection` 与 `plan dynamic-fit` 比较原样、调权、补形及组合，在未参与拟合的姿势复测 |
| 数值改善，观感仍差 | 检查取样方向、光照、法向和相邻截面。补最能暴露问题的对照，避免继续无差别磨平 |

表中命令参数都接在 `./studio/cli` 后。参考模型仅按用户指定范围测量。对齐骨长、关节高度和姿势，注明缺面与服装裁口，避免把真实折叠误判为必须消除的交点。
