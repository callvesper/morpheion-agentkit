"""An explicit rigid group has one set of motion channels and multiple members."""

import tempfile
from pathlib import Path

from morpheion_agentkit.cohort import Roster
from morpheion_agentkit.cohort_case import example
from morpheion_agentkit.core import check
from interpose_cli import file_run
from loft_payload import publish
from station import read_recipe
from storage import sha


def guide():
    return dict(
        用法="同移 --示例 [--工程]，同移 table.json，同移 --试算 工程.blend table.json [--另存 copy-new.blend]",
        示例=example(),
        复验="同移自测、同移复验、同移复验 --桌面",
        定义="用明确的骨骼动作和参照网格拟合整组刚性修正。保留组内原有相对运动与整数帧。",
        边界="参照点同权，参照超差时拒绝。组内原有相交、周围未选物件和未采时刻需另验。",
    )


def command(args, detail=False):
    if len(args) in (3, 5) and args[0] == "--试算":
        result = file_run(args, family="cohort")
        if not detail:
            result.pop("逐组轨迹", None)
        return result, 0
    check(len(args) == 1 or args == ["--示例", "--工程"], "请查看 帮助 同移")
    doc = example() if args[0] == "--示例" else read_recipe(args[0])
    spec = doc["配方"] if type(doc) is dict and set(doc) == {"配方", "对象"} else doc
    plan = Roster(spec)
    result = dict(
        同移表=str(publish(doc)),
        组数=len(plan.groups),
        成员=plan.members,
        原输入=plan.digest,
        时刻数=len(plan.times),
    )
    if detail:
        result["配方"] = doc
    if len(args) == 2:
        from cohort_study import export

        result.update(export(spec))
    return result, 0


def verify():
    a, _ = command(["--示例", "--工程"])
    b, _ = command(["--示例", "--工程"])
    check(b["复用"] and a["冷开"] == b["冷开"], "同移复用不同")
    with tempfile.TemporaryDirectory() as folder:
        source = a["原片"]
        dest = Path(folder) / "copy-new.blend"
        before = sha(Path(source))
        args = ["--试算", source, a["同移表"]]
        trial, _ = command(args)
        actual, _ = command([*args, "--另存", str(dest)])
        check(
            sha(Path(source)) == before
            and trial["批次"] == actual["批次"]
            and actual["组"] == a["冷开"]["测量"]
            and actual["冷开单撤"]
            and sha(dest) == actual["sha256"],
            "外部试算与同移副本不符",
        )
    return dict(a, 复用一致=True, 外部另存=True)


def desktop():
    from adaptive_desktop import run

    return run(review=("同移", example(), ("试架", "试算", "装入", "峰帧", "整撤")))
