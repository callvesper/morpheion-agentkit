"""Real tessellation checks and bounded shape changes on an anonymous pad."""

from morpheion_core import json_io as json
from pathlib import Path
from morpheion_core.core import check
from morpheion_core.function_mesh import unpack
from morpheion_core.pose import sparse, stamp


def example(gap=2.0):
    from pose_accept import paired_example

    doc, control, _ = paired_example(gap)
    p = unpack(doc["部件"][0]["形体"]["函数面"])[1]
    q = p.copy()
    q[220] += (0.55, 0.55, 0.01)
    control["形态"]["横移"]["软垫"] = sparse(p, q)
    control["复测"] += [
        dict(名称="偏移", 形态=dict(横移=1.0)),
        dict(名称="同动", 形态=dict(横移=1.0, 顶起=0.5)),
    ]
    return doc, control, [dict(形态="横移", 部件="软垫", 限移mm=0.12, 固定轴="Z", 保护=[221, 241])]


def verify(quiet):
    from quad_cli import run

    doc, control, requests = example()
    first, rc = run(doc, control, requests, True, True, quiet)
    check(not rc and not first["未过"] and first["回位"], "未能通过顺角回装")
    a, b = (first[k]["面角"]["软垫"] for k in ("原控", "试算"))
    check(a["局部非凸面峰数"] == 1 and not a["反向三角峰数"], "没有区分剖分与面角")
    check(b["局部非凸面峰数"] == b["反向三角峰数"] == b["退化三角峰数"] == 0, "试算残留面角")
    for key, label in (("原控制", "原控制摘要"), ("控制", "试算摘要")):
        check(stamp(json.loads(Path(first[key]).read_text())) == first[label], "原控制或试算无法复现")
    check(first["原控制摘要"] == stamp(control), "原控制被修改")
    bad, code = run(*example(0.1), True, False, quiet)
    check(code == 2 and any(r.get("交叉") for r in bad["未过"]) and "控制" not in bad, "邻件交叉未拦截")
    check(first["进程"] == bad["进程"] and bad["回位"], "未复用空场景")
    return dict(
        进程=first["进程"],
        已开档=0,
        回位=True,
        档数=first["试算"]["复测档数"],
        实际剖分反向=a["反向三角峰数"],
        修前非凸=a["局部非凸面峰数"],
        修后非凸=0,
        顺角=first["顺角"],
        交叉拦截=True,
        可取回原控=True,
    )
