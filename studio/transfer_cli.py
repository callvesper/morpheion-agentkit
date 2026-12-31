"""Share one measured change of motion across an explicit mesh group."""


from morpheion_agentkit.core import check
from morpheion_agentkit.transfer import Plan
from morpheion_agentkit.transfer_case import example
from interpose_cli import file_run, verify_copy
from loft_payload import publish
from station import read_recipe


def guide():
    return dict(
        用法="转移 --示例 [--柔摆] [--工程]，转移 table.json，转移 --试算 工程.blend table.json [--另存 copy-new.blend]",
        示例=example(),
        复验="转移自测、转移复验 [--柔摆] [--桌面]",
        柔摆="指定已设动作的姿态骨，采集静梢轨迹，计算带阻尼的位移。转移复验 --柔摆 验证薄片与根部。",
        定义="把新旧刚体动作差应用于成组活动网格。一个七点控制网格实时驱动，作用段可按轴向、径向或球面计算。",
        保护="可指定保护点。保留原键、有效骨架和原改摆。查组内、列明邻件以及自查清单。",
        约定="按世界毫米给出锚点与轴、同一枢轴的新旧位置、相对旋转和附加量。时段须覆盖场景并包括轨迹所有节点。",
        限制="仅复测所给时刻。未列入自查的饰组保留原有重叠，需额外检查。改动外部驱动后请重新捕捉。",
    )


def command(args, detail=False):
    if len(args) in (3, 5) and args[0] == "--试算":
        return file_run(args, family="transfer"), 0
    sway = "--柔摆" in args
    if sway:
        check(
            args in (["--示例", "--柔摆"], ["--示例", "--柔摆", "--工程"], ["--示例", "--工程", "--柔摆"]),
            "请使用 转移 --示例 --柔摆 [--工程]",
        )
        args = [x for x in args if x != "--柔摆"]
    check(len(args) == 1 or args == ["--示例", "--工程"], "请查看 帮助 转移")
    if sway:
        from morpheion_agentkit.sway_case import example as swing

        doc = swing()
    else:
        doc = example() if args[0] == "--示例" else read_recipe(args[0])
    check(
        type(doc) is dict and set(doc) == {"对象", "配方"} and type(doc["对象"]) is str and doc["对象"],
        "请指定对象和配方",
    )
    from morpheion_agentkit.pose import stamp

    spec = doc["配方"]
    if type(spec) is dict and "柔摆" in spec:
        from morpheion_agentkit.sway import Motion

        m = Motion(spec)
        titles = m.primary
        counts = len(m.samples)
        knots = len(m.times)
        refs = m.neighbours
    else:
        p = Plan(spec)
        titles, counts, knots, refs = p.targets, len(p.times), len(p.knots), p.neighbours
    check(doc["对象"] in titles, "对象应属于转移组")
    info = dict(
        转移表=str(publish(doc)), 目标=titles, 时刻=counts, 节点数=knots, 输入=stamp(spec), 邻件=refs
    )
    if detail:
        info["配方"] = doc
    if len(args) > 1:
        if sway:
            from sway_study import export
        else:
            from transfer_study import export

        info.update(export(doc))
    return info, 0


def verify(sway=False):
    return verify_copy(command, "转移", *(["--柔摆"] if sway else []))


def desktop(sway=False):
    from adaptive_desktop import run

    if sway:
        from morpheion_agentkit.sway_case import example as swing

        return run(review=("柔摆", swing(), ("原片", "试算", "装入", "复测", "峰帧", "单撤", "手调")))
    return run(review=("转移", example(), ("原片", "试算", "装入", "复测", "峰帧", "单撤", "手调")))
