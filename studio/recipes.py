STUDIES = {
    "旋钮": "knob",
    "弧面标定": "arc",
    "暮铃袖": "sleeve",
    "栖羽簪": "pin",
    "瓷胎": "forearm",
    "弯袖": "sleeve-arc",
}


def point_help():
    return dict(
        输入="图点 sample.png/record.json/- X Y [X Y …]，- 接放样出图命令。原图左上从 0 计，向右下为正，最多 64 点。",
        测深="--深度 半径mm 或 --连续 半径mm，--矩阵 展开。",
        约束="只认独立放样的原始 PNG 和同名记录。按实际三角面首交，区分内外、装饰与背景。",
        平移="--平移 dx dy 半径mm 原机位等深移动命中外侧三角面三个点。多点须同列同件，共 16 个控点以内，保持前笔。",
        输出="加 --配方 输出可直接给放样的新配方。重看遮挡、轮廓及回装。仅用于独立试样。",
        复验="./cli 放样 samples/sleeve.json --出图 | ./cli 图点 - 1103 409 0 0",
    )


GENERATORS = {
    "函数": "pendant",
    "有机头坯": "head",
    "可调颅面": "cranium",
    "局部折痕": "crease",
    "游环弯镯": "bracelet",
    "回澜坠": "pendant",
    "弧面试片": "patch",
    "露珠": "drop",
}


HEAD_CONTROLS = dict(
    basis=["head_basis", "asymmetry", "contour_blend"],
    proportions=["face_height_scale", "face_width_scale", "forehead_height",
                 "midface_height", "lower_face_height"],
    vault=["head_depth", "skull_width", "forehead_slope", "model_crown", "crown_follow", "crown_profile", "skull_arc", "temple_arc"],
    cheeks=["cheekbone_widening", "lower_cheek_widening", "face_width_support",
            "midface_support", "cheek_offset", "cheek_turn", "lower_cheek_taper"],
    mandible=["jaw_follow", "jaw_width_factor", "jaw_offset", "chin_length_offset", "chin_width_offset",
              "chin_forward", "chin_arc", "neck_width_offset"],
)
HEAD_OPTIONS = {"--" + name.replace("_", "-"): name for group in HEAD_CONTROLS.values() for name in group}
HEAD_CHECK = "inspect FILE head-blank [--validate] 在添加五官前测裸坯曲面。FILE 取自 function_generation.recipe_file。"


DETAIL_HELP = (
    "--features on/off 控制眼眉鼻嘴，--eyes、--brows、--nose、--mouth、--ears 单独 on/off。"
    "--eye-width 2 --eye-gap 1 --eye-tip .5 --eye-height 1 --nose-width -1 --nose-position .5 "
    "--nose-height -.5 --mouth-width 2 --mouth-height .5 --mouth-corner .4 均为 mm。"
    "位置用 --eye-position、--nose-position、--mouth-position，前突用 --nose-projection。"

)
EAR_HELP = (
    "generate head --list-ears 查数值、范围和 20 点轮廓。--ear-preset normal/elf/horizontal/airplane 提供初值。"
    "可直接改 --ear-length 36 --ear-elevation 22 --ear-bend 1。--ear-outline 接轮廓数组，"
    "--ear-left (+X)、--ear-right (-X)、--ear-params 接对象，均可给 JSON 文件。用 --inspect ear --validate 查耳根与邻面。"
)


HEAD_ACTION = (
    "生成或雕刻可同时 --inspect head --validate --quick --gray --export head.blend，需要缓存样件加 --sample。"
    "用 model_id 续雕、撤回或直接 export D_ID out.blend。也接受成功回执和配方文件。"
    "失败看 head_guidance、generation_retry_argv、resume_sculpt_id。"
)


def head_help():
    from head_fit import help_fields
    return dict(**help_fields(),
        usage=["generate head --list", "generate head [--preset NAME] [--params JSON或文件] [--multiplier 2] [--verbose]",
               "generate head --preset round --face-height-scale 0.98 --lower-face-height -2 --inspect head-blank --validate",
               "generate head --head-basis 1 --skull-arc 0.8 --params params.json",
               "generate head --model-crown -10 --forehead-height -10 --crown-follow .6 --inspect head-blank",
               "generate head --reuse FILE或D_ID --multiplier 2",
               "generate head --preset round --jaw-follow .6 --fit targets.json --fit-view check.html --inspect head-blank --validate",
               "generate head --ear-preset elf --features on --eye-height 1 --nose-width -.5 --inspect head --validate"],
        details="默认裸坯。单给耳型只加耳，给五官参数或开关自动接头面层和耳。--params 也接受对应下划线键，开关用布尔值。",
        combined_actions=HEAD_ACTION,
        feature_controls=DETAIL_HELP,
        ear_controls=EAR_HELP,
        head_options=list(HEAD_OPTIONS),
        example_argv=["generate", "head", "--preset", "round", "--lower-face-height", "-2", "--params", '{"chin_width_offset":1}'],
        head_presets="oval 椭圆（默认）、round 圆脸、long 长脸、square 方脸、heart 心形、chibi Q 版。",
        head_params="--list 查预设和参数名。head_controls 中的键可改成短横线选项，例如 face_height_scale 对应 --face-height-scale。"
                    "数值选项和 --params 可混用并覆盖初值，同名键只给一次。--verbose 查实际值与范围。"
                    "head_basis 为 0 肖像或 1 颅面。--head-basis 1 省略 --preset 时用颅面默认值。"
                    "--crown-follow 0–1，默认 0.6。调节颅顶与额高时，联动颞侧和后枕。"
                    "--reuse 沿用同源参数，不与 --preset 混用。",
        blank_check=HEAD_CHECK,
        next_argv=["inspect", "FILE", "head-blank", "--validate"],
        下一步="裸坯用 sculpt FILE head --inspect head 加五官。已有五官请省略 head，直接 sculpt FILE --list。",
        profiles="--crown-profile legacy 复现 854aca1 纵向曲线。默认 current，--crown-follow 0 仅关闭横向联动。",
    )


def native_example(name, details=False, source=False):
    from pathlib import Path

    path = Path("samples") / (GENERATORS[name] + ".cpp")
    if source:
        return (Path(__file__).resolve().parent / path).read_text()
    data = dict(
        源码文件=str(path),
        命令="./cli 函数 " + str(path) + " --误差 0.015 --回装",
        管道="./cli 示例 " + name + " --源码 | ./cli 函数 -",
    )
    if name=="可调颅面":
        data.update(
            命令="./cli 函数 head --head-basis 1 --倍率 2 --回装",
            参数="兼容 samples/cranium.cpp。用 generate head --list 查统一参数",
        )
    if name=="局部折痕":
        data.update(命令="./cli 函数 samples/crease.cpp | ./cli 试修 - --唯一 --保持体量 --保持轮廓")
    if name == "有机头坯":
        options = " --参数 samples/head-base.json --倍率 2 | ./cli 雕刻 - 头面 --形检 头面"
        data.update(
            命令="./cli 函数 head --预制 oval --倍率 2 | ./cli 雕刻 - 头面 --形检 头面",
            管道="./cli 示例 有机头坯 --源码 | ./cli 函数 -" + options,
            续雕="雕刻 D码 --推 鼻尖 .4 --护片 鼻翼 3 --护片 鼻梁 3 --回装",
            自测="头坯自测 --雕刻，头坯复验 --雕刻 [--样件] [--出图]",
        )
    if details:
        data.update(
            输入="函数 file.cpp/- [--参数 JSON或文件] [--倍率 N] [--误差 mm] [--沿用 同源配方文件] [--定尺寸 参数名 X/Y/Z mm] [--重算]",
            head_blank="generate head --list 查脸型和参数。generate head --preset round --lower-face-height -2 --verbose 直接指定头坯参数。详见 help generate head。",
            blank_check=HEAD_CHECK,
            head_params="head.cpp 粗模用 model_blockout=1, portrait=1。head_basis=0 肖像，1 颅面。cranium.cpp 默认颅面。"
                        "cheek_volume / nose_tip 需显式 head.cpp 且 model_blockout=0，smile / model_auricle 还需 portrait>0。",
            函数="void build(Model& m)。m.patch 开片，tube 周向闭合，torus 双向闭合，polar 双极闭合，mesh 显式三角和四边面。坐标 mm。",
            输出="默认不启动 Blender。--配方 输出纯数据。--明细 展开参数范围与接缝。--回装 查求值面与穿插。--样件 写独立 blend 并回读。",
            材料点="函数面用 U V，取值 0 到 1。直建用点号和 0。支持放样的 --取点、--加笔、--连续、--曲率、--总览、--合件。",
            约束="仅显式运行可信 C++。隔离失败即停止。函数偏差为抽检，改笔与厚度另复测。生成件不会挂入角色。",
            复验="./cli 函数自测 && ./cli 函数复验 --样件",
            说明="README.md",
            截线="函数可接 --形检 profiles.json [--试参 参数数组] [--回装]。未过不发布，首次通过即止。",
            区域="帮助 区域 查看独立函数面的盲扫与重建",
            示例=list(GENERATORS)[1:],
        )
    return data


def example(name, details):
    if name in STUDIES:
        from morpheion_core import json_io as json
        from pathlib import Path

        path = Path("samples") / (STUDIES[name] + ".json")
        if details:
            return dict(配方=str(path), 命令="./cli 放样 " + str(path) + " --回装", 说明="帮助 放样")
        return json.loads((Path(__file__).resolve().parent / path).read_text())
    raise ValueError("未知独立示例")


def region_help(key):
    if key == "雕刻":
        return dict(
            起稿=native_example("有机头坯")["命令"],
            输入="雕刻 D码/函数配方/- [头面或自定义层文件]。--列 列名，--查 名称 查首交深度，--撤 回上一步",
            落点="--推 名称 mm 向观察侧为正。--护 名称 保持投影点深度。--护片 名称 半径mm 保住整片",
            改层="--强度 名称 0至3，--移 名称 横mm 纵mm，--定 名称 深度数组，--释放 名称",
            head_proportions="sculpt D_ID --lower-face-height -5 --chin-length -1 --chin-roundness 1 --chin-width 2 --jaw-width 2 --mouth-height .4 --nose-height -1。单位 mm，累计改量。--chin-support 增加支撑会减小颏唇凹量，建议先省略。--inspect head 查 chin_transition。",
            local_brush="sculpt D_ID --smooth cheek+x 5 .1 --inspect head。可换 --soften-crease 或 --reshape。区域 below-lip、mouth-corner±x、lower-cheek±x、cheek±x、brow-center、chin、forehead。平滑可加 --passes 1–24，默认 1。半径 2–12 mm、强度 .001–1。独立成笔，自动回装并对照曲率、轮廓和邻区。",
            mouth_example="sculpt D_ID --smooth below-lip 6 .35 --passes 4 --inspect head。左右嘴角用 mouth-corner+x 或 mouth-corner-x，chin 只定位下巴。",
            inspection_style="--style stylized 启用头面检查，只调鼻尖、鼻梁、颏唇交界的形态下限。每次检查显式给出，省略用标准档。首次失败可用 sculpt RESUME_ID head 重试。",
            stroke_replay="先调比例再光顺。已有平滑或重塑笔，调比例时可加 --reanchor 逐笔跟随原材料点并重新回装。失败查 replay_failure 与 resume_sculpt_id。",
            continue_edit=HEAD_ACTION,
            adjust_help='sculpt D_ID --adjust \'{"eyes":{"position":1},"mouth":{"width":2}}\'。五官位置和比例为累计增量，耳型数值与强度为设定值。',
            smooth_safety="平滑逐档复验。看 smooth_status、smooth_effect 和 smooth_attempts，降档从原件重试，全部未过则保留原件。",
            feature_controls=DETAIL_HELP,
            ear_controls=EAR_HELP,
            耳廓="自定义层加 --立耳 接入耳廓。--耳根高 -4 单独降低上附着点 4 mm，保留下附着点与耳轮、耳垂。--耳展 -2 --耳高 2 --耳倾 3。相对中性耳形的 mm、mm、度，肖像耳高预设 -3.5。--推 耳轮 .25 --护 耳垂 按双侧材料点复测",
            换坯="函数 samples/head.cpp --参数 base-new.json --倍率 2 | ./cli 雕刻 D码 --换坯 - --形检 头面",
            顺接="--耳前保形 1 将下部接区贴回原颊面，--列 查看耳根、耳轮、耳垂坐标。头面默认 --耳前顺接 1。0 复现原接缝，1 仅调整双耳前方的过渡环。--形检 侧颌 单测双侧跳变",
            复验="--同窗 内半径 外半径 比较推点附近折角。--形检 头面 默认检查31组，耳廓单测16组。关组时跳过对应项，异型耳改测耳轮材料点。--回装 核对求值面",
            加密="函数 samples/head.cpp --沿用 D码 --倍率 2 | ./cli 雕刻 - --形检 头面 --回装",
            限制="加密保留绝对深度。换坯限同源码、单组头面，按两侧材料定位，保留相对粗模的深度。详见README.md",
        )
    if key == "区域":
        return dict(
            输入="区域 函数配方/函数结果/-/复查码 [--部件 名称] [--保护区 JSON或文件] [--明细]",
            筛查="材料网格四向双跨。索引只列前四区，--查 A1 返回材料点和建议笔",
            侧颌="立耳头坯另扫双侧下颊到耳前的跳变。区数仅计可按 A 编号复测的底面候选。",
            重建="--重建 A1 [--扩圈 格数] 或 --UV u v --半轴 横mm 纵mm。可选 --方向 度 或 --横向 X Y Z",
            约束="默认估计邻域，--目标 横曲率 纵曲率 以凸为正，--限移 毫米。覆盖保护区会拒绝",
            择窗="--重建 A1 --择窗 邻区允许增角度。固定中心和方向，在同一范围比较 12 组半轴",
            对侧="--重建 A1 --对侧 [--择窗 1.2]。仅限 X 左右对应、U=0.5 为正中的球面头坯。参照对侧，保留原本偏侧。两侧均异常请先单独处理。",
            复验="--配方 输出新配方，--回装 用实际求值面查原峰和三圈。二者分开。管道续接修后复测码",
            示例="""./cli 函数 samples/head.cpp --参数 '{"experiment":1}' --倍率 2 | ./cli 区域 - --保护区 samples/head-guard.json""",
            说明="README.md",
        )
    return dict(
        输入="形检 D码/独立配方/函数结果/- profiles.json [--对照 原稿] [--查 名称] [--回装] [--明细]",
        blank_check=HEAD_CHECK,
        侧颌="形检 D码 侧颌 --回装。肖像头坯下颊到耳前的接续、切向和曲率跳变。--查 下颊跳变 或 --查 负X下颊跳变。--明细 含单线峰值",
        脸缘="形检 D码 脸缘。按肖像参照分开量脸缘、颏尖和可见耳垂，另报正面颏底宽度和转角。约定姿态，只供比较。",
        inspection_style="inspect D_ID head --style stylized --validate 复核风格化鼻和颏唇，其余检查不变。",
        耳廓="耳根单交，游离处查头皮、耳背、耳面。整组通过只报正 X、负 X 两侧最小背隙和厚度，所有采样仍检查上下限。",
        判读="按指定方向量首交三角面。缺测或超出自定范围时退出码 2，支持定窗复看",
        试参="函数 source.cpp --形检 profiles.json --试参 参数数组 [--回装]",
        机位="放样 配方 --出图 --定窗 X Y Z 视野mm --视角 [[偏航,仰角,画面逆时针转角]]",
        示例="./cli 帮助 有机头坯",
        说明="README.md",
    )
