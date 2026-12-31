"""Cold-read explicit Blender clips and publish only a re-evaluated LOD plan."""

from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from blend_job import invoke, source
from figure_io import keys, number, output, read, save
from morpheion_agentkit.core import check
from morpheion_agentkit.lod_guard import options
from morpheion_agentkit.patch_lod import Samples, indices, limit, restore_shading
from patch_lod_cli import command, preserve_contacts
from storage import sha


def validate(spec):
    keys(spec, "blend scene object clips protect_groups attributes mm_per_unit limits views")
    for key in ("blend", "scene", "object"):
        check(isinstance(spec.get(key), str) and spec[key].strip(), "取样需要 " + key)
    for key in ("attributes", "protect_groups"):
        items = spec.get(key, [])
        check(
            isinstance(items, list)
            and all(isinstance(i, str) and i for i in items)
            and len(set(items)) == len(items),
            key + " 需要不重复的名称",
        )
    if "mm_per_unit" in spec:
        limit(spec["mm_per_unit"])
    check(isinstance(spec.get("limits"), dict), "需要 limits 限差")
    check(isinstance(spec.get("clips"), list) and spec["clips"], "需要 clips 动作列表")
    for clip in spec["clips"]:
        keys(clip, "frames owner action")
        frames = clip.get("frames")
        check(
            isinstance(frames, list)
            and len(frames) >= 2
            and all(map(number, frames))
            and len(set(frames)) == len(frames),
            "每个动作至少两帧且帧号不重复",
        )
        if "owner" in clip or "action" in clip:
            check(
                all(isinstance(clip.get(k), str) and clip[k] for k in ("owner", "action")),
                "切换动作请同时给出 owner 和 action",
            )
    if "views" in spec:
        views = spec["views"]
        count = sum(len(c["frames"]) for c in spec["clips"])
        check(
            isinstance(views, list)
            and 1 <= len(views) <= 6
            and all(
                isinstance(row, list)
                and len(row) == 3
                and type(row[0]) is int
                and 0 <= row[0] < count
                and all(map(number, row[1:]))
                for row in views
            ),
            "views 需 1 至 6 组 [样本编号, 水平角, 仰角]",
        )


def evaluate(model, spec, work, mode):
    """Separate processes prevent an unkeyed channel leaking into the next action."""
    static = {}
    varying = {}
    meta = None
    for i, clip in enumerate(spec["clips"]):
        with TemporaryDirectory(dir=work) as tmp:
            folder = Path(tmp)
            save(folder / "request.json", dict(spec, clips=[clip]))
            row = invoke(model, "lod_capture.py", folder, mode)
            if meta is None:
                meta = row
            check(row == meta, f"动作 {i} 的源网格、绑定或保护区不同")
            with np.load(folder / "part.npz", allow_pickle=False) as data:
                dynamic = {"positions", "normals", "attributes"} & set(data)
                fixed = set(data) - dynamic
                if i == 0:
                    static = {k: data[k] for k in fixed}
                    varying = {k: [] for k in dynamic}
                check(
                    dynamic == varying.keys()
                    and fixed == static.keys()
                    and all(np.array_equal(static[k], data[k]) for k in fixed),
                    f"动作 {i} 的网格、UV 或材质不一致",
                )
                for key in dynamic:
                    varying[key].append(data[key])
    fields = {k: np.concatenate(rows) for k, rows in varying.items()}
    times = [c["frames"] for c in spec["clips"]]
    return dict(
        static,
        **fields,
        times=np.concatenate(times).astype(float),
        clips=np.repeat(np.arange(len(times)), list(map(len, times))),
    ), meta


def capture(path, dest, contacts, guarded=False, *, optimize=False, strict=False):
    path = Path(path).resolve()
    spec = read(path)
    validate(spec)
    if guarded:
        check(spec["limits"].setdefault("guard", True) is not False, "--guard 与配方 guard=false 冲突")
    policy = options(spec["limits"].get("guard", False))
    if policy:
        spec["limits"]["guard"] = policy
    model, digest = source(path.parent / spec["blend"])
    with output(Path(dest).absolute()) as work:
        data, info = evaluate(model, spec, work, "original")
        params = spec["limits"].copy()
        protected = indices(params.get("protect", []), data["positions"].shape[1], "保护点")
        params["protect"] = sorted(set(protected.tolist()).union(info.pop("保护点")))
        save(work / "limits.json", params)
        np.savez(work / "poses.npz", **data)
        plan = work / "indices.npz"
        trials = 0

        def probe(candidate):
            nonlocal trials
            trials += 1
            with plan.open("xb") as out:
                np.savez(out, **candidate)
            try:
                return evaluate(model, spec, work, "reduced")[0]
            finally:
                plan.unlink()

        proposal = command(
            data,
            params,
            [plan],
            False,
            False,
            optimize=optimize,
            strict=strict,
            observer=probe if optimize else None,
        )
        samples = Samples(data, params)
        with np.load(plan, allow_pickle=False) as src:
            mesh = dict(src)
        if samples.guard is not None:
            samples.guard.save(work / "guard.npz")
        contact_events = proposal.get("接触撤回", [])
        contact_passes = proposal.get("接触比对轮次", [])
        restored = []
        attempt = 0
        while True:
            attempt += 1
            actual, post = evaluate(model, spec, work, "reduced")
            mesh, events = restore_shading(samples, mesh, actual)
            if not events:
                break
            restored.extend(dict(e, 回装轮次=attempt) for e in events)
            if samples.guard is not None:
                mesh, delta = preserve_contacts(samples, mesh, True)
                for e in delta["接触撤回"]:
                    e["轮次"] += len(contact_passes)
                contact_events.extend(delta["接触撤回"])
                contact_passes.extend(delta["接触比对轮次"])
            np.savez(plan, **mesh)
            del actual
        if strict:
            from morpheion_agentkit.lod_envelope import envelope, exceed

            reference = proposal["扩展搜索"].pop("逐姿参考")
            measured = envelope(samples, mesh, actual)
            curves = {}
            for key, values in measured.items():
                cap = np.asarray(reference[key])
                check(not exceed(values, cap).any(), "最终回装与参考逐姿上限不一致 " + key)
                curves["before_" + key] = cap
                curves["after_" + key] = values
            np.savez(work / "envelope.npz", times=data["times"], clips=data["clips"], **curves)
        del samples
        observed = work / "evaluated.npz"
        np.savez(observed, **actual)
        del actual
        report = command(data, params, [plan, observed], True, contacts)
        check(sha(model) == digest, "取样期间源文件改变")
        report.update(
            取样=info,
            回装=post,
            动作=spec["clips"],
            来源SHA256=digest,
            显式和标记保护点数=len(params["protect"]),
            复查退回点数=proposal["复查退回点数"],
            撤回=proposal.get("撤回", []),
            回装次数=attempt,
            回装退回点数=len(restored),
            回装撤回=restored,
        )
        if optimize:
            check(not restored, "同一方案再次回装时结果不一致")
            report.update(
                算法=proposal["算法"],
                扩展搜索=proposal["扩展搜索"],
                搜索回装次数=trials,
                多方向改线数=proposal["多方向改线数"],
            )
        if (work / "guard.npz").is_file():
            report.update(
                接触撤回=contact_events,
                接触退回点数=len(contact_events),
                接触比对轮次=contact_passes,
                接触检查样本数=len(data["positions"]) if contact_passes else 0,
            )
        if "views" in spec:
            with TemporaryDirectory(dir=work) as tmp:
                folder = Path(tmp)
                save(folder / "views.json", spec["views"])
                report.update(invoke(None, "lod_views.py", folder, "views_done"))
        save(work / "request.json", dict(spec, blend=str(model)))
        report["文件SHA256"] = {p.name: sha(p) for p in work.iterdir() if p.is_file()}
        save(work / "report.json", report)
    return dict(report, 输出=str(dest))
