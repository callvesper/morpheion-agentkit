"""Shared help index and lazy dispatch for regular command families."""

from importlib import import_module
from morpheion_core.core import check


# One public spelling per operation. The values are internal dispatch IDs, also
# used in saved JSON. Do not translate recipe fields, names or caller paths.
def pairs(rows):
    items = [s.split(":", 1) for s in rows.split()]
    result = dict(items)
    check(len(items) == len(result) and all(k.isascii() for k in result), "重复或非法命令")
    return result


GROUPS = {
    "geometry": pairs("""
        generate:函数 loft:放样 stock:通用件 preview:试修 brush:笔刷 layers:分层 series:连雕
        adaptive:自适应 bake:定形 sculpt:雕刻 fit:贴合 smooth:顺角 stitch:合缝
        cloth:裁片 transfer:转移 drape:叠片 flare:扩口 cladding:覆层 allowance:适衣 hem:改摆
        ornaments:饰组 locks:发束 groom:梳理 strand:沿束
    """),
    "diagnostics": pairs("""
        surface-scan:曲面扫描 diagnose:诊断 report-diagnose:报告诊断 inspect:形检 station:测站 detail:细检 outline:轮廓 region:区域 assembly:组检
        protect:局部保护 review:复核 probe:图点 view:视窗 views:多视 grid:格纹
    """),
    "dynamics": pairs("""
        rig:骨架 weights:权重 motion:动作 phase:相位 overlap:搭盖 sections:关节剖面 flex:关节弧
        joint:关节 hinge:折角 relay:回传 response:联动 contact:碰撞 interpose:补样 cohort:同移
    """),
    "topology": pairs("mesh:拓扑 refine:补点 compare:对照"),
    "anatomy": pairs("""
        measure:量体 scan:扫截 ratios:比例 profile:侧线 benchmark:对标 body:全身对标 curves:曲线对标 hip:胯部
    """),
    "engineering": pairs("""
        init:起稿 plan:计划 report:报告查阅 audit:运行审计 dataset:样本集 example:示例 export:交付导出 project:工程 sample:取色 material:材质 grade:调色
        edition:复调 slot:分槽 glass:透光 camera:摄影 pick:取面 rim:轮廓边 cover:遮挡 gallery:样册 burst:连拍
    """),
}
COMMANDS = {k: v for group in GROUPS.values() for k, v in group.items()}
SESSION = pairs("start:开始 status:状态 refresh:刷新工具 stop:结束 plugins:插件指引")
TESTS = {
    **COMMANDS,
    **pairs("surface:曲面 peak:追峰 faces:面检 head:头坯 polish:精修 batch:批量 shape:量形 character:角色拟合"),
}
WORKFLOWS = {
    "geometry": ["example knob > knob.json", "loft knob.json --validate", "export knob.json knob.blend --verify", "inspect --delivery --example > checks.json", "inspect --delivery knob.blend --spec checks.json", "verify loft"],
    "diagnostics": [
        "help outline",
        "protect --example report",
        "protect report/recipe.json review-out",
        "verify protect",
    ],
    "dynamics": [
        "sections --example poses",
        "sections poses/recipe.json sections-out",
        "weights --compare --example > run.json",
        "rig --report run.json --baseline",
        "rig --report run.json --project",
        "verify weights --project",
    ],
    "topology": ["mesh --example migrate --validate", "help refine", "verify mesh"],
    "anatomy": [
        "figure list",
        "plan upper-body",
        "plan hand",
        "plan foot",
        "plan twist",
        "figure face --section figure/face.json",
        "figure convert --style anime --sex female --type general --region face --input eye_chin=100",
        "figure convert --style anime --sex female --type general --region hand --input index_length=80",
        "body --example body-in",
        "body body-in/recipe.json body-out",
        "curves --example curves-in",
        "curves curves-in/recipe.json curves-out",
        "verify hip",
    ],
    "engineering": ["status", "plugins", "init --new project-dir", "stop"],
}
# Regular families have command, guide, run, verify and desktop entry points.
MODULES = dict(
    调色="grade",
    转移="transfer",
    叠片="drape",
    扩口="flare",
    覆层="cladding",
    适衣="allowance",
    改摆="hem",
    透光="glass",
    分槽="slot",
    复调="edition",
    梳理="groom",
    同移="cohort",
    补样="interpose",
    碰撞="contact",
    联动="response",
    取面="pick",
    轮廓边="rim",
    遮挡="cover",
    相位="phase",
    关节弧="flex",
    折角="hinge",
    关节="bend",
    饰组="orn",
    裁片="cloth",
    发束="lock",
)
TEST_MODULE = {"折角", "关节", "饰组", "裁片", "发束"}
EXTRAS = {"转移": ("--柔摆", "sway"), "适衣": ("--联片", "joined")}
PAIR = set(MODULES) | set(
    "骨架 权重 曲面 拓扑 测站 补点 追峰 对照 面检 头坯 角色拟合 函数 放样 连拍 样册 沿束 摄影 材质 回传 通用件 量体".split()
)
ACCEPT_ONLY = set("起稿 胯部 顺角 精修 连雕 批量 动作 量形 全身对标 曲线对标 局部保护 关节剖面 搭盖".split())
ALIASES = {"顺角自测": "曲面自测"}
CHECKS = {k + "自测" for k in PAIR} | {k + "复验" for k in PAIR | ACCEPT_ONLY} | set(ALIASES)


def checks():
    return {
        verb: sorted(k for k, v in TESTS.items() if v + suffix in CHECKS)
        for verb, suffix in (("test", "自测"), ("verify", "复验"))
    }


def overview(detail):
    result = dict(
        workbenches={k: list(g) for k, g in GROUPS.items()},
        session=list(SESSION),
        usage=["init", "help geometry", "help --index", "help --capabilities", "help example", "help locks --pretty", "help plan", "plan --schema", "plan local-fit", "help diagnostics", "status --log --days 2", "test", "verify"],
        范围="独立空场景 · 显式输入 · 毫米",
    )
    if detail:
        result.update(checks=checks(), workflows=WORKFLOWS, figure="figure list")
    return result


def guide(name):
    if name in GROUPS:
        return dict(workbench=name, commands=GROUPS[name], steps=WORKFLOWS[name])
    if name == "验证":
        return checks()
    if name == "计划":
        return dict(用法="plan TOPIC", 示例="plan section-fit")
    if name == "示例":
        from recipes import GENERATORS, STUDIES

        return dict(
            用法="示例 名称，函数试样可加 --源码",
            函数=list(GENERATORS),
            配方=list(STUDIES),
        )


def dispatch(args, verbose):
    op = args[0]
    if op == "帮助" and len(args) == 2:
        if args[1] in MODULES:
            return import_module(MODULES[args[1]] + "_cli").guide(), 0
        data = guide(args[1])
        if data is not None:
            return data, 0
    if op in MODULES:
        return import_module(MODULES[op] + "_cli").command(args[1:], verbose)
    key = op[:-2]
    if key not in MODULES or op not in CHECKS:
        return None
    module = MODULES[key]
    if op.endswith("自测"):
        check(len(args) == 1, "自测不接受额外选项")
        return import_module(module + "_test").run(), 0
    opts = set(args[1:])
    allowed = {"--桌面"}
    if key in EXTRAS:
        allowed.add(EXTRAS[key][0])
    if key == "透光":
        allowed.add("--出图")
    check(
        len(opts) == len(args) - 1 and opts <= allowed and opts != {"--出图", "--桌面"},
        "复验选项无效",
    )
    desktop = "--桌面" in opts
    if desktop and key in {"取面", "轮廓边"}:
        module = "photo"
    target = import_module(module + ("_test" if key in TEST_MODULE else "_cli"))
    fn = target.desktop if desktop else target.verify
    if key in EXTRAS:
        flag, kw = EXTRAS[key]
        return fn(**{kw: flag in opts}), 0
    if key == "透光" and not desktop:
        return fn("--出图" in opts), 0
    return fn(), 0
