"""Explicit geometric observations and human pairwise preferences, never inferred from downloads."""

from collections import Counter
from pathlib import Path

from dataset_measure import measure
from dataset_mesh import inspect, load
from figure_io import keys, label, output, read, save
from morpheion_agentkit.core import check
from storage import canonical, digest, sha

VERSION = "formkit-preference-1"
SPLITS = ("train", "valid", "test")
RIGHTS = ("明确允许", "明确禁止", "未确认")


def guide():
    return {
        "用法": [
            "dataset inspect FILE [MEMBER]",
            "dataset render JOB DIR",
            "dataset template whole|body|face|joint|garment",
            "dataset example DIR",
            "dataset collect JOB DIR",
            "dataset export JOB LABELS DIR",
        ],
        "说明": "dataset.md",
        "范围": "只读显式 PMX、ZIP 成员或三角网格 NPZ。采集和偏好导出分开。",
    }, 0


def template(kind):
    plans = read(Path(__file__).parent / "samples/dataset.json")
    check(kind in plans, "模板可选 " + ", ".join(plans))
    plan = plans[kind]
    names = [plan["原点"], *plan["标尺"], *plan.get("横轴", []), *plan.get("纵轴", [])]
    for key in ("距离", "夹角", "弦高"):
        for refs in plan.get(key, {}).values():
            names.extend(refs[:3])
    item = {
        "编号": "sample01",
        "角色": "待填",
        "版本": "待填",
        "几何组": "待分组",
        "姿势": "待填",
        "协议": kind,
        "来源": "待填",
        "文件": "",
        "文件摘要": "",
        "模型摘要": "",
        "材质": [],
        "标点": {name: {} for name in names},
        "许可": {"本地研究": "未确认", "训练": "未确认", "凭证": "", "凭证摘要": ""},
    }
    return {
        "格式": VERSION,
        "用途": "实采",
        "协议": {kind: plan},
        "划分": {},
        "样本": [item],
        "对照": [],
    }


def jsonl(path, rows):
    path.write_text("".join(canonical(r) + "\n" for r in rows), encoding="utf-8")


def example(folder):
    import numpy as np

    from scan_cli import sample

    p = {
        "主类": "形体",
        "部位": "中段",
        "表面": "试片",
        "原点": "底",
        "标尺": ["底", "顶"],
        "站高": [i / 100 for i in range(5, 96, 3)],
        "截面": "闭环",
        "距离": {"中段宽": ["左", "右"]},
        "弦高": {"前缘": ["下", "中", "上", "Y"]},
    }
    job = {"格式": VERSION, "用途": "演示", "协议": {"profile": p}, "划分": {}, "样本": [], "对照": []}
    proof = folder / "demo.txt"
    proof.write_text("Generated calibration shapes. Demonstration only.\n", encoding="utf8")
    for i in range(4):
        group = f"shape{i}"
        if i < 3:
            job["划分"][group] = SPLITS[i]
        ids = []
        for j in range(2):
            ident = f"s{i}-{j}"
            ids.append(ident)
            v, f = sample()
            v[:, 1] *= 1 + i * 0.08
            v[:, 0] *= 1 + j * 0.12 * np.exp(-(((v[:, 2] - 51) / 10) ** 2))
            file = folder / (ident + ".npz")
            np.savez(file, v=v, f=f)
            marks = {
                "底": {"坐标": [0, 0, 0]},
                "顶": {"坐标": [0, 0, 100]},
                **{
                    name: {"点号": k}
                    for name, k in zip(("左", "右", "下", "中", "上"), (2000, 2020, 1630, 2030, 2430))
                },
            }
            job["样本"].append(
                {
                    "编号": ident,
                    "角色": group,
                    "版本": str(j),
                    "几何组": group,
                    "姿势": "静止",
                    "协议": "profile",
                    "来源": "合成试片",
                    "文件": file.name,
                    "文件摘要": sha(file),
                    "模型摘要": sha(file),
                    "材质": [0],
                    "标点": marks,
                    "许可": {
                        "本地研究": "明确允许",
                        "训练": "明确允许" if i < 3 else "未确认",
                        "凭证": proof.name,
                        "凭证摘要": sha(proof),
                    },
                }
            )
        job["对照"].append({"编号": f"p{i}", "候选": ids, "问题": "哪一侧的中段向上下过渡更自然？"})
    save(folder / "job.json", job)
    return {"示例": "job.json", "用途": "演示数据只写 demo- 前缀的分区，不作为真实偏好"}


def observe(spec, root, plans, splits, demo):
    keys(spec, "编号 角色 版本 几何组 姿势 协议 来源 文件 文件摘要 成员 模型摘要 材质 标点 许可 视图")
    meta = {k: label(spec[k]) for k in ("编号", "角色", "版本", "几何组", "姿势", "协议")}
    check(isinstance(spec["来源"], str) and spec["来源"].strip(), "缺少来源")
    group = meta["几何组"]
    plan = plans[meta["协议"]]
    check(demo or plan["表面"] != "试片", "演示试片不得进入实采")
    perm = spec["许可"]
    keys(perm, "本地研究 训练 凭证 凭证摘要")
    check(all(perm[k] in RIGHTS for k in ("本地研究", "训练")), "分别登记本地研究与训练许可")
    meta.update(来源=spec["来源"], 许可=perm, 划分=splits.get(group, "未分"), 排除=[])
    if perm["本地研究"] != "明确允许":
        meta["排除"].append("未确认研究许可" if perm["本地研究"] == "未确认" else "研究受限")
        return meta
    check(
        all(spec[k] != "待填" for k in ("角色", "版本", "来源", "姿势")), "请补齐角色、版本、来源与姿势"
    )
    check(sha(root / perm["凭证"]) == perm["凭证摘要"], "许可凭证不符")
    info, data = load(root / spec["文件"], spec.get("成员"))
    check(
        data is not None
        and info["文件摘要"] == spec["文件摘要"]
        and info["模型摘要"] == spec["模型摘要"],
        "核对文件、模型摘要及包内成员",
    )
    meta.update(info)
    meta.update(measure(spec, plan, data))
    meta["材质"] = spec["材质"]
    meta["标点"] = spec["标点"]
    if perm["训练"] != "明确允许":
        meta["排除"].append("训练未获准")
    if group in {"待分组", "未知", "未确认", "未分组"} or group not in splits:
        meta["排除"].append("未分组或未划分")
    if meta["缺测站数"]:
        meta["排除"].append("存在缺测")
    return meta


def partition(records):
    # All declared templates, subjects, identical members and identical measured
    # surfaces must stay together, including transitive links via other samples.
    parent = {k: k for k in records}

    def root(k):
        while k != parent[k]:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    seen = {}
    for k, row in records.items():
        for key in ("角色", "几何组", "模型摘要", "几何摘要"):
            value = row.get(key)
            if not value or value in {"待分组", "未知", "未确认", "未分组"}:
                continue
            prior = seen.setdefault((key, value), k)
            parent[root(k)] = root(prior)
    folds = {}
    for k, row in records.items():
        split = row["划分"]
        if split in SPLITS:
            check(
                folds.setdefault(root(k), split) == split,
                "划分泄漏，同角色、同底模或相同几何跨集合 " + k,
            )
    templates = {}
    for k, row in records.items():
        templates.setdefault(root(k), set()).add(row["几何组"])
    for k, row in records.items():
        row["关联组"] = digest(sorted(templates[root(k)]))[:16]
    return len({root(k) for k, r in records.items() if not r["排除"]})


def entry(value, root):
    """A registrar may supply a row inline or keep it beside the explicit model."""
    if not isinstance(value, str):
        return value
    path = (root / value).resolve()
    spec = read(path)

    def resolve(name):
        return str(path.parent / name)

    spec["文件"] = resolve(spec["文件"])
    spec["许可"]["凭证"] = resolve(spec["许可"]["凭证"])
    if "视图" in spec:
        images = spec["视图"]["图片"]
        spec["视图"]["图片"] = {name: resolve(v) for name, v in images.items()}
    return spec


def collect(path):
    from dataset_review import comparisons

    stamp = sha(path)
    job = read(path)
    keys(job, "格式 用途 协议 划分 样本 对照")
    check(job["格式"] == VERSION and job["用途"] in ("演示", "实采"), "数据格式或用途不符")
    splits = job["划分"]
    check(
        type(splits) is dict and all(label(k) and v in SPLITS for k, v in splits.items()),
        "划分用 train、valid、test",
    )
    check(type(job["样本"]) is list and job["样本"], "需显式样本清单")
    job["样本"] = [entry(v, path.parent) for v in job["样本"]]
    records = {}
    for spec in job["样本"]:
        name = label(spec["编号"])
        check(name not in records, "重复样本 " + name)
        try:
            records[name] = observe(spec, path.parent, job["协议"], splits, job["用途"] == "演示")
            records[name]["登记摘要"] = digest(spec)
        except Exception as e:
            raise ValueError(f"样本 {name} 校验失败 {e}") from e
    groups = partition(records)
    pairs = comparisons(job, records, path.parent)
    check(stamp == sha(path), "采集时清单已变化")
    summary = {
        "格式": VERSION,
        "用途": job["用途"],
        "清单摘要": stamp,
        "登记": len(records),
        "可配对样本": sum(not r["排除"] for r in records.values()),
        "已测": sum("特征" in r for r in records.values()),
        "候选独立组": groups,
        "排除原因": dict(Counter(t for r in records.values() for t in r["排除"])),
        "可盲评": sum(not p["排除"] for p in pairs.values()),
    }
    return job, records, pairs, summary


def export(folder, labels, pairs, records, demo):
    keys(labels, "格式 评价者 来源 选择")
    check(labels["格式"] == VERSION and labels["来源"] == "人工", "需人工盲评记录")
    reviewer = label(labels["评价者"])
    check(type(labels["选择"]) is list, "需要人工选择列表")
    used = set()
    result = {k: [] for k in SPLITS}
    audit = []
    for vote in labels["选择"]:
        keys(vote, "编号 对照摘要 选择 原因")
        k = label(vote["编号"])
        check(k in pairs and k not in used, "无效或重复的对照编号")
        used.add(k)
        pair = pairs[k]
        check(
            not pair["排除"] and vote["对照摘要"] == pair["对照摘要"],
            "对照不可用或已变化，请重新盲评 " + k,
        )
        choice = vote["选择"]
        check(choice in ("A", "B", "相当", "都不合适", "看不清"), "未知评价")
        check(isinstance(vote.get("原因", ""), str), "原因应为文本")
        a, b = [records[t] for t in pair["顺序"]]
        status = choice
        if choice in ("A", "B"):
            status = a["划分"]
            result[status].append(
                {
                    "对照摘要": pair["对照摘要"],
                    "协议摘要": a["协议摘要"],
                    "关联组": a["关联组"],
                    "证据类型": pair["证据类型"],
                    "A": a["特征"],
                    "B": b["特征"],
                    "A胜": int(choice == "A"),
                }
            )
        audit.append(dict(vote, 评价者=reviewer, 顺序=pair["顺序"], 去向=status))
    for split, rows in result.items():
        jsonl(folder / (("demo-" if demo else "") + split + ".jsonl"), rows)
    jsonl(folder / "votes.jsonl", audit)
    return {
        "评定": len(audit),
        "未决胜负": len(audit) - sum(map(len, result.values())),
        "偏好对": {k: len(v) for k, v in result.items()},
    }


def command(args):
    if not args:
        return guide()
    op = args[0]
    if op == "render" and len(args) == 3:
        from quickview import run

        return run(Path(args[1]), Path(args[2]))
    if op == "template" and len(args) == 2:
        return template(args[1]), 0
    if op == "inspect" and len(args) in (2, 3):
        return inspect(*args[1:]), 0
    if op == "example" and len(args) == 2:
        with output(Path(args[1])) as stage:
            return example(stage), 0
    check((op, len(args)) in {("collect", 3), ("export", 4)}, "用法见 ./cli help dataset")
    dest = Path(args[-1])
    with output(dest) as folder:
        job, records, pairs, summary = collect(Path(args[1]).resolve())
        if op == "collect":
            from dataset_review import write

            save(folder / "protocols.json", job["协议"])
            jsonl(folder / "observations.jsonl", records.values())
            jsonl(
                folder / "pairs.jsonl",
                ({k: v for k, v in p.items() if k != "展示"} for p in pairs.values()),
            )
            write(folder, pairs)
        else:
            approved = {r["协议"] for r in records.values() if not r["排除"]}
            save(folder / "protocols.json", {k: job["协议"][k] for k in sorted(approved)})
            summary.update(export(folder, read(Path(args[2])), pairs, records, job["用途"] == "演示"))
        save(folder / "summary.json", summary)
        save(
            folder / "STATIC_ACCEPTANCE_STATUS.json",
            {"pixel_provenance": "FITTED", "文件": {f.name: sha(f) for f in folder.iterdir()}},
        )
    return dict(summary, 目录=str(dest)), 0
