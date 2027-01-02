"""ASCII interface. Only translate syntax, never payloads, object names or user paths."""

import re
import sys
from functools import cache
from command_catalog import COMMANDS, GROUPS, SESSION, TESTS, checks, guide, overview, pairs
from morpheion_core.core import check

FLAGS = pairs("""
    lower-face-height:下脸高度 chin-length:颏部长度 chin-width:颏部宽度 chin-roundness:颏部圆度 chin-support:颏部支撑
    jaw-width:颌宽 mouth-height:口位高度 nose-height:鼻突高度
    smooth:区域平滑 soften-crease:局部去褶 reshape:区域重塑 passes:轮次 style:风格 reanchor:重定位 form:塑形
    roi-box:范围框 maps:诊断图 reference-object:对照对象
    quick:快览 device:渲染设备 samples:渲染采样
    resume:续测 log:日志 days:天数 isolated:独立进程 status:后台状态 stop:停试修
    numeric:数值 visual:观感 rank:排序
    coupled:双轴 sparse:稀疏 envelope:包络 audit:分区验收 balance:受力
    verbose:明细 quiet:安静 project:工程 source:源码 example:示例 validate:回装 rebuild:重算
    sample:样件 desktop:桌面 render:出图 compare:比较 inverse:反求 fit:拟合 follow:随面 focus:特写
    controls:控制 binding:绑定 correction:补形 audit-strength:强度复查 rulers:标尺 frame-gap:帧距
    steps:扫段 tolerance:限差 normal-limit:法向上限 capture:取样 replay:重放 input:输入 output:输出
    new:新建 done:已有 manifest:清单 params:参数 multiplier:倍率 error:误差 reuse:沿用 size:定尺寸
    recipe:配方 study:试件 preset:预制 section:截面 torso:躯干 arms:上肢 legs:下肢 track:轨迹
    femur:股骨长 hip-flex:屈髋 save:另存 scene:场景 volume:体量 unfold:展褶 map:映射 center:中心
    target:目标 limit:上限 strict:严格 intersections:交叉 jaw:侧颌 guard:保护区 guard-sphere:保护球
    keep-volume:保持体量 keep-outline:保持轮廓 all:全列 write:写到 zones:分区 layers:分层 split:分段
    list:列 slots:列槽 max-samples:加测上限 add-stroke:加笔 motion:动态 radius:半径 axes:半轴
    original-material:原材 remove-stroke:去笔 point-at:取点 get-stroke:取笔 get-track:取轨 mouth-width:口宽
    combine:合件 window:同窗 unique:唯一 mouth-corner:嘴角 relay:回传 readback:回读 max-points:增点上限
    reproduce:复现 set:定 locate:定位 fixed-window:定窗 photo:实拍 dense:密采 opposite:对侧
    cross-check:对测插件 reference:对照 symmetry:对称 object:对象 align:对齐 scale:尺度 local:局部 spacing:层距
    expand:展开 peak:峰值 translate:平移 arc:弧面 strength:强度 deviation:形差上限 inspect:形检
    overview:总览 hover:悬浮 rings:扩圈 sweep:扫参 scan:扫描 pin:护 patch:护片 preserve-edges:护硬边
    choose-window:择窗 replace-base:换坯 arrange:排列 push:推 avoid:摆避 undo:撤 rollback:撤回
    undo-layer:撤层 undo-stroke:撤笔 resize:改半径 allowance:放量 recut:整面 zebra:斑马 direction:方向
    exposure:曝光 curvature:曲率 surface:曲面 relax:松弛 sway:柔摆 flexible:柔链 query:查 station:查站
    check:核对 lattice:格架 level:档 verify:检查 horizontal:横向 step:步 pitch:步距 radius-ratio:比半径
    strand:沿束 along:沿线 area:测区 depth:深度 gray:灰模 point:点 ring:环排 eye-height:眼位高度 nose-position:鼻位高度 eye-width:眼宽 eye-tip:眼尾
    eye-gap:眼距 matrix:矩阵 move:移 ears:立耳 stroke:笔 brief:简报 index:索引 lines:细纹 catalog:编目
    mesh:网格 ear-tilt:耳倾 ear-shape:耳前保形 ear-blend:耳前顺接 ear-span:耳展 ear-root:耳根高
    ear-height:耳高 linked:联动 joined:联片 joint-fit:联解 portrait:肖像 fill:补光 bare:裸形
    overwrite:覆盖 view:视向 viewport:视窗 angles:视角 min-angle:角下限 try-params:试参 try-stroke:试笔
    trial:试算 jump:跳变 outline:轮廓 migrate:迁移 continuous:连续 peak-search:追峰 adapt:适配
    channel:通道 neighbor:邻件 region:邻区 adjacent:邻向 part:部件 release:释放 reconstruct:重建
    measure:量尺 table-example:量表示例 chain:量链 mirror:镜像 threshold:阈值 strain:限张 max-move:限移
    follow-panel:随片 follow-map:随面映射 swing:随骨摆 sculpt:雕刻 still:静帧 face-angle:面角
    twist:分布扭转 preflight:预检 occlusion:验遮挡 nose-width:鼻宽 uv:UV lod:减面 optimize:优化减面 chord:弦高
""")
ACTIONS = {
    "hip": pairs("example:示例 preset:预制 motion:随动 preview:试修 review:复查 fit:拟合 capture:采样"),
    "stock": pairs("build:建库 extract:提取 preview:预览 install:试装 bound:绑定件"),
}
CASES = pairs("""
    knee:弯膝 elbow:屈肘 ankle:屈踝 finger:斜指节 detail:细节 multilevel:多级 turn:转折
    head:头面 ear:耳廓 jaw:侧颌 face:脸缘
    migrate:迁移 strokes:逐笔动作 subdivide:细分 smooth:平滑 loop:环切 local-loop:局部环切
    reroute:改线 middle:段中 gentle:平缓 guard:保护 tube:细筒 groove:凹沟 double:双层 arc:弧片
    fold:折返 short:短折 polish:精修 band:曲带 joint-fit:联解 transfer:转移
""")
TOPICS = pairs("""
    cloth:布料垂褶 coupled:双轴联合应变 local-fit:实模试修 surface-rank:局部候选排序
    general:通用建模 character:角色起稿 render-style:原画渲染风格 sections:关节剖面 balance:支撑受力
    knee:膝关节剖面 elbow:肘关节剖面
    joint:关节 knee-flexion:屈膝 overlap:搭盖 hinge:关节折角 joint-cases:关节案例
    surface-pits:表面坑洼 shading-seam:明暗接缝
    dynamic-fit:动态形态求解 elbow-collapse:肘关节弯曲后凹陷 knee-collapse:膝关节弯曲后凹陷
    weight-fit:权重反求 strength-replay:补形强度回放 layers:分层归因 targets:动态目标面
    local-protection:局部保护 section-fit:截面变形 shell:外壳轮廓 body-ratios:全身对标 body-curves:曲线对标
    twist:旋腕收瘪 joints:关节剖面 hip:胯部 hand:手指形态 foot:踮脚 ankle:足踝 upper-body:肩胸比例 face-profile:下半脸剖面 eye-layers:睑影 cheek-step:面颊台阶 grid:笔刷拉伸的痕迹
    chain:量链对照 drape:多层纱 sway:梢端阻尼 transfer:动作转移 flare:喇叭袖 cladding:内衬
    joined:跨缝放量 allowance:适衣 glass:透光 flex:关节滚滑 slot:分槽 burst:连拍 hem:改摆
    edition:多层调色 gallery:同灯对照 strand:沿弧长 pick:像素定位 grade:材质换色 groom:发束层次
    cohort:多件同步 interpose:随面补样 contact:装配失联 response:附骨联动 rim:截框假边
    cover:机位遮挡 camera:同机位换灯 lines:随形细纹 material:羽翼纹理取色 relay:关节压缩回传
""")


def examples():
    from recipes import GENERATORS, STUDIES

    return {v: k for k, v in (GENERATORS | STUDIES).items()}


@cache
def vocabulary():
    words = {v: k for k, v in (COMMANDS | SESSION | {"help": "帮助"}).items()}
    words.update({v: k for k, v in CASES.items()})
    for actions in ACTIONS.values():
        words.update({v: k for k, v in actions.items() if v not in words})
    words.update({v: k for k, v in examples().items()})
    for verb, suffix in (("test", "自测"), ("verify", "复验")):
        words.update({v + suffix: verb + " " + k for k, v in TESTS.items()})
    words.update({"--" + v: "--" + k for k, v in FLAGS.items()})
    words.update(
        {
            "全部": "all",
            "T码": "T_ID",
            "D码": "D_ID",
            "B码": "B_ID",
            "P码": "P_ID",
            "新目录": "output-dir",
            "补形键": "key",
            "骨名": "bone",
            "轴": "axis",
        }
    )
    return words


def syntax(text):
    """Format usage and plans only. Recipe fields stay in their native schema."""
    words = vocabulary()
    text = text.replace("--回装取得", "--validate 取得").replace("胯部 试修", "hip preview")
    return re.sub(r"(?<![\w-])(?:--)?[一-鿿A-Za-z]+(?![\w-])", lambda m: words.get(m[0], m[0]), text)


def describe(data, topic=None):
    """Only format command text. Nested dictionaries and recipe lists are data."""
    if not isinstance(data, dict):
        return data
    result = data.copy()
    for key, value in data.items():
        command = key in {"用法", "命令", "建议", "编辑入口", "复查入口", "复验", "验证", "自测", "回放", "示例", "试片", "试跑"}
        if isinstance(value, str):
            if command or "./cli " in value or re.search(r"--[一-鿿]", value) or value.startswith("帮助 "):
                result[key] = syntax(value)
        elif isinstance(value, list) and (key in {"用法", "命令"} or (topic == "generate" and key == "示例")):
            result[key] = [syntax(v) if isinstance(v, str) else v for v in value]
    return result


def help_topic(words, verbose):
    """Resolve whole registered mode IDs, never user-supplied executable arguments."""
    from tool_index import MODES, SESSIONS
    key = " ".join(" ".join(words).split()).casefold()
    if key == "blender":
        return dict(topic=key, session_help={k: SESSIONS[k] for k in ("status", "plugins", "start")},
                    usage=["help status", "help plugins", "help --capabilities --input blend"],
                    note="Blender 是运行环境。帮助只介绍入口，不启动后台或打开工程。")
    if key in ("version", "版本"):
        from runtime_paths import VERSION
        return dict(topic="version", toolkit_version=VERSION, usage=["--version", "help status"])
    if key == "inspect head-blank":
        from recipes import HEAD_CHECK
        return dict(topic=key, usage=HEAD_CHECK, example_argv=["inspect", "FILE", "head-blank", "--validate"])
    if key not in MODES:
        return None
    from intent_plan import capability
    row = capability(key)
    op = key.split()[0]
    row["parent_help"] = "help " + op
    if key == "generate character":
        from character_cli import description
        row.update(description())
    if key == "generate head":
        from recipes import head_help
        row.update(head_help())
    if key == "inspect --projection":
        from projection_check import description
        row.update(description())
    if key == "inspect --delivery":
        from delivery_check import USAGE
        row["usage"] = USAGE
        row["inventory_help"] = "--list 的 mesh_inventory 给出世界毫米 dimensions_mm [宽,深,高] 与 bounds_mm [XYZ最小值,XYZ最大值]，缺测查 issues。"
        row["example_argv"] = ["inspect", "--delivery", "--example", "multi"]
    if verbose:
        from tool_index import card
        row["mode_details"] = card(key)
        row["related_modes"] = [name for name in MODES if name != key and name.startswith(op + " ")]
    return row


def dispatch(argv, run):
    args = list(argv)
    name = args.pop(0) if args else "help"
    if name == "verify" and "--desktop" in args and not sys.platform.startswith("linux"):
        raise ValueError("自动点击复验需要 Linux 与 Xvfb，可去掉 --desktop 运行非桌面复验")
    if name in ("-h", "--help"):
        name = "help"
    if args == ["--help"]:
        args, name = [name], "help"
    if name == "help" and args in ([], ["--verbose"]):
        return overview(bool(args)), 0
    verbose_help = name == "help" and len(args) > 1 and args[-1] == "--verbose"
    if verbose_help:
        args.pop()
    if name == "help" and args[:1] == ["--capabilities"]:
        from intent_plan import catalog
        return catalog(args[1:], verbose_help), 0
    if name == "help" and args[:1] == ["--index"]:
        from tool_index import lookup
        out = lookup(args[1:], verbose_help)
        if len(args) == 2 and args[1].strip().casefold() in ("blender", "version", "版本"):
            out.update(help_topic(args[1:], verbose_help), 匹配=True)
        return out, 0
    if name == "plan":
        if not args:
            return dispatch(["help", "plan"], run)
        if args[0] == "--recipe":
            from stage_plan import from_file
            return from_file(args), 0
        if args[0] in ("--intent", "--intent-schema", "--from-spec"):
            from intent_plan import plan
            return plan(args), 0
        # Reports take precedence over optional descriptive text.
        for i, arg in enumerate(args):
            if arg in ("--report", "--input") and i and not any(v.startswith("-") for v in args[:i]):
                args = args[i:]
                break
        if args[0].startswith("-") or args[0].lstrip().startswith("{"):
            from diagnosis_cli import command
            return command(args)
    if name in ("help", "plan") and len(args) == 1 and args[0] in GROUPS:
        return guide(args[0]), 0
    if name == "figure" or (name == "help" and args == ["figure"]):
        from figure.query import run as query

        return query(args if name == "figure" else []), 0
    if name == "example" and args:
        from starters import STARTERS, recipe
        if args[0] in STARTERS:
            check(len(args) == 1, "example locks | ornaments | material")
            return recipe(args[0]), 0
    if name == "help":
        topic = help_topic(args, verbose_help)
        if topic is not None:
            return topic, 0
        check(len(args) == 1, "未登记的专项。用 help --index 查完整名称，查询时不带输入文件或执行参数。")
        key = args[0]
        if key in SESSION:
            from tool_index import SESSIONS
            return dict(用法=key, 用途=SESSIONS[key]), 0
        if key in ("test", "verify"):
            return {key: checks()[key]}, 0
        if key == "example":
            from starters import STARTERS
            return dict(examples=[*examples(), *STARTERS], usage="example knob",
                        starters=list(STARTERS), 下一步="example locks > locks.json，随后 locks locks.json"), 0
        if key == "plan":
            from diagnosis_cli import guide as diagnosis_guide

            return dict(topics=list(TOPICS), workbenches=list(GROUPS), **diagnosis_guide()), 0
        check(key in COMMANDS or key in examples(),
              "Unknown command. 请用 help --index 查入口，help blender 查环境，help version 查版本。")
        result, status = run(["帮助", COMMANDS.get(key) or examples()[key]])
        result = describe(result, key)
        if key in ("rig", "weights"):
            result["replay"] = (
                ["rig --report run.json [--baseline] [--project]"]
                if key == "rig"
                else ["weights --compare --report run.json", "weights --inverse --report run.json"]
            )
        from tool_index import present
        return present(key, result, verbose_help), status
    if name in ("test", "verify"):
        if not args:
            return {name: checks()[name]}, 0
        key = args.pop(0)
        check(key in checks()[name], "Unknown check")
        op = TESTS[key] + ("自测" if name == "test" else "复验")
    else:
        op = COMMANDS.get(name) or SESSION.get(name)
        check(op is not None, "Unknown command. Use ./cli help")
    if (name == "generate" and args[:1]==["character"]) or (name=="inspect" and args[:1]==["--projection"]):
        return run([op,*args])
    if name == "plan":
        topic = " ".join(args)
        result, status = run([op, TOPICS.get(topic.lower(), topic)])
        if isinstance(result, dict) and "workflow" in result:
            return result, status  # Stage labels are manifest values, not command names.
        from tool_index import guidance
        return guidance(result), status
    if "--next" in args:
        from diagnosis_cli import with_next

        return with_next(name, args, lambda argv: dispatch(argv, run))
    # Delivery uses its own ASCII flags. Pass paths through unchanged.
    if name in ("export", "audit", "report", "report-diagnose") or (name == "inspect" and args[:1] == ["--delivery"]):
        return run([op, *args])
    if name == "example" and args:
        check(args[0] in examples() or args[0] in COMMANDS, "Use ./cli help example")
        args[0] = examples().get(args[0]) or COMMANDS.get(args[0], args[0])
    if name in ACTIONS and args:
        args[0] = ACTIONS[name].get(args[0], args[0])
    # A shared spelling such as --lower-face-height means a blank control
    # on generate head and a sculpt adjustment on sculpt. Keep them scoped.
    direct = set()
    if name == 'sculpt' or (name == 'generate' and args[:1] == ['head']):
        from head_options import DETAIL_FLAGS
        direct.update((*DETAIL_FLAGS, "--list-ears", "--export", "--preview-size"))
        if name == "sculpt":
            direct.add("--adjust")
    if name == "generate" and args[:1] == ["head"]:
        from recipes import HEAD_OPTIONS
        from head_fit import FLAGS as FIT_FLAGS
        direct.update(HEAD_OPTIONS)
        direct.update(FIT_FLAGS)
    for i, arg in enumerate(args):
        if arg.startswith("--"):
            if direct and arg in ("--nose-projection", "--eye-position", "--mouth-position"):
                args[i] = {"--nose-projection": "--鼻突高度", "--eye-position": "--眼位高度",
                           "--mouth-position": "--口位高度"}[arg]
                continue
            if arg in direct or arg in ("--report", "--baseline"):
                continue
            check(arg[2:] in FLAGS, "Unknown option " + arg)
            args[i] = "--" + FLAGS[arg[2:]]
        elif i and (
            args[i - 1] == "--形检"
            or args[i - 1] == "--示例"
            and name
            in (
                "joint",
                "flex",
                "refine",
                "station",
                "mesh",
                "compare",
                "series",
                "detail",
                "review",
                "diagnose",
                "inspect",
            )
        ):
            args[i] = CASES.get(arg, arg)
        elif i and args[i - 1] == "--峰值":
            args[i] = {"all": "全部", "deviation": "形差", "normal": "法向", "map": "映射"}.get(arg, arg)
        elif name == "brush" and i == 1:
            args[i] = {"smooth": "平滑", "reshape": "重塑", "grab": "抓取", "inflate": "膨胀",
                       "shrink": "收缩", "push": "推拉"}.get(arg, arg)
        elif name == "inspect" and i == 1 and arg in ("head", "jaw", "ear", "face"):
            args[i] = CASES[arg]
        elif name == "sculpt" and i == 1 and arg == "head":
            args[i] = "头面"
    if name == "sculpt" or (name == "generate" and args[:1] == ["head"]):
        from head_workflow import finish, keep_generation_options, outputs
        options, tasks = outputs(args, sculpt=name == "sculpt")
        result, status = run([op, *options])
        if name == "generate" and isinstance(result, dict):
            keep_generation_options(result, argv)
        return finish(result, status, tasks, run)
    result, status = run([op, *args])
    if name == "example" and isinstance(result, dict) and "命令" in result:
        result = describe(result)
    return result, status
