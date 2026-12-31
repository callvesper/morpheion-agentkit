"""Export a named animated subassembly only after a fresh process matches its source samples."""

from morpheion_core import json_io as json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from blend_job import invoke, source
from morpheion_core.contact_plan import name
from morpheion_core.core import check
from morpheion_core.routes import number
from storage import canonical, sha


def validate(spec):
    check(
        type(spec) is dict
        and {"名称", "骨架", "网格", "时刻"}
        <= spec.keys()
        <= {"名称", "骨架", "网格", "时刻", "场景", "限差mm", "辅助", "来源"},
        "绑定件需要名称、骨架、网格与时刻",
    )
    name(spec["骨架"])
    check(len(name(spec["名称"]).encode()) <= 63, "集合名称过长")
    if "场景" in spec:
        name(spec["场景"])
    members = spec["网格"]
    check(type(members) is dict and 1 <= len(members) <= 128, "请给网格名和相应选区，整件用空对象")
    aux = spec.get("辅助", [])
    check(type(aux) is list and len(aux) <= 256, "辅助物体请给名称数组")
    keys = [spec["骨架"], *members, *aux]
    check(all(name(k) for k in keys) and len(set(keys)) == len(keys), "物体重名")
    for rule in members.values():
        check(
            type(rule) is dict
            and set(rule) <= {"点组", "权重下限", "点属性", "保留修改器"}
            and ("权重下限" not in rule or "点组" in rule)
            and not ("点组" in rule and "点属性" in rule),
            "用点组或点属性指定选区",
        )
        if "点组" in rule:
            name(rule["点组"])
            number(rule.get("权重下限", 0), 0, 1, "权重下限")
        if "点属性" in rule:
            name(rule["点属性"])
        if "保留修改器" in rule:
            names = rule["保留修改器"]
            check(
                type(names) is list and all(name(k) for k in names) and len(set(names)) == len(names),
                "修改器名重复",
            )
    times = spec["时刻"]
    check(
        type(times) is list
        and 1 <= len(times) <= 1024
        and all(number(t, -1000000, 1000000, "时刻") == t for t in times)
        and times == sorted(set(times)),
        "时刻需严格递增，最多 1024 个",
    )
    number(spec.get("限差mm", 0.002), 0, 1, "限差mm")


def bound(raw, table, out, *, verify=False):
    model, stamp = source(raw)
    path = Path(table).resolve()
    check(path.is_file() and path.stat().st_size < 4 * 1024**2, "需要本地绑定件清单")
    mark = sha(path)
    spec = json.loads(path.read_bytes())
    validate(spec)
    check(spec.get("来源", stamp) == stamp, "装配摘要不同")
    target = Path(out).absolute()
    check(
        target.parent.is_dir() and target.suffix.lower() == ".blend" and not target.is_symlink(),
        "需给 .blend 路径",
    )
    if verify:
        existing, prior = source(target)
        check(not model.samefile(existing), "请选择独立的分件")
    else:
        check(not target.exists(), "仅写入新文件，已有工程可用 --validate 复查")
    with TemporaryDirectory(dir=None if verify else target.parent) as tmp:
        work = Path(tmp).resolve()
        (work / "input.json").write_text(canonical(spec))
        info = invoke(model, "bound_scene.py", work, "reference" if verify else "extract")
        candidate = existing if verify else work / "part.blend"
        exported = sha(candidate)
        result = invoke(candidate, "bound_scene.py", work, "compare")
        check(
            stamp == sha(model)
            and mark == sha(path)
            and exported == sha(candidate)
            and (not verify or prior == exported),
            "复查期间输入或分件发生变化",
        )
        if not verify:
            os.link(candidate, target)
        return dict(
            工程=str(target), 来源=stamp, 清单摘要=mark, 分件摘要=exported, 只读复查=verify, **info, **result
        )
