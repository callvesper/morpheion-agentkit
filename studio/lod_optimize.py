"""Search disjoint replacement disks. Every attempt starts from the original mesh."""

from morpheion_agentkit.core import check
from morpheion_agentkit.lod_envelope import envelope, exceed, violations
from morpheion_agentkit.lod_packing import candidate_map, pack
from morpheion_agentkit.lod_patterns import decode
from morpheion_agentkit.patch_lod import (
    audit,
    filter_changes,
    proposals,
    rebuild,
    restore_shading,
    select,
)


def solve(samples, observer=None, rounds=8, strict=False):
    from patch_lod_cli import preserve_contacts

    check(samples.guard is not None, "扩展搜索要求保留动态保护")
    options = proposals(samples, samples.fit, expand=True)
    legacy = select(samples, [r for r in options if r[2] >= 0])
    choices = candidate_map(samples, options)
    memo = dict(方向候选=len(choices), 可试点=len({v for v, _ in choices}), 轮次=[])
    best = None
    tried = set()
    cap = None
    memo["逐样本保峰"] = strict
    for attempt in range(rounds + 1):
        edits = legacy if attempt == 0 else pack(samples, choices)
        if tuple(edits) in tried:
            break
        tried.add(tuple(edits))
        details = {}
        candidate, lost = filter_changes(samples, edits, details)
        log = dict(序号=attempt, 试删=len(edits), 形变撤回=lost)
        candidate, contact = preserve_contacts(samples, candidate, True)
        events = contact["接触撤回"]
        passes = contact["接触比对轮次"]
        current = None
        normal = []
        stricter = []
        # Only incur the cost of loading a new Blender rig if this trial
        # could beat the installed incumbent. Re-evaluate after each rollback.
        if observer is not None and (best is None or len(candidate["removals"]) > best[0]):
            while True:
                current = observer(candidate)
                candidate, bad = restore_shading(samples, candidate, current)
                if not bad and cap is not None:
                    edits_now = decode(candidate)
                    excess = violations(samples, cap, edits_now, candidate, current)
                    if excess:
                        stricter.extend(sorted(v for v, _ in excess))
                        candidate = rebuild(samples, [(v, a) for v, a in edits_now if (v, a) not in excess])
                    else:
                        break
                elif not bad:
                    break
                normal.extend(bad)
                candidate, extra = preserve_contacts(samples, candidate, True)
                for item in extra["接触撤回"]:
                    item["轮次"] += len(passes)
                events.extend(extra["接触撤回"])
                passes.extend(extra["接触比对轮次"])
                current = None
        kept = set(map(tuple, decode(candidate)))
        if strict and attempt == 0:
            cap = envelope(samples, candidate, current)
            incompatible = violations(samples, cap, list(choices)) - kept
            for pair in incompatible:
                choices.pop(pair, None)
            memo["逐姿剔除候选数"] = len(incompatible)
            memo["逐姿参考"] = {k: v.tolist() for k, v in cap.items()}
            memo["参考峰值"] = {k: float(v.max()) for k, v in cap.items()}
        log.update(
            逐姿复查撤回=len(stricter),
            接触撤回=len(events),
            法线撤回=len(normal),
            剩余=len(kept),
            多方向=sum(a < 0 for v, a in kept),
            回装=current is not None,
        )
        memo["轮次"].append(log)
        if best is None or len(kept) > best[0]:
            audit(samples, candidate, current)
            if strict:
                now = envelope(samples, candidate, current)
                check(not any(exceed(v, cap[k]).any() for k, v in now.items()), "逐姿峰值未保持")
                memo["入选峰值"] = {k: float(v.max()) for k, v in now.items()}
                memo["逐姿撤回点"] = stricter
            details.update(
                接触撤回=events,
                接触退回点数=len(events),
                接触比对轮次=passes,
                接触检查样本数=samples.count if passes else 0,
            )
            best = (len(kept), candidate, lost, details, normal)
            memo["选用轮次"] = attempt
        # Discard only a failed connectivity, not the other ways to fill
        # the same disk. Newly freed neighbours can compete in the next pack.
        failed = set(edits) - kept
        for pair in failed:
            choices.pop(pair, None)
        if not choices or (attempt and not failed):
            break
    n, mesh, restored, details, normal = best
    memo.update(
        原方案删点=memo["轮次"][0]["剩余"], 增加删点=n - memo["轮次"][0]["剩余"], 选用轮次法线撤回=normal
    )
    details["扩展搜索"] = memo
    return mesh, restored, details
