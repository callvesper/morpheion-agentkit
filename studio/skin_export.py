"""Build and cold-test a self-contained rigged trial, never opening a supplied file."""

import os, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
from morpheion_core import json_io as json
from morpheion_core.core import check
from storage import CACHE, atomic, digest, sha
from loft_payload import publish, read
from session_client import worker_key


def project(d, raw, report, follow, focus):
    return export(
        d.after, d.control, raw, report["新"]["分档"], focus, d.transfer.to_data() if follow else None
    )


def export(doc, control, raw, rows, focus=None, transfer=None, timeline=None, rulers=None, audit=None):
    from session_client import locked
    from addon_reference import verified

    verified()
    data = dict(
        配方=publish(doc).stem,
        控制=publish(control).stem,
        绑定=publish(raw).stem,
        随面映射=publish(transfer).stem if transfer else None,
        档位=[dict(名称=r["名称"], 求值摘要=r["求值摘要"]) for r in rows],
        机位=focus,
        工具=worker_key(),
    )
    if timeline is not None:
        check(transfer is None, "时间轴用于直接绑定")
        data["时间轴"] = timeline
        if rulers is not None:
            data["动画标尺"] = publish(rulers).stem
    if audit is not None:
        check(timeline is not None, "强度复查需要时间轴")
        data["强度复查"] = audit
    key = digest(data)
    folder = CACHE / "rig"
    folder.mkdir(exist_ok=True)
    dest = folder / key[:16]
    check(not CACHE.is_symlink() and not folder.is_symlink() and not dest.is_symlink(), "工程路径异常")

    def validate(base):
        file = base / "rig.blend"
        record = file.with_suffix(".json")
        check(all(x.is_file() and not x.is_symlink() for x in (file, record)), "骨架工程或记录缺失")
        doc = json.loads(record.read_bytes())
        check(
            doc["输入"] == data
            and doc["sha256"] == sha(file)
            and doc["工程编号"] == key
            and doc["复开"]["求值档数"] == len(data["档位"])
            and doc["复开"]["复位一致"]
            and doc["复开"]["插件重放"],
            "工程记录不同，保留既有文件",
        )
        if timeline is not None:
            clock = doc["动画"]
            cold = doc["复开"]["时间轴"]
            check(
                clock["帧距"] == timeline
                and not clock["未过"]
                and clock["帧数"] == len(rows) * timeline + 1 == cold["回读帧数"]
                and clock["逐帧摘要"] == cold["逐帧摘要"]
                and clock["峰差mm"] < 0.001,
                "动画复测记录不同",
            )
        if audit is not None:
            trace = doc["复开"]["强度复查"]
            check(
                trace["样本数"] == len(trace["逐帧"]) == 2 * (clock["帧数"] - 1) + 1
                and trace["复原峰差mm"] <= 0.0005,
                "强度复查记录不完整",
            )
        return doc

    with locked():
        reuse = dest.exists()
        if not reuse:
            with tempfile.TemporaryDirectory(dir=folder) as stage:
                home = Path(stage)
                src = home / "input.json"
                atomic(src, data)
                out = home / "output"
                out.mkdir()
                for step in ("构建", "复开"):
                    args = [
                        os.environ["BLENDER"],
                        "--factory-startup",
                        "-b",
                        "-Y",
                        "-t",
                        "8",
                        "--python-exit-code",
                        "1",
                    ]
                    if step == "复开":
                        candidate = out / "rig.blend"
                        check(
                            candidate.is_file()
                            and not candidate.is_symlink()
                            and sha(candidate) == json.loads((out / "rig.json").read_text())["sha256"],
                            "临时骨架工程改变",
                        )
                        args.append(str(candidate))
                    result = subprocess.run(
                        [*args, "-P", str(Path(__file__).resolve()), "--", str(home), step, key],
                        cwd=ROOT,
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        timeout=max(1000, 120 + 10 * len(data["档位"]) * data.get("时间轴", 1)),
                        text=True,
                    )
                    check(result.returncode == 0, step + "失败 " + result.stdout[-1250:])
                    if step == "构建" and (out / "failed.json").is_file():
                        issues = json.loads((out / "failed.json").read_text())
                        check(issues["未过"] and not (out / "rig.blend").exists(), "未过姿势意外导出")
                        return dict(动画未过=issues["未过"], 帧数=issues["帧数"])
                validate(out)
                out.rename(dest)
        doc = validate(dest)
    return dict(
        工程=str(dest / "rig.blend"),
        工程记录=str(dest / "rig.json"),
        工程sha256=doc["sha256"],
        工程复用=reuse,
        冷开=doc["复开"],
    )


def build(data, model, code):
    import bpy, numpy as np
    from morpheion_core.pose import plan
    from morpheion_core.skinfield import Binding
    from morpheion_core.stencil import Transfer
    from morpheion_core import actuator, armature, follow_mesh, rig_presets
    from morpheion_core.recall_pose import signatures
    from loft_studio import Assembly, bounds, camera_light
    from project_export import layout

    check(bpy.app.background and not bpy.data.filepath, "只接收空白场景")
    doc, ctrl, raw = [read(data[k]) for k in ("配方", "控制", "绑定")]
    binding = Binding(doc, ctrl, raw)
    profile = plan(doc, ctrl)
    path = Transfer.from_data(read(data["随面映射"])) if data["随面映射"] else None
    bpy.ops.wm.read_factory_settings(use_empty=True)
    c = bpy.context
    scene = c.scene
    scene.name = "造型台 · 骨架复验"
    scene.unit_settings.system = "METRIC"
    assembly = Assembly(scene, render=True)
    assembly.populate(doc)
    actuator.install(assembly, ctrl, *profile[:2])
    c.view_layer.update()
    main = assembly.parts[ctrl["主件"]]
    target = assembly.parts[binding.name]
    pts = bounds(assembly)
    lo, hi = pts.min(0), pts.max(0)
    camera_light(scene, (lo + hi) / 2, float(np.max(hi - lo)) * 1.3, 1, False, fill=0.0)
    scene.render.resolution_x = 1200
    scene.render.resolution_y = 1800
    scene.view_settings.exposure = -0.5
    for ob in scene.objects:
        if not ob.get("部件"):
            ob.hide_set(True)
    views = layout(scene, lo, hi, data["机位"])
    extra = {}
    with armature.mount(c, assembly, binding) as rig:
        with follow_mesh.attach(c, target, path):
            rig_presets.record(assembly, rig, binding, ctrl, profile, data["档位"])
            for obj in list(c.selected_objects):
                obj.select_set(False)
            c.view_layer.objects.active = main
            main.select_set(True)
            c.view_layer.update()
            if "时间轴" in data:
                from rig_playback import bake

                gauges = read(data["动画标尺"]) if "动画标尺" in data else None
                result = bake(c, assembly, binding, profile, doc, data["时间轴"], gauges)
                if result["未过"]:
                    atomic(model.parent / "failed.json", result)
                    return
                extra["动画"] = result
            check(signatures(c, assembly.parts) == data["档位"][0]["求值摘要"], "导出前与实测原位不符")
            check(
                bpy.ops.wm.save_as_mainfile(filepath=str(model), compress=True, check_existing=False)
                == {"FINISHED"},
                "保存骨架试样失败",
            )
    atomic(
        model.with_suffix(".json"),
        dict(输入=data, 工程编号=code, sha256=sha(model), 视图=views, 版本=bpy.app.version_string, **extra),
    )


def reopen(data, model, code):
    import bpy
    from morpheion_core.skinfield import Binding
    from morpheion_core import armature, rig_presets
    from morpheion_core.recall_pose import signatures
    from plugin_test import installed

    c = bpy.context
    check(
        bpy.app.background
        and Path(bpy.data.filepath).resolve() == model.resolve()
        and not bpy.data.libraries
        and not bpy.data.texts
        and len(bpy.data.scenes) == 1
        and c.workspace.name == "01 · 正面"
        and c.scene.camera
        and c.active_object
        and c.active_object.select_get(),
        "骨架工程启动状态异常",
    )
    bind = Binding(*[read(data[k]) for k in ("配方", "控制", "绑定")])
    frames, master, rig, parts = rig_presets.context(c)
    target = parts[bind.name]
    check(
        [m.type for m in target.modifiers] == (["ARMATURE", "NODES"] if data["随面映射"] else ["ARMATURE"]),
        "复开后修改器顺序变化",
    )
    weight = armature.read(target, bind)
    if bind.joined:
        weight["随骨"] = armature.read_joined(parts, rig, bind)
    weight.update(armature.rest_check(rig, bind, 1000 * c.scene.unit_settings.scale_length))
    original = signatures(c, parts)
    check(original == data["档位"][0]["求值摘要"] and len(frames) == len(data["档位"]), "冷开原位不同")
    status = json.loads(model.with_suffix(".json").read_text())
    check(
        status["工程编号"] == code
        and status["输入"] == data
        and status["sha256"] == sha(model)
        and all(name in bpy.data.workspaces for name in status["视图"]),
        "冷开输入变化",
    )
    verified = {}
    if "时间轴" in data:
        from rig_playback import confirm

        verified["时间轴"] = confirm(c, status["动画"])
        if "强度复查" in data:
            from rig_playback import audit_gain

            verified["强度复查"] = audit_gain(c, target, rig, frames, data["时间轴"], data["强度复查"])
            check(signatures(c, parts) == original, "强度复查后原位不同")
    with installed():
        for i, ref in enumerate(data["档位"]):
            check(
                frames[i]["名称"] == ref["名称"]
                and "FINISHED" in bpy.ops.view3d.morpheion_agentkit_rig_pose(index=i)
                and signatures(c, parts) == ref["求值摘要"],
                "冷开档位不符 " + ref["名称"],
            )
        check(
            "FINISHED" in bpy.ops.view3d.morpheion_agentkit_rig_pose(index=0) and signatures(c, parts) == original,
            "姿势复位不符",
        )
    joint = rig.pose.bones[bind.keys[0]]
    initial = list(joint.rotation_quaternion)
    joint.rotation_quaternion = [-x for x in initial]
    c.view_layer.update()
    check(signatures(c, parts) == original, "等价四元数改变了表面")
    try:
        rig_presets.switch(c, 1)
    except ValueError as exc:
        check(
            "保留手动修改" in str(exc) and list(joint.rotation_quaternion) == [-x for x in initial],
            "未保留未登记的旋转通道",
        )
    else:
        raise ValueError("切档误覆盖等价的手调骨旋转")
    finally:
        joint.rotation_quaternion = initial
        c.view_layer.update()
    check(signatures(c, parts) == original, "手改试验复位不同")
    status["复开"] = dict(
        求值档数=len(frames),
        复位一致=True,
        插件重放=True,
        保留手改=True,
        外部链接=0,
        权重=weight,
        工作区=list(status["视图"]),
        **verified,
    )
    atomic(model.with_suffix(".json"), status)


if __name__ == "__main__":
    home, step, code = sys.argv[sys.argv.index("--") + 1 :]
    home = Path(home).resolve()
    check(
        home.parent == (CACHE / "rig").resolve() and step in ("构建", "复开"), "仅限本安装的临时输出"
    )
    data = json.loads((home / "input.json").read_text())
    check(digest(data) == code and data["工具"] == worker_key(), "试件输入或工具变化")
    (build if step == "构建" else reopen)(data, home / "output/rig.blend", code)
