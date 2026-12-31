"""A pressure pulse moves through a welded seam. Verify actual protected material points."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
import numpy as np

from morpheion_core.core import check
from interpose_study import inventory, reject
from paint_study import module
from storage import canonical, digest, sha


def export(doc):
    from scene_study import export_study

    def checked(row):
        v = row["适衣"]
        check(
            row["输入"] == digest(doc)
            and row["单撤"]
            and row["缝点一致"]
            and row["试算复位"]
            and row["静态"]["留键数"] == 1
            and v["采样时刻数"] == 37
            and v["保护点数"] == 290
            and len(row["保护"]) >= 9
            and v["移动缝点数"] >= 8
            and v["可动缝点数"] == 20
            and v["固定缝点数"] == 5
            and v["采后最小点距mm"] >= 0.65
            and v["承载原相交时刻数"] > 0
            and min(v["分片移动点"].values()) > 40
            and v["读回峰差mm"] < 0.001,
            "联片复验有差异",
        )

    result = export_study("联片", doc, __file__, checked)
    src = Path(result["工程"]).with_name("source-panel.blend")
    check(
        src.is_file() and not src.is_symlink() and sha(src) == result["冷开"]["原件sha256"], "联片原件变化"
    )
    return dict(result, 原片=str(src))


def surfaces(c, kit, obj, plan):
    hs = module(kit, "hem_scene")
    time = c.scene.frame_current, c.scene.frame_subframe
    try:
        return np.asarray([hs.read(c, obj, t, 1000.0) for t in plan.times])
    finally:
        c.scene.frame_set(time[0], subframe=time[1])


def inspect(c, kit, obj, plan):
    Cloth = module(kit, "cloth").Cloth
    sample = module(kit, "allowance_case")
    f = module(kit, "live").fingerprint
    cloth = Cloth(sample.pattern())
    lhs, rhs = cloth.idx["左片"], cloth.idx["右片"]
    check(np.array_equal(lhs[:, -1], rhs[:, 0]), "合缝点序不同")
    return f(surfaces(c, kit, obj, plan)), cloth, plan.bind(cloth).mask, lhs[:, -1]


def create(c, kit, doc, model):
    import bpy

    hs = module(kit, "allowance_scene")
    sample = module(kit, "allowance_case")
    static, _, _ = sample.build(c, False, joined=True)
    test = hs.evaluate(c, static, sample.example(False, joined=True)["配方"], install=True)
    check(hs.replay(c, static)["移动缝点数"] > 0, "静止联片未带动缝边")
    hs.revoke(c, static)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ob, ball, fence = sample.build(c, joined=True)
    c.scene.frame_set(3, subframe=0.75)
    src = model.with_name("source-panel.blend")
    check(
        not src.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(src), copy=True, compress=True),
        "联片原稿保存失败",
    )
    before = inventory()
    spec = doc["配方"]
    plan = hs.Plan(spec)
    digest0, cloth, mask, edge = inspect(c, kit, ob, plan)
    state = hs.original(c, ob, False)
    old = surfaces(c, kit, ob, plan)

    def ok():
        check(
            inventory() == before
            and hs.original(c, ob, False) == state
            and c.scene.frame_current_final == 3.75
            and np.array_equal(old, surfaces(c, kit, ob, plan)),
            "联片试算未恢复",
        )

    guard = []
    preview = hs.evaluate(c, ob, spec)
    ok()

    def block(raw, **opts):
        guard.append(reject(lambda: hs.evaluate(c, ob, raw, install=True, **opts)))
        ok()

    block({k: v for k, v in spec.items() if k != "联片"})
    block(dict(spec, 联片=[]))
    block(dict(spec, 联片=["右片", "右片"]))
    block(dict(spec, 联片=["未知片"]))
    block(dict(spec, 保护行=19, 过渡行=0))
    block(dict(spec, 半径mm=81.0), expected=preview["批次"])
    block(dict(spec, 限移mm=2.0))
    fence.delta_location.x = -0.168
    block(spec)
    fence.delta_location.x = 0.0
    block(spec, validator=lambda *_: False)
    stats = hs.evaluate(c, ob, spec, expected=preview["批次"], install=True)
    check(stats == dict(preview, 写入=True), "装入与试算不一致")
    actual = surfaces(c, kit, ob, plan)
    move = actual - old
    on_seam = np.max(np.linalg.norm(move[:, edge], axis=2), axis=0)
    check(
        np.array_equal(old[:, ~mask], actual[:, ~mask])
        and not on_seam[:5].any()
        and on_seam.max() > 8
        and np.sum(on_seam > 1.0e-5) == stats["移动缝点数"]
        and np.max(abs(move[:, : cloth.n] - move[:, cloth.n :])) < 0.0001,
        "固定行、厚度或缝边不符",
    )
    data = dict(
        原件sha256=sha(src), 保护=guard, 原面=digest0, 静态=test, 装后缝点=hs.fingerprint(actual[:, edge])
    )
    c.scene["联片检查"] = canonical(data)
    check(
        not model.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(model), compress=True),
        "联片保存失败",
    )


def cold(c, kit, doc, model):
    hs = module(kit, "allowance_scene")
    obj = c.scene.objects[doc["对象"]]
    plan = hs.Plan(doc["配方"])
    info = json.loads(c.scene["联片检查"])
    stats = hs.replay(c, obj)
    idx = inspect(c, kit, obj, plan)[3]
    surface = surfaces(c, kit, obj, plan)
    check(hs.fingerprint(surface[:, idx]) == info["装后缝点"], "双片冷开缝点变化")
    original = obj["裁片配方"]
    obj["裁片配方"] = original + " "
    info["保护"].append(reject(lambda: hs.revoke(c, obj)))
    obj["裁片配方"] = original
    ob = c.scene.objects["移动球"]
    ob.delta_location.z = 0.001
    info["保护"].append(reject(lambda: hs.replay(c, obj)))
    ob.delta_location.z = 0.0
    check(hs.replay(c, obj) == stats, "复测不一致")
    back = hs.revoke(c, obj)
    check(
        back["批次"] == stats["批次"]
        and inspect(c, kit, obj, plan)[0] == info["原面"]
        and c.scene.frame_current_final == 3.75,
        "单撤不符",
    )
    return dict(
        info, 输入=digest(doc), sha256=sha(model), 适衣=stats, 单撤=True, 缝点一致=True, 试算复位=True
    )


if __name__ == "__main__":
    from scene_study import run_study

    run_study(create, cold)
