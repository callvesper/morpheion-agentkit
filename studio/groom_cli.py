"""Preview shared offsets on named lock layers. A saved copy gets an independent cold replay."""

import tempfile
from pathlib import Path

from morpheion_agentkit.core import check
from morpheion_agentkit.groom import Plan
from morpheion_agentkit.groom_case import along, example
from interpose_cli import file_run
from loft_payload import publish
from station import read_recipe
from storage import sha


def guide():
    return dict(
        用法="梳理 --示例 [--工程]，梳理 table.json，梳理 --试算 工程.blend table.json [--另存 copy-new.blend]",
        只读诊断="groom --trial model.blend probe.json，可附层次表。",
        诊断表示例=dict(对象=["Flow"],配方=dict(诊断=True)),
        示例=example(),
        沿束示例=along(),
        沿束控制="梳理 --沿束 [--工程]。沿束按主束弧长比例控制三轴位移、宽厚和捻角。沿束复验可加 --桌面。",
        复验="梳理自测、梳理复验、梳理复验 --桌面",
        定义="对明确的束组与随束施加同一截面位移及收幅，记录主伸缩、固定根段和沿指定方向的遮挡。",
        边界="格架前的静止发层与引导。检查各束自身和指定环的前缘采样。其余穿插和动作另验。",
    )


def command(args, detail=False):
    if len(args) in (3, 5) and args[0] == "--试算":
        return file_run(args, family="groom"), 0
    check(len(args) == 1 or args in (["--示例", "--工程"], ["--沿束", "--工程"]), "请查看 帮助 梳理")
    doc = along() if args[0] == "--沿束" else example() if args[0] == "--示例" else read_recipe(args[0])
    spec = doc["配方"] if type(doc) is dict and set(doc) == {"对象", "配方"} else doc
    plan = Plan(spec)
    result = dict(
        梳理表=str(publish(doc)),
        组数=len(plan.groups),
        指定束数=len(plan.members),
        检查数=len(plan.sensors),
        原输入=plan.digest,
    )
    if detail:
        result["配方"] = doc
    if len(args) == 2:
        from groom_study import export

        result.update(export(doc))
    return result, 0


def verify(arc=False):
    flag = "--沿束" if arc else "--示例"
    a, _ = command([flag, "--工程"])
    b, _ = command([flag, "--工程"])
    check(b["复用"] and a["冷开"] == b["冷开"], "梳理复用不同")
    with tempfile.TemporaryDirectory() as folder:
        source = a["原片"]
        dest = Path(folder) / "copy-new.blend"
        before = sha(Path(source))
        args = ["--试算", source, a["梳理表"]]
        trial, _ = command(args)
        actual, _ = command([*args, "--另存", str(dest)])
        check(
            sha(Path(source)) == before
            and trial["批次"] == actual["批次"]
            and actual["分层"] == a["冷开"]["测量"]
            and actual["冷开单撤"]
            and sha(dest) == actual["sha256"],
            "外部试算与梳理副本不符",
        )
    return dict(a, 复用一致=True, 外部另存=True)


def desktop(arc=False):
    from adaptive_desktop import run

    return run(
        review=("梳理", along() if arc else example(), ("试架", "试算", "装入", "核对", "整撤", "单束"))
    )
