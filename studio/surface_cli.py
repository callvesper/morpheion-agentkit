"""Read-only two-scale measurements of an explicit recipe or an evaluated Blender object."""

import hashlib

import numpy as np

from morpheion_core.atelier import component
from morpheion_core.core import check
from morpheion_core.loft import build
from morpheion_core.inspect_surface import brief, issue, scan, restrictions, condition_key, roi_bounds, LIMIT
from region_cli import independent, evaluate


def _blend(path):
    return path is not None and path.lower().endswith(".blend")


def _measure(path, name, *, live, regions, view, roi, compare=False, quiet=False):
    from station import read_recipe
    condition = condition_key(regions, view)
    extra = {}
    if _blend(path):
        from surface_capture import read
        p, f, source = read(path, name)
        extra.update(范围="Blender 求值面", source_mesh=source)
        # The same geometry in another file/object is a different inspection target.
        condition += repr((source["model_sha256"], name, source["frame"], source["view_layer"]))
        if source["warnings"]:
            extra["提示"] = list(source["warnings"])
    else:
        data = read_recipe(path)
        raw = data if isinstance(data, dict) and "截面" in data else independent(data)
        part = component(raw)
        check(not part["厚度"], "请给未加厚的独立面，厚层可直接检查 .blend --object NAME")
        if live:
            p, f, meta = evaluate(raw, quiet)
            item = next(iter(meta["部件"].values()))
            extra.update(范围="求值", 回读误差mm=item["回装点位最大误差mm"])
            if meta["提示"] or item["自交对"]:
                extra.update(提示=meta["提示"], 自交对=item["自交对"])
        else:
            m = build(part["形体"])[0]
            p, f = m["v"], m["f"]
            extra.update(范围="离线")
    locked, hidden = restrictions(p, f, regions, view)
    r, fields = scan(p, f, protected=locked, occluded=hidden, conditions=condition,
                     fields=True, roi_box=roi)
    if compare:
        from session_client import study
        from storage import digest
        from morpheion_core import jaw_check
        a, info = study(raw, "安装包面检", quiet)
        check(info["进程"] == meta["进程"], "对测切换进程")

        def sha_array(data, t):
            return hashlib.sha256(np.ascontiguousarray(data, dtype=t)).hexdigest()

        check(
            a["点摘要"] == sha_array(p, "<f8") and a["面摘要"] == sha_array(f, "<i4"),
            "两入口点位或三角划分不符",
        )
        check(a["侧颌"] == digest(jaw_check.inspect(p, f)) and a["扫描"] == digest(r), "两入口诊断明细不符")
        extra["对测"] = dict(
            点位与分面一致=True, 侧颌与全表逐项一致=True, 选择不变=a["原件与选择不变"], 进程=info["进程"]
        )
    if roi is not None:
        extra["roi_scope"] = "仅统计框内顶点。拓扑、遮挡和拟合邻域保留整件。"
    if not fields["valid"].any():
        extra.setdefault("提示", []).append("选区无有效测点，请检查遮挡、保护和邻域支持")
    blocked = bool(r["候选"] or r["覆盖"]["采样不足"] or any(r["拓扑"].values())
                   or extra.get("提示") or extra.get("自交对"))
    return dict(p=p, f=f, fields=fields, report=r, version=r["版本"], extra=extra, blocked=blocked)


def metrics(measurement):
    fields = measurement["fields"]
    valid = fields["valid"]
    data = dict(valid_vertices=int(valid.sum()), corroborated=int(fields["stable"].sum()))
    if valid.any():
        angles = abs(fields["angles"][valid]).max(axis=1)
        curvature = fields["curvature"][valid]
        data.update(peak_deg=round(float(angles.max()), 6), p95_deg=round(float(np.percentile(angles, 95)), 6),
                    above_limit=int((angles > LIMIT).sum()),
                    curvature_rms_per_mm=round(float(np.sqrt(np.mean(curvature**2))), 8))
    return data


def comparison(before, after):
    """No point matching by proximity. The same world box and view apply to both samples."""
    old, new = metrics(before), metrics(after)
    same = len(before["p"]) == len(after["p"]) and np.array_equal(before["f"], after["f"])
    changes = {k: round(new[k] - v, 8) for k, v in old.items() if k in new}
    out = dict(reference_version=before["version"], reference_coverage=before["report"]["覆盖"],
               reference_blocked=before["blocked"], before=old, after=new, after_minus_before=changes,
               identical_triangle_indices=same, basis="world_mm", **before["extra"])
    if not same:
        out["note"] = "点数或三角连接不同。仅比较同一区域的统计与同机位图，采样密度可能不同。"
        return out
    a, b = before["fields"], after["fields"]
    ok = a["valid"] & b["valid"]
    out.update(shared_valid=int(ok.sum()), lost_samples=int((a["valid"] & ~b["valid"]).sum()),
               gained_samples=int((b["valid"] & ~a["valid"]).sum()))
    if ok.any():
        indices = np.flatnonzero(ok)
        u, v = (abs(data["angles"][ok]).max(1) for data in (a, b))
        delta = v - u
        k = int(delta.argmax())
        out["by_index"] = dict(new_exceedances=int(((u <= LIMIT) & (v > LIMIT)).sum()),
                               resolved_exceedances=int(((u > LIMIT) & (v <= LIMIT)).sum()),
                               max_delta_deg=round(float(delta[k]), 6), vertex_index=int(indices[k]),
                               peak_xyz_mm=after["p"][indices[k]].round(6).tolist(),
                               max_shared_displacement_mm=round(float(np.linalg.norm(
                                   after["p"][ok] - before["p"][ok], axis=1).max()), 7))
        out["note"] = "逐点数值仅在两稿保留同一材料点序时有意义。未自动配准。"
    else:
        out["note"] = "两次测量没有共同有效点，不能逐点比较。"
    return out


def _options(flags):
    arity = {"--视向": 1, "--对象": 1, "--对照对象": 1, "--对照": 1, "--查": 1, "--诊断图": 1,
             "--范围框": 6, "--保护球": 4, "--回装": 0, "--对测插件": 0, "--跳变": 0}
    options = {}
    regions = []
    while flags:
        key = flags.pop(0)
        check(key in arity and key not in options, "曲面扫描选项重复或未知 " + key)
        n = arity[key]
        values, flags = flags[:n], flags[n:]
        check(len(values) == n and all(v.strip() and not v.startswith("--") for v in values),
              "曲面扫描缺少参数 " + key)
        if key == "--保护球":
            regions.append(list(map(float, values)))
        elif key == "--范围框":
            options[key] = roi_bounds(list(map(float, values))).tolist()
        else:
            options[key] = values[0] if n else True
    return options, regions


def command(args, verbose, quiet):
    check(args, "surface-scan INPUT [--object NAME] [--view -Y] [--roi-box X0 Y0 Z0 X1 Y1 Z1] [--maps DIR]")
    path, *flags = args
    check(path != "--report", "测量报告用 report-diagnose --report FILE")
    opts, regions = _options(flags)
    view, roi, token = (opts.get(k) for k in ("--视向", "--范围框", "--查"))
    name, other, ref_name = (opts.get(k) for k in ("--对象", "--对照", "--对照对象"))
    live, compare = "--回装" in opts, "--对测插件" in opts
    check(view in (None, "X", "-X", "Y", "-Y", "Z", "-Z"), "--view 需给 X、-X、Y、-Y、Z 或 -Z")
    check([path, other].count("-") <= 1, "管道只能读取一次")
    check(not name or _blend(path), "--object 仅对 .blend 使用，配方需为独立单件")
    check(not ref_name or _blend(other), "--reference-object 只用于 .blend 对照稿")
    check(not compare or (not _blend(path) and other is None and not regions and view is None and roi is None),
          "--cross-check 仅限独立配方全表面，不接受 .blend、对照、选区或遮挡")
    if _blend(other):
        ref_name = ref_name or name
        check(ref_name, "请用 --reference-object 指定对照稿网格")
    options = dict(live=live or compare, regions=regions, view=view, roi=roi, quiet=quiet)
    measured = _measure(path, name, compare=compare, **options)
    r = measured["report"]
    out = dict(r if verbose else brief(r))
    if token:
        out = dict(brief(r), 定位=issue(r, token))
    out.update(measured["extra"])
    out["surface_metrics"] = metrics(measured)
    if view:
        out["view_axis"] = view
    reference = None
    if other:
        reference = _measure(other, ref_name, **options)
        out["surface_comparison"] = comparison(reference, measured)
        if reference["extra"].get("提示"):
            out.setdefault("提示", []).extend("对照稿 " + item for item in reference["extra"]["提示"])
    if "--诊断图" in opts:
        from surface_maps import publish
        # The sidecar remains a complete measurement even if the terminal response is abbreviated.
        maps = publish(opts["--诊断图"], measured, reference, view=view, roi=roi, report={**out, **r})
        out.update(surface_maps=maps, preview_sheet=maps["overview"],
                   sheet_columns=1 if reference else 3,
                   sheet_usage="依次为曲率、折角和反射斑马纹。对照时左为参照，右为当前。")
    return out, 2 if measured["blocked"] or out.get("提示") else 0
