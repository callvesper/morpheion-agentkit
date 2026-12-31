from station import read_recipe
from session_client import study
from morpheion_agentkit.core import check
from morpheion_agentkit.pose import plan
from loft_payload import wire


def diagnosis(out, meta, verbose, locate):
    from morpheion_agentkit.packet import pose_tickets

    tickets = pose_tickets(out)
    if verbose or locate:
        out["选区"] = tickets
    else:
        out["选区数"] = len(tickets)
    if not verbose:
        for k in ("分档", "重放笔", "作用域", "静止指纹"):
            out.pop(k, None)
    return dict(进程=meta["进程"], 已开档=meta["已开档"], **out), 2 if out["未过"] else 0


def command(args, verbose, quiet):
    steps = None
    args = list(args)
    windows = None
    if "--视窗" in args and "--试笔" not in args:
        i = args.index("--视窗")
        check(i + 1 < len(args) and args.count("--视窗") == 1, "动作 --视窗 需要标尺数组")
        windows = read_recipe(args[i + 1])
        check(type(windows) is list and windows, "视窗需要非空标尺数组")
        del args[i : i + 2]
        if "--定位" not in args:
            args.append("--定位")
    corners = "--面角" in args
    if corners:
        check(args.count("--面角") == 1 and "--试笔" not in args, "面角只读检查动作，不接受试笔或重复选项")
        args.remove("--面角")
        if "--定位" not in args:
            args.append("--定位")
    if "--扫段" in args:
        i = args.index("--扫段")
        check(
            args.count("--扫段") == 1 and i + 1 < len(args) and args[i + 1].isdigit(),
            "--扫段 需要每段步数",
        )
        steps = int(args[i + 1])
        del args[i : i + 2]
        if "--试笔" not in args and "--定位" not in args:
            args.append("--定位")
    if "--示例" in args:
        from pose_accept import paired_args

        check(
            len(args) == len(set(args)) >= 2 and set(args) <= {"--示例", "--试笔", "--定位"},
            "动作 --示例 仅支持 --试笔 或 --定位，可同时指定",
        )
        sample = paired_args()
        args = (sample if "--试笔" in args else sample[:2]) + (["--定位"] if "--定位" in args else [])
    check(
        len(args) >= 2 and args.count("-") <= 1,
        "动作 assembly.json controls.json [--定位 | --试笔 points.json | [--样件 [--补光 数值]] [--静帧 名称]] [--明细]",
    )
    source, edits = map(read_recipe, args[:2])
    if steps is not None:
        edits = interpolate(source, edits, steps)
    flags = args[2:]
    locate = "--定位" in flags
    if locate:
        flags.remove("--定位")
        check("--定位" not in flags, "重复指定 --定位")
        if "--试笔" not in flags:
            check(not flags, "动作定位仅检查当前档位，不写样件或静帧")
            out, meta = study(
                dict(基准=wire(source), 控制=wire(edits)),
                dict(动作=dict(样件=False, 静帧=[], 定位=True, 面角=corners, 视窗=windows)),
                quiet,
            )
            if steps is not None:
                peaks(out, edits, steps)
            return diagnosis(out, meta, verbose, True)
    if "--试笔" in flags:
        opts = dict(部件=edits.get("主件") if isinstance(edits, dict) else None, 量尺=None, 视窗=None)
        seen = set()
        while flags:
            key = flags.pop(0)
            check(
                key in ("--试笔", "--部件", "--量尺", "--视窗") and key not in seen and flags,
                "动作试笔只收 --试笔、--部件、--量尺、--视窗各一项，不写样件或静帧",
            )
            seen.add(key)
            v = flags.pop(0)
            value = v if key == "--部件" else read_recipe(v)
            if key in ("--量尺", "--视窗"):
                check(type(value) is list and value, key + " 需要非空数组")
            opts["笔" if key == "--试笔" else key[2:]] = value
        out, meta = study(dict(基准=wire(source), 控制=wire(edits)), dict(动作试笔=opts), quiet)
        if steps is not None:
            peaks(out, edits, steps)
        return diagnosis(out, meta, verbose, locate)
    _, _, cases = plan(source, edits)
    snapshots = []
    save = False
    fill = None
    while flags:
        op = flags.pop(0)
        if op == "--样件" and not save:
            save = True
        elif op == "--补光" and flags and fill is None:
            fill = float(flags.pop(0))
        elif op == "--静帧" and flags:
            snapshots.append(flags.pop(0))
        else:
            raise ValueError("未知动作选项、重复或缺值 " + op)
    check(
        len(set(snapshots)) == len(snapshots)
        and set(snapshots) <= {c[0] for c in cases}
        and len(snapshots) <= 8,
        "静帧请给不重复的复测名称，最多8项",
    )
    check(fill is None or (save and 0 <= fill <= 2), "样件补光需要 --样件，范围0–2")
    out, meta = study(
        dict(基准=wire(source), 控制=wire(edits)),
        dict(动作=dict(样件=save, 静帧=snapshots, 补光=fill or 0)),
        quiet,
    )
    failed = out["未过"]
    if "样件" in out:
        from pathlib import Path

        out["样件编号"] = Path(out["样件"]).parent.name
    if not verbose:
        out.pop("分档", None)
        out.pop("回读", None)
        out["作用域"] = list(out["作用域"])
    return dict(进程=meta["进程"], 已开档=meta["已开档"], **out), 2 if failed else 0


def interpolation_grid(doc, program, steps):
    from morpheion_agentkit.pursuit import sample_grid

    return sample_grid(plan(doc, program, leaks=[])[2], steps)


def interpolate(doc, program, steps, *, only=None):
    """A single known target can be replayed even in a trajectory longer than one batch."""
    grid = interpolation_grid(doc, program, steps)
    samples = [s for s in grid if s]
    if only is None:
        check(len(grid) - 1 <= 48, "每段 2–48 步，累计至多 48 步，请缩短关键档序列或用 --追峰 分批")
    elif len(grid) - 1 > 48:
        samples = samples[:1] if only == "静止" else [s for s in samples if s["名称"] == only]
        check(samples, "找不到指定动作档位")
    return dict(program, 复测=samples)


def peaks(out, program, steps):
    rows = out["分档"]
    poses = {r["名称"]: r for r in program["复测"]}

    def peak(read):
        valid = [(r, read(r)) for r in rows if read(r) is not None]
        if not valid:
            return None
        row, value = max(valid, key=lambda pair: pair[1])
        return dict(
            读数=value,
            姿势=poses.get(row["名称"], dict(名称="静止")),
            并列档数=sum(v == value for r, v in valid),
        )

    summary = dict(
        每段步数=steps,
        实测档数=len(rows),
        静区峰移mm=peak(lambda r: r["静区峰移mm"]),
        求值峰差mm=peak(lambda r: r["求值峰差mm"]),
        穿插档=[
            r["名称"]
            for r in rows
            if r["自交"] or r["交叉"] or r.get("试笔", {}).get("交叉") or r.get("试笔", {}).get("自交")
        ],
        范围="从静止按所给顺序线性插值，XYZ 欧拉角按分量插值。仅覆盖采样时刻。",
    )
    if "试笔" in rows[0]:
        summary["折角差度"] = peak(lambda r: r["试笔"].get("形变", {}).get("折角差度"))
        if summary["折角差度"]:
            label = summary["折角差度"]["姿势"]["名称"]
            hot = next(r["试笔"]["形变"] for r in rows if r["名称"] == label)
            summary["折角差度"]["峰边点号"] = hot["折角峰边"]
        summary["形变缺测"] = [r["名称"] for r in rows if "形变" not in r["试笔"]]
        summary["保护峰移mm"] = peak(lambda r: r["试笔"]["保护"]["峰移mm"])
        summary["静区峰移mm"] = peak(lambda r: max(r["静区峰移mm"], r["试笔"]["有笔静区"]["峰移mm"]))
        summary["主伸缩偏差"] = peak(
            lambda r: (
                max(abs(v - 1) for v in r["试笔"]["形变"]["主伸缩比"]) if "形变" in r["试笔"] else None
            )
        )
    out["扫段"] = summary
