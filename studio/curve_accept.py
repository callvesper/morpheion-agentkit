"""Independent readback, undo, occlusion and calibrated render checks."""

from morpheion_core import json_io as json
from pathlib import Path

from morpheion_core.core import check
import imprint_accept
import quad_accept
import ribbon_accept
import seam_accept


def pictures(quiet):
    from multiview_cli import example, run, scanlines
    from pose_cli import command
    from storage import canonical, sha

    doc, views, control = example()
    report, code = command([canonical(doc), canonical(control), "--面角"], True, quiet)
    check(code == 0 and report["回位"] and not report["已开档"], "对照面角读取失败")
    check(any(r["类型"] == "面角疑点" for r in report["选区"]), "面角未进定位")
    # Repeat an identical portrait view and verify its pixels independently.
    sample = run(doc, [*views, dict(views[-1], 名称="重复")], control, True)
    geom = {r["名称"]: r["求值摘要"] for r in report["分档"]}
    frames = sample["视图"]
    for key, frame in zip(sample["图片"], frames, strict=True):
        path = Path(sample["图片"][key])
        spec = frame["机位"]
        check(
            frame["求值摘要"] == geom[spec["姿势"]]
            and spec["名称"] == key
            and frame["pixel_provenance"] == "FITTED"
            and frame["sha256"] == sha(path)
            and json.loads(path.with_suffix(".json").read_bytes()) == frame,
            "实体图与对应姿势或相机不一致",
        )
    keys = [scanlines(Path(path)) for path in sample["图片"].values()]
    check(
        keys[-1] == keys[-2] and len(set(keys)) == 3,
        "重复机位不稳定或不同机位没有变化",
    )
    return dict(
        进程=report["进程"],
        出图数=len(frames),
        逐件几何一致=True,
        同机位相同=True,
        面角定位=True,
        回位=sample["回位"],
        已开档=sample["已开档"],
    )


def verify(quiet=True, photos=False):
    out = dict(
        定形=imprint_accept.verify(quiet),
        曲带=ribbon_accept.verify(quiet),
        顺角=quad_accept.verify(quiet),
        合缝=seam_accept.verify(quiet),
    )
    if photos:
        out["多视"] = pictures(quiet)
    pid = out["曲带"]["进程"]
    check(
        all(r["进程"] == pid and not r["已开档"] and r["回位"] for r in out.values()),
        "各试片没有共用空后台或未回位",
    )
    return dict(进程=pid, 回位=True, 已开档=0, **out)
