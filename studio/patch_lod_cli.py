"""Command layer for shared, multi-pose triangle LOD."""

from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from morpheion_agentkit.core import check
from morpheion_agentkit.lod_guard import policy_for_plan
from morpheion_agentkit.lod_patterns import decode
from morpheion_agentkit.patch_lod import Samples, audit, rebuild, repair, simplify


def example():
    i, j = np.indices((19, 13))
    t = (i - 9) * 0.33
    v = np.stack((i, j, np.zeros_like(t)), -1).reshape(-1, 3)
    bent = np.stack(
        (np.minimum(i, 9) + np.sin(np.maximum(t, 0)) / 0.33, j, (1 - np.cos(np.maximum(t, 0))) / 0.33), -1
    )
    k = (i * 13 + j)[:-1, :-1].ravel()
    f = (k[:, None] + [0, 13, 14, 1])[:, [[0, 1, 2], [0, 2, 3]]].reshape(-1, 3)
    # Only fit on the flat sample, then automatically restore the folding region.
    poses = np.array([v, bent.reshape(-1, 3)])
    return dict(positions=poses, triangles=f, times=np.arange(2)), dict(
        fit=[0], positions=0.04, motion=0.05, strain=0.025, face_angle=6.0, velocity=0.05
    )


def verify_self(data, mesh):
    from blend_job import invoke
    from morpheion_agentkit.lod_contact import verify_fans

    with TemporaryDirectory() as tmp:
        ids = mesh["ids"]
        np.savez(
            Path(tmp) / "triangles.npz",
            positions=data.fields["positions"][:, ids],
            triangles=np.searchsorted(ids, mesh["triangles"]),
        )
        record = invoke(None, "lod_overlap.py", Path(tmp), "lod")
        check("异常" not in record, record.get("异常"))
        positions = data.fields["positions"]
        triangles = mesh["triangles"]
        record["仅共点抽检对数"], _ = verify_fans(
            positions, triangles, np.arange(len(triangles)),
            [(i, i) for i in range(len(positions))], static=True,
        )
        return record


def preserve_contacts(samples, mesh, allow_rollback):
    """A removal can split a contact zone. Repeat until the final partition is stable."""
    from blend_job import invoke

    events = []
    passes = []
    while len(mesh["removals"]):
        labels = np.arange(len(samples.f), dtype=np.int64)
        changes = decode(mesh)
        for v, _ in changes:
            labels[samples.stars[v][1]] = -1 - v
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            np.savez(
                folder / "triangles.npz",
                positions=samples.fields["positions"],
                triangles=samples.f,
                zones=labels,
                reduced=mesh["triangles"],
                parents=mesh["source_faces"],
            )
            record = invoke(None, "lod_overlap.py", folder, "delta")
        dropped = record["撤回"]
        passes.append(dict(改线数=len(changes), 新增接触对次=record["增加"], 消失接触对次=record["失去"]))
        if not dropped:
            break
        for item in dropped:
            i = item["样本"]
            if samples.times is not None:
                item["时间"] = float(samples.times[i])
            if samples.clips is not None:
                item["动作"] = int(samples.clips[i])
            item["轮次"] = len(passes)
        check(allow_rollback, f"原接触关系改变 {dropped[0]}")
        rejected = {item["原点"] for item in dropped}
        keep = [(v, a) for v, a in changes if v not in rejected]
        check(len(keep) + len(dropped) == len(changes), "接触撤回与改线不一致")
        events.extend(dropped)
        mesh = rebuild(samples, keep)
    return mesh, dict(
        接触撤回=events,
        接触退回点数=len(events),
        接触比对轮次=passes,
        接触检查样本数=samples.count if passes else 0,
    )


def command(data, params, files, verify, contacts, dest=None, *, optimize=False, strict=False, observer=None):
    details = {}
    restored = None
    got = None
    check(not (verify and optimize), "复验不重新选点")
    if verify:
        check(len(files) in (1, 2), "mesh --lod --check poses.npz limits.json out.npz [evaluated.npz]")
        with np.load(files[0], allow_pickle=False) as obj:
            mesh = dict(obj)
        policy = policy_for_plan(params.get("guard", False), mesh)
        if policy:
            params = dict(params, guard=policy)
    samples = Samples(data, params)
    if verify:
        if dest is not None:
            check(len(files) == 1, "撤回将改变点序，请用新方案重新回装，不能复用旧回装数据")
            mesh, restored = repair(samples, mesh, details)
        if len(files) == 2:
            with np.load(files[1], allow_pickle=False) as obj:
                got = dict(obj)
    else:
        check(len(files) <= 1, "mesh --lod poses.npz limits.json [out.npz]")
        if optimize:
            from lod_optimize import solve

            mesh, restored, details = solve(samples, observer, strict=strict)
        else:
            mesh, restored = simplify(
                samples, details if samples.times is not None or samples.guard is not None else None
            )
    if samples.guard is not None and not optimize:
        if verify and dest is None:
            # An untrusted disk map must pass replay before the BVH uses it.
            from morpheion_agentkit.patch_lod import replay

            replay(samples, mesh)
            samples.guard.verify(samples.f, mesh)
        mesh, delta = preserve_contacts(samples, mesh, not verify or dest is not None)
        details.update(delta)
    errors = audit(samples, mesh, got, details)
    report = dict(
        算法="triangle-1",
        姿势=samples.count,
        拟合数=len(samples.fit),
        复查退回点数=restored,
        原三角面=len(samples.f),
        现三角面=len(mesh["triangles"]),
        删点数=len(mesh["removals"]),
        最大值=errors,
        回装复测=got is not None,
        自交抽检姿势=0,
        范围="单轮共用点号，按所有输入姿势逐项取峰值。attributes 按各通道限差的倍数计。连续运动、邻件和未输入的属性需另验。",
    )
    if samples.times is not None:
        report["算法"] = "triangle-2"
        report["范围"] = (
            "逐姿最大值与给定时刻间的线性位置插值检查。非线性驱动、插值后的实际着色和连续碰撞需另测。"
        )
    report.update(details)
    if samples.guard is not None:
        report["算法"] = "triangle-guard-1"
        report["范围"] += " 动态保护逐样本比对非邻接改线区的接触增减。灰模原有接触可以保留。"

    if optimize or "patch_codes" in mesh:
        report["算法"] = "triangle-search-1"
        report["多方向改线数"] = int(np.count_nonzero(mesh.get("patch_codes", [])))
    if contacts:
        report.update(verify_self(samples, mesh))
        if samples.times is not None:
            from morpheion_agentkit.lod_contact import changed_faces, sweep_contacts

            active = changed_faces(samples.f, mesh)
            checks = []
            for label, axis in samples.tracks:
                try:
                    row = sweep_contacts(samples.fields["positions"], mesh["triangles"], active, axis)
                except ValueError as exc:
                    if label is None:
                        raise
                    raise ValueError(f"动作 {label}，{exc}") from exc
                checks.append(row if label is None else dict(row, 动作=label))
            report["改线区分离"] = (
                checks[0]
                if samples.clips is None
                else dict(分动作=checks, 改线三角面数=len(active), 时段数=sum(r["时段数"] for r in checks))
            )
    if dest is not None or (files and not verify):
        path = Path(dest if dest is not None else files[0])
        check(path.suffix == ".npz", "输出须为新的 npz 文件")
        with path.open("xb") as out:
            np.savez(out, **mesh)
        report["索引"] = str(path)
    return report
