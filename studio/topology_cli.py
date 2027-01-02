"""Content-addressed topology edits and replay on explicit source material."""

from hashlib import sha256
import re

from morpheion_core import json_io as json

from morpheion_core.core import check
from morpheion_core.density import FACET_LIMIT_MM, failures_at
from morpheion_core.pose import stamp, plan
from morpheion_core.retopology import Draft
from morpheion_core.routes import number
from loft_payload import path_for, publish, read, wire
from region_cli import independent
from session_client import study
from station import read_recipe
from storage import CACHE, atomic, canonical, digest

USAGE = "拓扑 配方 [操作数组] [--部件 名] [--笔 连雕数组] [--控制 controls.json [--扫段 N]] [--回装] [--形差上限 mm] [--法向上限 度] [--查 点号] [--测区 数组] [--明细]"
HISTORY = CACHE / "topology"


def help_text():
    return dict(
        用法=USAGE,
        减面="mesh --lod --example 或 mesh --lod grid.npz limits.json [out.npz]。规则四边网格或同点序三角网格。多姿三角网见 mesh --lod --example fold。用 mesh --lod --check poses.npz limits.json out.npz [evaluated.npz] 复查，可加 --intersections。加 --guard 保住高变形区及开边邻面，三角网另查接触增减。三角网加 --optimize 扩展重连并比较候选，自动打开 --guard。再加 --strict 限制各样本误差峰值。用 clips 区分动作，times 与 velocity 约束动作内相邻姿势。mesh --lod --capture spec.json new-dir 可取样并在 Blender 中回装复测。--check 末尾用 --output repaired.npz 只撤回超差改动。独立复验用 verify mesh --lod。详见 topology.md。",
        示例="拓扑 --示例 细分 / 平滑 / 环切 / 局部环切 / 改线 / 迁移 / 多级 / 段中",
        操作=["切边", "环切", "局部环切", "三角化", "改线", "并面", "优化", "细分"],
        输入=[dict(操作="细分", 定位=220, 半径=3, 保面=True, 保护=[214])],
        局部环切=dict(
            操作="局部环切",
            边=[220, 221],
            两侧步数=[3, 4],
            比例=0.38,
            止于组界=True,
            止于UV缝=False,
            保面=True,
        ),
        回看="拓扑 --撤回 T码 或 --重放 T码 [--步 N]。--迁移 T码 --笔 新笔数组 或 --控制 原网动作",
        回传="拓扑 --回传 T码 追加修形后的密网配方 [--限差 mm] [--定位]。默认重投影限差 0.001 mm",
        原笔="定位后用 拓扑 --取笔 B码 找回原笔，拓扑 --撤笔 B码 回到密网试笔前。",
        范围="保面按原面 0–2 对角线处理，和实际求值的双向形差需回装。未给操作只读网格。",
    )


def record(d, controls, pens):
    def save(v):
        return publish(v).stem if v is not None else None

    raw = dict(
        版本=1,
        部件=d.name,
        来源=save(d.source),
        操作=d.ops,
        原笔=save(dict(数组=pens)) if pens is not None else None,
        原控制=save(controls),
        结果=save(d.after),
        控制=save(d.control),
        映射=d.mapping,
    )
    key = "T" + digest(raw)[:20]
    check(not CACHE.is_symlink() and not HISTORY.is_symlink(), "拒绝链接目录")
    HISTORY.mkdir(parents=True, exist_ok=True)
    path = HISTORY / (key + ".json")
    check(not path.is_symlink(), "拒绝链接记录")
    if path.exists():
        check(recall(key) == raw, "拓扑记录损坏")
    else:
        atomic(path, raw)
    return key, raw


def recall(key):
    check(type(key) is str and re.fullmatch("T[a-f0-9]{20}", key), "无效拓扑码")
    path = HISTORY / (key + ".json")
    check(
        not HISTORY.is_symlink() and not CACHE.is_symlink() and not path.is_symlink() and path.is_file(),
        "找不到本机拓扑记录",
    )
    raw = json.loads(path.read_bytes())
    check(
        type(raw) is dict and raw.get("版本") == 1 and "T" + digest(raw)[:20] == key, "拓扑记录校验失败"
    )
    return raw


def identify(d, k):
    check(0 <= k < d.n, "点号超出当前网格")
    e = d.edges[(d.edges == k).any(1)]
    fs = d.owner[d.a == k]
    return dict(
        点号=k,
        坐标mm=d.p[k].round(8).tolist(),
        边界=bool(d.border[k]),
        价数=int(d.val[k]),
        邻点=e[e != k].tolist(),
        邻面=fs.tolist(),
    )


def evaluate(d, quiet, steps=None, back=None, focus=None, sweep=None):
    from pose_cli import interpolate

    before, after = d.before, d.after
    left, right = d.prior_control, d.control
    if back is not None:
        before, after, left, right = back
    if steps is not None:
        check(left is not None, "扫段需要控制")
        at = focus.get("档位") if focus else None
        left = interpolate(before, left, steps, only=at)
        right = interpolate(after, right, steps, only=at)

    # Preserve the same shape-key order as a published recipe, also for small inline cases.
    def ordered(value):
        data = wire(value)
        return json.loads(json.dumps(data, sort_keys=True)) if data is not None else None

    packet = dict(
        原=wire(before),
        新=wire(after),
        原控=ordered(left),
        新控=ordered(right),
        权重=wire(d.transfer.to_data()),
    )
    if getattr(d, "retained", None) is not None:
        packet["留点"] = wire(d.retained)
    if sweep is not None:
        packet["逐段"] = sweep
    if focus is not None:
        packet["峰值"] = focus
    report, meta = study(packet, {"拓扑复查": d.name}, quiet)
    return dict(进程=meta["进程"], 已开档=meta["已开档"], **report)


def verify(
    d, out, quiet, verbose, steps, surface, normal=None, *, back=None, error=0.0, focus=None, sweep=None
):
    if surface is None and all(row.get("保面") for row in d.ops):
        surface = FACET_LIMIT_MM
    if sweep is not None:
        check(steps is None and back is None and focus is not None, "逐段追峰需要原始关键档")
        sweep = dict(sweep, 形差上限=surface, 法向上限=normal)
    result = evaluate(d, quiet, steps, back, focus, sweep)
    plots = result.pop("峰图", None)
    failures = result.pop("未过")
    out.update(进程=result.pop("进程"), 已开档=result.pop("已开档"), 回位=result.pop("回位"))
    for row in result["分档"]:
        failures.extend(failures_at(row, surface, normal, error))
    if result["法向缺测"]:
        out["未覆盖"].append("存在退化的点法向")
    peak = max(result["分档"], key=lambda s: max(s["旧点法向差度"], s["新点法向差度"]))
    result.update(法向上限度=normal, 法向峰档=peak["名称"], 法向峰点=peak["法向峰点"])
    if verbose:
        result["法向峰点来源"] = d.transfer.describe(peak["法向峰点"])
    result["形差上限mm"] = surface
    result["形差峰档"] = max(result["分档"], key=lambda r: r["双向峰差mm"])["名称"]
    if not all(r.get("全部改面取样", True) for r in result["分档"]):
        out["未覆盖"].append("大范围改面每向仅抽至多 12000 个三角面")
    if not verbose:
        result.pop("分档")
        result.pop("基准")
    out["实际求值"] = result
    out["未过"].extend(failures)
    return plots


def history_inputs(mode, key, flags):
    h = recall(key)
    source = read(h["来源"])
    opts = {}
    if h["原控制"]:
        opts["--控制"] = read(h["原控制"])
    if h["原笔"]:
        opts["--笔"] = read(h["原笔"])["数组"]
    if mode == "--迁移":
        check("--笔" in flags or "--控制" in flags, "迁移需要提供原网新笔或原网控制")
    else:
        check("--笔" not in flags and "--控制" not in flags, "更换原网笔或控制请用 --迁移")
    opts.update(flags)
    ops = h["操作"]
    if "--步" in opts:
        i = opts.pop("--步")
        check(mode == "--重放" and 1 <= i <= len(ops), "重放步号越界，回到原面请用 --撤回")
        ops = ops[:i]
    return h, source, ops, opts


def _check_outputs(d, history, *, controls=True):
    # History stores published file addresses. pose.stamp is a separate,
    # private binding of the controls to their source, not a file address.
    def address(raw):
        return sha256(canonical(raw).encode()).hexdigest() if raw is not None else None

    check(address(d.after) == history["结果"], "重放与原记录不一致")
    if controls:
        check(address(d.control) == history["控制"], "重放与原控制不一致")


def replay(key, *, controls=True):
    """Reconstruct a complete source transaction, validating the original bindings."""
    h, doc, ops, opts = history_inputs("--重放", key, {})
    d = Draft(doc, h["部件"]).run(ops, opts.get("--笔"), opts.get("--控制") if controls else None)
    check(d.mapping == h["映射"], "重放与原拓扑记录不一致")
    _check_outputs(d, h, controls=controls)
    return d


def command(args, verbose=False, quiet=True):
    args = list(args)
    check(args and args.count("-") <= 1, USAGE)
    if args[0] == "--减面":
        from grid_lod_cli import command as reduce_grid

        return reduce_grid(args[1:]), 0
    flags = {}
    for opt in (
        "--回装",
        "--定位",
        "--部件",
        "--控制",
        "--笔",
        "--测区",
        "--扫段",
        "--形差上限",
        "--法向上限",
        "--查",
        "--限差",
        "--步",
    ):
        if opt not in args:
            continue
        j = args.index(opt)
        args.pop(j)
        check(opt not in args, "重复选项 " + opt)
        if opt in ("--回装", "--定位"):
            flags[opt] = True
            continue
        check(j < len(args), USAGE)
        v = args.pop(j)
        if opt in ("--笔", "--控制", "--测区"):
            v = read_recipe(v)
            check(type(v) is (dict if opt == "--控制" else list), opt + " 格式错误")
        elif opt in ("--步", "--扫段", "--查"):
            check(v.isdecimal() and len(v) <= 7, opt + " 需要整数")
            v = int(v)
        elif opt in ("--形差上限", "--法向上限", "--限差"):
            v = number(float(v), 0, 180 if opt == "--法向上限" else 80, opt)
        flags[opt] = v
    check(args, USAGE)
    name = flags.pop("--部件", None)
    history = None
    back = None
    mode = args[0]
    check("--限差" not in flags or mode == "--回传", "限差只用于回传")
    check("--步" not in flags or mode == "--重放", "步号只用于重放")
    check("--定位" not in flags or mode == "--回传", "回传定位请指定 --回传")
    if mode in ("--取笔", "--撤笔"):
        from review_cli import retrieve

        check(len(args) == 2 and not flags and name is None, "拓扑 --取笔 B码 或 --撤笔 B码")
        return retrieve(args[1], mode == "--撤笔"), 0
    if mode == "--撤回":
        check(len(args) == 2 and not flags and name is None, "拓扑 --撤回 T码")
        h = recall(args[1])
        out = dict(已回到原配方=True, 拓扑码=args[1])
        for k, j in (("来源", "配方"), ("原控制", "控制")):
            if h[k]:
                read(h[k])
                out[j] = str(path_for(h[k]))
        return out, 0
    if mode in ("--重放", "--迁移", "--回传"):
        check(
            name is None and len(args) == (3 if mode == "--回传" else 2),
            "拓扑 --重放 T码 / --迁移 T码 / --回传 T码 密网配方",
        )
        history, doc, ops, flags = history_inputs(mode, args[1], flags)
        name = history["部件"]
        if mode == "--回传":
            back = independent(read_recipe(args[2]))
    elif mode == "--示例":
        from topology_accept import example

        check(
            len(args) <= 2 and name is None and not ({"--控制", "--笔"} & flags.keys()),
            "示例自带部件与笔控",
        )
        doc, name, ops, pens, control = example(args[1] if len(args) > 1 else "细分")
        flags.update({"--笔": pens, "--控制": control})
    else:
        check(1 <= len(args) <= 2, USAGE)
        doc = independent(read_recipe(args[0]))
        if len(args) == 1:
            check(flags.keys() <= {"--查"}, "查网格只收部件名和点号。编辑时另给操作数组")
            draft = Draft(doc, name)
            data = dict(
                部件=draft.name,
                网格=draft.original.stats(verbose),
                可增点=draft.budget - draft.original.n,
            )
            if "--查" in flags:
                data["查点"] = identify(draft.original, flags["--查"])
            return data, 0
        ops = read_recipe(args[1])
    pens, control = flags.get("--笔"), flags.get("--控制")
    check("--扫段" not in flags or control is not None, "扫段需要控制")
    if name is None and control is not None:
        name = control.get("主件")
    d = Draft(doc, name).run(ops, pens, control)
    if history and len(ops) == len(history["操作"]):
        check(d.mapping == history["映射"], "原拓扑权重已变，请重新布线")
        if mode != "--迁移":
            _check_outputs(d, history)
    out = dict(
        部件=d.name,
        步数=len(ops),
        前后点数=[d.original.n, d.net.n],
        前后面数=[len(d.original.faces), len(d.net.faces)],
        迁移=d.migration,
        未覆盖=[],
        未过=[],
        提示=[],
    )
    if verbose:
        out.update(
            操作=ops,
            步骤=d.steps,
            原网=d.original.stats(True),
            新网=d.net.stats(True),
            映射摘要=d.mapping,
        )
    if "--查" in flags:
        k = flags["--查"]
        out["查点"] = dict(**identify(d.net, k), 原点权重=d.transfer.describe(k))
    if "--测区" in flags:
        from morpheion_core.density import compare

        check(back is None, "测区用于原网向密网的对照")
        out["测区"] = compare(d, flags["--测区"], verbose)
        for zone in out["测区"]:
            if zone["原窗口"]["新缺测"]:
                out["未覆盖"].append(dict(原网定位=zone["定位"], 密网原窗口缺测=zone["原窗口"]["新缺测"]))
            if zone["原窗口"]["新增缺测"]:
                out["提示"].append(dict(原网定位=zone["定位"], 新增缺测=zone["原窗口"]["新增缺测"]))
    if not control:
        out["未覆盖"].append("未指定动作")
    elif d.migration["未指定作用域"]:
        out["未覆盖"].append("部分动作未声明作用域")
    for row in d.steps:
        a, b = row["区内最小角度"]
        if b < 15 and b < a - 0.01:
            out["提示"].append(dict(步=row["步"], 原因="出现更小的锐角", 区内最小角度=[a, b]))
        if row.get("重铺对数"):
            out["提示"].append(dict(步=row["步"], 重铺UV面对=row["重铺对数"]))
    if back is not None:
        return return_edits(d, back, flags, out, quiet, verbose, args[1])
    limit = flags.get("--形差上限")
    if flags.get("--回装") or control is not None or limit is not None or "--法向上限" in flags:
        verify(d, out, quiet, verbose, flags.get("--扫段"), limit, flags.get("--法向上限"))
    else:
        out["未覆盖"].append("未回装，未查实际三角面、穿插与表面距离")
    if out["未过"]:
        return out, 2
    key, h = record(d, control, pens)
    out.update(拓扑码=key, 配方=str(path_for(h["结果"])))
    if d.control:
        out["控制"] = str(path_for(h["控制"]))
    if mode == "--示例" or verbose:
        out["起点"] = str(path_for(h["来源"]))
    return out, 0


def return_edits(d, fine, flags, out, quiet, verbose, key):
    from morpheion_core.review_data import PIN_LIMIT

    trace = {} if flags.get("--定位") or verbose else None
    coarse, r = d.back(fine, trace=trace)
    tolerance = flags.get("--限差", 0.001)
    out.update(来源拓扑码=key, 回传=dict(**r, 限差mm=tolerance))
    if trace is not None:
        from review_cli import describe_return

        describe_return(d, fine, key, trace, out, quiet, verbose, flags.get("--定位", False))
    if r["保护点重投影峰差mm"] > PIN_LIMIT:
        out["未过"].append("粗网无法保持密网保护点")
        return out, 2
    if r["重投影峰差mm"] > tolerance:
        out["未过"].append("粗网不能表达这部分位移，重投影超限")
        return out, 2
    low = high = None
    if d.control:
        from morpheion_core.atelier import component

        shape = component(fine, d.name)["形体"]
        from morpheion_core.loft import build
        from morpheion_core.retopology import bind

        p = trace["p"] if trace is not None else build(shape)[0]["v"]
        fine = bind(fine, d.name, p, d.net, component(fine, d.name)["面组"], stamp(fine))
        low = dict(d.program, 来源=stamp(coarse))
        high = dict(d.control, 来源=stamp(fine))
        plan(fine, high)
        plan(coarse, low)
    verify(
        d,
        out,
        quiet,
        verbose,
        flags.get("--扫段"),
        flags.get("--形差上限"),
        flags.get("--法向上限"),
        back=(coarse, fine, low, high),
        error=r["重投影峰差mm"],
    )
    if out["未过"]:
        return out, 2
    out["配方"] = str(publish(coarse))
    if low:
        out["控制"] = str(publish(low))
    return out, 0
