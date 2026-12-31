"""Portable, local review for photographs of one or two native scenes."""

import os
import re
import tempfile
from hashlib import sha256
from pathlib import Path
from urllib.parse import quote

from morpheion_agentkit.core import check
from morpheion_agentkit.photo_recipe import lens
from morpheion_agentkit.routes import number
from pick_cli import image_proof
from storage import canonical, digest, sha

INDEX = "index.html"
STATUS = "index.json"
TEMPLATE = Path(__file__).with_name("gallery.html")
FIXED = {INDEX, STATUS}


def title(s, n=72):
    check(
        type(s) is str and 0 < len(s) <= n and s.strip() == s and s.isprintable(),
        "标题、物件名或说明长度不符",
    )
    return s


def signature(v):
    check(type(v) is str and re.fullmatch("[0-9a-f]{64}", v), "需要小写的 SHA-256")
    return v


def local(root, name):
    title(name, 512)
    parts = name.split("/")
    check(
        "\\" not in name
        and all(p not in ("", ".", "..") for p in parts)
        and name not in FIXED
        and ":" not in name,
        "需要目录内相对路径",
    )
    p = root
    for part in parts:
        p = p / part
        check(not p.is_symlink(), "素材路径中不可有链接")
    check(p.is_file(), "缺少素材 " + name)
    return p


def proof(root, name, source):
    path = local(root, name)
    note = path.with_suffix(".json")
    check(note.relative_to(root).as_posix() not in FIXED, "请将实拍放入子目录")
    r = image_proof(path, source)
    view = lens(r["机位"])
    clock = r["时刻"]
    check(
        type(clock) is list
        and len(clock) == 2
        and type(clock[0]) is int
        and -1048574 <= clock[0] <= 1048574
        and number(clock[1], 0.0, 1.0, "子帧") < 1
        and view["尺寸"] == r["尺寸"]
        and r["引擎"] == "BLENDER_EEVEE_NEXT"
        and number(r["投影峰差px"], 0.0, 1.0, "投影峰差") < 0.12,
        "机位、画幅、引擎或投影变化",
    )
    fixed = dict(
        机位=view, 时刻=clock, 灯光=title(r["灯光"]), 摄影=signature(r["摄影"]), 设备=signature(r["设备"])
    )
    file = dict(路径=name, sha256=r["sha256"], 记录=note.relative_to(root).as_posix(), 摘要=sha(note))
    return fixed, file


def prepare(root, spec):
    check(root.is_dir() and not root.is_symlink(), "请给出实拍所在的目录")
    required = {"标题", "版本", "对照"}
    check(
        type(spec) is dict and required <= set(spec) <= required | {"说明", "对象", "参照"},
        "样册需要标题、版本和对照表",
    )
    versions = spec["版本"]
    check(type(versions) is list and 1 <= len(versions) <= 2, "每册限一版或两版")
    keys = []
    labels = []
    for v in versions:
        check(type(v) is dict and set(v) == {"名称", "工程"}, "请明确版本名和工程 SHA-256")
        keys.append(signature(v["工程"]))
        labels.append(title(v["名称"], 32))
    check(len(set(labels)) == len(keys) == len(set(keys)), "重复的版本名或工程")
    objects = spec.get("对象", [])
    check(
        type(objects) is list
        and len(objects) <= 256
        and len({title(k, 128) for k in objects}) == len(objects),
        "取面对象名重复或过多",
    )
    refs = spec.get("参照", {})
    check(type(refs) is dict and len(refs) <= 64, "参照须为对照名与来源表")
    refpaths = {}
    files = {}
    for label, row in refs.items():
        title(label)
        check(label != "__proto__", "参照名为保留字")
        check(
            type(row) is dict
            and set(row) == {"路径", "sha256", "pixel_provenance"}
            and row["pixel_provenance"] in ("ORIGINAL_CROP", "FITTED", "DERIVED_MASK"),
            "请标明已有参照的来源和指纹",
        )
        p = local(root, row["路径"])
        check(
            p.suffix.lower() in (".png", ".jpg", ".jpeg") and signature(row["sha256"]) == sha(p),
            "参照类型或实际指纹不同",
        )
        refpaths[label] = quote(row["路径"])
        files[row["路径"]] = row["sha256"]
    rows = spec["对照"]
    check(type(rows) is list and 1 <= len(rows) <= 1024, "请列出 1–1024 组对照")
    records = []
    links = []
    seen = set()
    used = set()
    for r in rows:
        check(
            type(r) is dict
            and {"栏目", "图片"} <= set(r) <= {"栏目", "图片", "说明", "参照"}
            and type(r["图片"]) is list
            and len(r["图片"]) == len(keys),
            "每条需要栏目和按版本顺序列出的实拍",
        )
        ref = r.get("参照")
        if "参照" in r:
            check(title(ref) in refs, "缺少参照")
            used.add(ref)
        facts = []
        images = []
        group = title(r["栏目"], 48)
        for path, key in zip(r["图片"], keys, strict=True):
            one, file = proof(root, path, key)
            check(not facts or facts[0] == one, "不是同机位、同灯光和同一时刻 " + path)
            check(file["路径"] not in files and file["记录"] not in files, "同一图片、状态或参照重复出现")
            files[file["路径"]] = file["sha256"]
            files[file["记录"]] = file["摘要"]
            images.append(file)
            facts.append(one)
        still = facts[0]
        view = still["机位"]
        time = sum(still["时刻"])
        ident = (view["名称"], time, still["灯光"])
        check(ident not in seen, "同名机位、时间和灯组重复")
        seen.add(ident)
        records.append(dict(共同=still, 图=images))
        links.append(
            dict(
                section=group,
                view=view["名称"],
                frame=time,
                lamp=still["灯光"],
                size=view["尺寸"],
                kind=view["镜头"],
                comment=title(r["说明"], 500) if "说明" in r else "",
                ref=ref,
                paths=[quote(q["路径"]) for q in images],
                records=[quote(q["记录"]) for q in images],
            )
        )
    check(used == set(refs), "存在未使用参照")
    data = dict(
        title=title(spec["标题"], 128),
        note=title(spec["说明"], 900) if "说明" in spec else "",
        labels=labels,
        keys=keys,
        objects=objects,
        refs=refpaths,
        rows=links,
    )
    return (
        data,
        dict(
            pixel_provenance="FITTED",
            版本=versions,
            核对=records,
            参照=refs,
            清单=digest(spec),
            图组=len(links),
            实拍数=len(links) * len(versions),
        ),
        files,
    )


def render(data):
    payload = canonical(data).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    mark = "/*DATA*/"
    text = TEMPLATE.read_text(encoding="utf8")
    check(text.count(mark) == 1, "样册模板不符")
    return text.replace(mark, payload).encode("utf-8")


def emit(root, html, state, write):
    check(not root.is_symlink(), "请用常规目录")
    page = root / INDEX
    note = root / STATUS
    check(not page.is_symlink() and not note.is_symlink(), "请勿替换链接")
    if write and not page.exists() and not note.exists():
        with tempfile.TemporaryDirectory(dir=root) as folder:
            a = Path(folder) / INDEX
            b = Path(folder) / STATUS
            a.write_bytes(html)
            b.write_text(canonical(state) + "\n", encoding="utf-8")
            os.link(b, note)
            try:
                os.link(a, page)
            except BaseException:
                if b.samefile(note):
                    note.unlink()
                raise
    check(
        page.is_file()
        and note.is_file()
        and sha(page) == state["页面"]
        and note.read_bytes() == (canonical(state) + "\n").encode("utf8"),
        "样册未创建或原有页面、实拍记录不同，请保留手改",
    )


def catalog(root, spec, write=False):
    data, state, files = prepare(root, spec)
    page = render(data)
    state["页面"] = sha256(page).hexdigest()
    emit(root, page, state, write)
    return state
