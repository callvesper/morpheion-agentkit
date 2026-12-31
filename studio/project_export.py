"""Export a normal editable Blender project from one verified passive action recipe.

A disposable factory process keeps window settings out of the live worker.
The user supplies an ID. The exporter never opens a user-specified file.
"""

import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from morpheion_core import json_io as json
from morpheion_core.core import check
from morpheion_core.routes import vec
from storage import CACHE, sha, atomic, digest

USAGE = "工程 样件编号 [--特写 X Y Z 高度mm] [--明细]"


def receipt(key):
    check(type(key) is str and re.fullmatch(r"[0-9a-f]{14}", key), "请给 motion --sample 返回的14位样件编号。放样配方或已有工程请用 export")
    folder = CACHE / "loft" / key
    status = folder / "sample.json"
    check(
        all(not p.is_symlink() for p in (CACHE, folder.parent, folder, status)) and status.is_file(),
        "本安装中没有该样件记录",
    )
    record = json.loads(status.read_text())
    check(
        record["编号"][:14] == key
        and set(record["配方"]) == {"基准", "控制"}
        and type(record["回读"]) is list
        and 2 <= len(record["回读"]) <= 49
        and all(not p["自交"] and not p["交叉"] for p in record["回读"]),
        "只导出已核对且无穿插的动作样件。放样配方或已有工程请用 export",
    )
    return record


def command(args, verbose=False):
    from session_client import locked, worker_key

    check(len(args) == 1 or (len(args) == 6 and args[1] == "--特写"), USAGE)
    key = args[0]
    focus = vec(list(map(float, args[2:])), 4, 1.0e5, "特写") if len(args) > 1 else None
    if focus:
        check(1 <= focus[-1] <= 1.0e4, "特写高度应在1至10000毫米")
    with locked():
        info = receipt(key)
        token = digest([info, focus, worker_key()])
        folder = CACHE / "projects"
        folder.mkdir(exist_ok=True)
        check(not folder.is_symlink(), "工程目录不能是链接")
        dst = folder / token[:16]
        check(not dst.is_symlink(), "工程目录不能是链接")
        reused = dst.exists()

        def valid(base):
            model = base / "editable.blend"
            status = model.with_suffix(".json")
            check(
                all(f.is_file() and not f.is_symlink() for f in (model, status)),
                "工程或记录缺失，保留原目录",
            )
            record = json.loads(status.read_text())
            check(
                record["工程编号"] == token
                and record["sha256"] == sha(model)
                and record["回读"] == info["回读"]
                and record["配方"] == info["配方"]
                and record["工程复验"]["回读档数"] == len(info["回读"]),
                "工程或记录已变，保留手动修改",
            )
            return record

        if not reused:
            with tempfile.TemporaryDirectory(dir=folder) as d:
                stage = Path(d) / "output"
                stage.mkdir()
                args = [
                    os.environ["BLENDER"],
                    "--factory-startup",
                    "-b",
                    "-Y",
                    "-t",
                    "8",
                    "--python-exit-code",
                    "1",
                    "-P",
                    str(Path(__file__).resolve()),
                    "--",
                    key,
                    token,
                    str(stage),
                    json.dumps(focus),
                ]
                result = subprocess.run(
                    args,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    cwd=ROOT,
                    timeout=900,
                )
                if result.returncode:
                    raise ValueError("工程输出失败 " + result.stdout[-700:])
                valid(stage)
                stage.rename(dst)
        record = valid(dst)
    out = dict(
        工程=str(dst / "editable.blend"),
        记录=str(dst / "editable.json"),
        sha256=record["sha256"],
        复用=reused,
        **record["工程复验"],
    )
    if verbose:
        out.update(来源样件=key, 配方摘要=digest(record["配方"]), 机位=record["视图"])
    return out, 0


def layout(scene, lo, hi, focus):
    import bpy
    import numpy as np
    from math import pi
    from mathutils import Quaternion

    span = hi - lo
    center = (lo + hi) / 2
    full = max(span[2], span[0] * 0.73, span[1] * 0.73, 0.001)
    roi = center if not focus else np.asarray(focus[:3]) / 1000.0
    height = full if not focus else focus[3] / 1000.0
    check(np.all(roi >= lo - height / 2) and np.all(roi <= hi + height / 2), "特写窗口在样件以外")
    front = Quaternion((1, 0, 0), pi / 2)
    side = Quaternion((0, 0, 1), pi / 2) @ front
    result = {}
    for name, label, target, rot, size in (
        ("Layout", "01 · 正面", center, front, full),
        (
            "Modeling",
            "02 · 正面特写" if focus else "02 · 斜面",
            roi,
            front if focus else Quaternion((0, 0, 1), pi / 5) @ front,
            height,
        ),
        ("Sculpting", "03 · 侧面特写" if focus else "03 · 侧面", roi, side, height),
    ):
        ws = bpy.data.workspaces[name]
        ws.object_mode = "OBJECT"
        ws.name = label
        views = 0
        for screen in ws.screens:
            for area in screen.areas:
                space = area.spaces.active
                if area.type == "PROPERTIES":
                    space.context = "OBJECT"
                if area.type != "VIEW_3D":
                    continue
                views += 1
                space.lens = 50
                space.clip_start = 0.0001
                space.clip_end = max(100.0, size * 20)
                space.overlay.show_overlays = False
                space.shading.type = "SOLID"
                space.shading.light = "STUDIO"
                space.shading.studio_light = "paint.sl"
                space.shading.show_specular_highlight = False
                space.shading.show_object_outline = False
                space.shading.color_type = "MATERIAL"
                space.shading.background_type = "VIEWPORT"
                space.shading.background_color = (0.068, 0.065, 0.089)
                space.shading.show_cavity = False
                space.show_region_ui = False
                rv = space.region_3d
                rv.view_perspective = "ORTHO"
                rv.view_location = tuple(target)
                rv.view_rotation = rot
                rv.view_distance = float(1.39 * size)
                result[label] = dict(
                    中心mm=(target * 1000.0).tolist(), 四元数=list(rot), 距离米=rv.view_distance
                )
        check(views, "工作区没有三维窗口")
    return result


def inspect(expected, program, views):
    import bpy
    import hashlib
    import numpy as np
    from morpheion_core.live import Frame
    from morpheion_core.pose import plan
    from morpheion_core.actuator import apply, reset
    from loft_payload import restore

    c = bpy.context
    parts = {o["部件"]: o for o in c.scene.objects if o.get("部件")}
    master = program["主件"]
    check(
        len(bpy.data.scenes) == 1
        and c.view_layer.objects.active == parts[master]
        and parts[master].select_get()
        and not bpy.data.libraries
        and not bpy.data.texts
        and c.workspace.name == "01 · 正面"
        and c.scene.camera,
        "工程启动场景、选择或外部引用异常",
    )
    check(sorted(o.name for o in c.scene.objects) == expected["对象"], "工程内对象变化")
    check(
        all(
            driver.driver.type == "AVERAGE"
            for k in bpy.data.shape_keys
            if k.animation_data
            for driver in k.animation_data.drivers
        ),
        "驱动类型变化",
    )
    for k, entry in views.items():
        ws = bpy.data.workspaces[k]
        sp = next(area.spaces.active for a in ws.screens for area in a.areas if area.type == "VIEW_3D")
        rv = sp.region_3d
        check(
            ws.object_mode == "OBJECT"
            and rv.view_perspective == "ORTHO"
            and np.allclose(rv.view_location, np.array(entry["中心mm"]) / 1000)
            and np.allclose(rv.view_rotation, entry["四元数"], atol=1.0e-6)
            and abs(rv.view_distance - entry["距离米"]) < 1e-6
            and sp.shading.color_type == "MATERIAL",
            "工程视图或模式变化 " + k,
        )
    centers, edits, cases = plan(restore(expected["配方"]["基准"]), program)
    check(
        len(cases) == len(expected["回读"]) and all(parts[master]["控制_" + k] == 0 for k in edits),
        "复验档位或初始滑杆异常",
    )
    try:
        for (title, weights, rotation), ref in zip(cases, expected["回读"]):
            check(title == ref["名称"] and set(parts) == set(ref["求值摘要"]), "动作清单变化")
            apply(c, parts, master, edits, centers, weights, rotation)
            frame = Frame(c)
            for name, obj in parts.items():
                m = frame.surface(obj.name)
                sig = hashlib.sha256(np.ascontiguousarray(m["v"]))
                sig.update(np.ascontiguousarray(m["f"]))
                check(sig.hexdigest() == ref["求值摘要"][name], title + " " + name + " 求值点位或分面变化")
    finally:
        reset(c, parts, master, edits, centers)
    return dict(
        回读档数=len(cases),
        求值逐档一致=True,
        初始选中=parts[master].name,
        工作区=list(views),
        部件数=len(parts),
        控制数=len(edits),
        外部链接=0,
    )


def export(key, token, directory, focus):
    import bpy
    import numpy as np
    from loft_payload import restore
    from loft_studio import Assembly, bounds, camera_light
    from morpheion_core.pose import plan
    from morpheion_core.actuator import install
    from session_client import worker_key

    check(bpy.app.background and not bpy.data.filepath, "仅从出厂空后台导出")
    record = receipt(key)
    check(
        digest([record, focus, worker_key()]) == token and record["Blender"] == bpy.app.version_string,
        "版本变化，请用当前安装重新核验样件",
    )
    raw = restore(record["配方"]["基准"])
    program = restore(record["配方"]["控制"])
    centers, edits, _ = plan(raw, program)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    c = bpy.context
    scene = c.scene
    scene.name = "造型台 · 可调工程"
    scene.unit_settings.system = "METRIC"
    group = Assembly(scene, render=True)
    group.populate(raw)
    install(group, program, centers, edits)
    c.view_layer.update()
    pts = bounds(group)
    lo, hi = pts.min(0), pts.max(0)
    span = float(np.max(hi - lo)) * 1.3
    camera_light(scene, (lo + hi) / 2, span, 1, False, fill=record["补光"])
    scene.render.resolution_x = 1200
    scene.render.resolution_y = 1800
    scene.view_settings.exposure = -0.5
    active = group.parts[program["主件"]]
    c.view_layer.objects.active = active
    active.select_set(True)
    for ob in scene.objects:
        if not ob.get("部件"):
            ob.hide_set(True)
    c.view_layer.update()
    views = layout(scene, lo, hi, focus)
    path = directory / "editable.blend"
    check(
        bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True, check_existing=False)
        == {"FINISHED"},
        "保存工程失败",
    )
    check(
        bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=True, use_scripts=False) == {"FINISHED"},
        "标准工程回读失败",
    )
    result = inspect(record, program, views)
    status = dict(
        record, 工程编号=token, 样件sha256=record["sha256"], sha256=sha(path), 视图=views, 工程复验=result
    )
    atomic(path.with_suffix(".json"), status)


if __name__ == "__main__":
    key, token, folder, focus = sys.argv[sys.argv.index("--") + 1 :]
    export(key, token, Path(folder), json.loads(focus))
