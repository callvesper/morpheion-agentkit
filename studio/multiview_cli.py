"""Create a numbered set of reproducible, physically calibrated solid views."""

from morpheion_core import json_io as json
import os
from pathlib import Path
import subprocess
import tempfile
from time import monotonic

from morpheion_core.core import check
from morpheion_core.pose import plan, stamp
from morpheion_core.routes import number, vec
from station import read_recipe
from storage import ROOT, CACHE, sha, canonical

USAGE = "多视 assembly.json cameras.json [--控制 controls.json [--绑定 binding.json [--随面映射 map.json]]] [--明细] 或 多视 --示例"


def example():
    from quad_accept import example as pad

    doc, ctrl, _ = pad()
    views = [
        dict(名称="正", 中心mm=[0, 0, 0], 画宽mm=26, 尺寸=[640, 480]),
        dict(名称="背", 中心mm=[0, 0, 0], 画宽mm=26, 角度=[180, 12], 尺寸=[640, 480]),
        dict(
            名称="偏移",
            姿势="偏移",
            中心mm=[0, 0, 0],
            画宽mm=26,
            角度=[-32, 46],
            显示=["软垫"],
            尺寸=[480, 640],
        ),
    ]
    return doc, views, ctrl


def normalize(doc, items, program, binding=None):
    check(
        type(doc) is dict and type(doc.get("部件")) is list and 1 <= len(doc["部件"]) <= 128,
        "多视需要明确的组合件",
    )
    parts = [r.get("名称") for r in doc["部件"] if type(r) is dict]
    check(
        len(parts) == len(doc["部件"])
        and all(type(r) is str and r for r in parts)
        and len(parts) == len(set(parts)),
        "部件名缺失或重复",
    )
    poses = {k for k, _, _ in plan(doc, program)[2]} if program is not None else {"静止"}
    if binding is not None:
        poses = {row[0] for row in binding.poses}
    check(type(items) is list and 1 <= len(items) <= 24, "每组需要 1–24 个机位")
    used = set()
    result = []
    for spec in items:
        check(
            type(spec) is dict
            and {"名称", "中心mm", "画宽mm"}
            <= set(spec)
            <= {"名称", "中心mm", "画宽mm", "角度", "显示", "用色", "姿势", "尺寸", "转屏度", "剖面mm"},
            "机位字段无效",
        )
        label = spec["名称"]
        check(
            type(label) is str
            and label.isprintable()
            and 0 < len(label.strip()) <= len(label) <= 64
            and label not in used,
            "机位名称需要简短且唯一",
        )
        used.add(label)
        shown = spec.get("显示", parts)
        check(
            type(shown) is list
            and shown
            and all(type(k) is str and k in parts for k in shown)
            and len(shown) == len(set(shown)),
            "显示需要已有部件名且不能重复",
        )
        pose = spec.get("姿势", "静止")
        check(type(pose) is str and pose in poses, "姿势不在复测中")
        palette = spec.get("用色", "灰模")
        check(palette in ("分件", "灰模"), "用色只能选灰模或分件")
        pixels = spec.get("尺寸", [960, 960])
        check(
            type(pixels) is list
            and len(pixels) == 2
            and all(type(v) is int and 160 <= v <= 2560 for v in pixels),
            "尺寸需要两个 160–2560 的整数",
        )
        result.append(
            dict(
                名称=label,
                姿势=pose,
                用色=palette,
                显示=shown,
                尺寸=pixels,
                角度=vec(spec.get("角度", [0, 0]), 2, 360, "偏航和俯仰"),
                中心mm=vec(spec["中心mm"], 3, 2.0e4, "中心mm"),
                画宽mm=number(spec["画宽mm"], 0.5, 2.0e4, "画宽mm"),
            )
        )
        if "剖面mm" in spec:
            result[-1]["剖面mm"] = number(spec["剖面mm"], -19000, 19000, "剖面mm")
        if "转屏度" in spec:
            result[-1]["转屏度"] = number(spec["转屏度"], -360, 360, "转屏度")
    return result


def scanlines(path):
    """Compare Blender RGB scans across renders without counting Date or RenderTime."""
    import hashlib
    import struct
    import zlib

    data = path.read_bytes()
    check(data[:8] == b"\x89PNG\r\n\x1a\n", "PNG 文件头错误")
    offset, blocks, head = 8, [], None
    while offset + 12 <= len(data):
        size, tag = struct.unpack_from(">I4s", data, offset)
        end = offset + 8 + size
        check(end + 4 <= len(data), "PNG 数据截断")
        value = data[offset + 8 : end]
        check(zlib.crc32(data[offset + 4 : end]) == struct.unpack_from(">I", data, end)[0], "PNG 校验失败")
        if tag == b"IHDR":
            head = value
        elif tag == b"IDAT":
            blocks.append(value)
        offset = end + 4
        if tag == b"IEND":
            break
    check(
        head is not None
        and len(head) == 13
        and head[8:] in (bytes([8, 2, 0, 0, 0]), bytes([8, 6, 0, 0, 0]))
        and blocks
        and data[-8:-4] == b"IEND",
        "不支持的灰模图片编码",
    )
    w, h = struct.unpack_from(">II", head)
    size = (w * (3 if head[9] == 2 else 4) + 1) * h
    check(0 < w <= 8192 and 0 < h <= 8192, "灰模图片过大")
    stream = zlib.decompressobj()
    rows = stream.decompress(b"".join(blocks), size + 1)
    check(stream.eof and len(rows) == size and not stream.unused_data, "图像扫描行长度错误")
    return hashlib.sha256(head + rows).hexdigest()


def verify(folder, request):
    import struct

    output = json.loads((folder / "result.json").read_bytes())
    check(
        output["回位"] and not output["已开档"] and len(output["视图"]) == len(request["机位"]),
        "视图数或回位异常",
    )
    doc_key, ctrl_key = (stamp(request[k]) for k in ("配方", "控制"))
    rig = {k + "摘要": stamp(request[k]) for k in ("绑定", "随面映射") if k in request}
    repeated = {}
    for i, (row, spec) in enumerate(zip(output["视图"], request["机位"])):
        file = folder / ("%02d.png" % i)
        record = file.with_suffix(".json")
        check(not file.is_symlink() and not record.is_symlink(), "多视输出不能使用链接")
        check(
            row == json.loads(record.read_bytes())
            and row["机位"] == spec
            and row["配方摘要"] == doc_key
            and row["控制摘要"] == ctrl_key
            and {k: row[k] for k in ("绑定摘要", "随面映射摘要") if k in row} == rig
            and row["pixel_provenance"] == "FITTED"
            and row["引擎"] == "BLENDER_WORKBENCH"
            and row["sha256"] == sha(file),
            "机位、求值或图像变化",
        )
        with file.open("rb") as f:
            header = f.read(24)
        check(
            header[:8] == b"\x89PNG\r\n\x1a\n" and list(struct.unpack(">II", header[16:])) == spec["尺寸"],
            "多视图大小不符",
        )
        if "剖面mm" in spec:
            check(abs(row["剖面回读mm"] - spec["剖面mm"]) < 0.005, "剖面深度与机位不符")
        same = repeated.setdefault(spec["姿势"], row["求值摘要"])
        check(same == row["求值摘要"], "相同姿势求值不一致")
    return output


def run(doc, inputs, program, verbose, raw=None, mapping=None):
    check(program is not None or raw is None, "骨架多视需要控制")
    check(raw is not None or mapping is None, "随面映射需要绑定")
    binding = None
    if raw is not None:
        from morpheion_core.skinfield import Binding

        binding = Binding(doc, program, raw)
    views = normalize(doc, inputs, program, binding)
    request = dict(配方=doc, 控制=program, 机位=views)
    if raw is not None:
        request["绑定"] = raw
    if mapping is not None:
        from morpheion_core.stencil import Transfer
        from morpheion_core.follow_mesh import supports

        path = Transfer.from_data(mapping)
        check(path.count == binding.count, "随面映射和绑定点数不符")
        supports(path)
        request["随面映射"] = mapping
    target = CACHE / "views"
    check(not target.is_symlink() and not CACHE.is_symlink(), "缓存目录不能使用链接")
    target.mkdir(exist_ok=True, parents=True)
    started = monotonic()
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        folder = Path(tmp)
        data = canonical(request).encode()
        check(len(data) <= 52 * 1024**2, "试件过大，请分组")
        (folder / "input.json").write_bytes(data)
        launch = [
            "xvfb-run",
            "-a",
            "-s",
            "-screen 0 1280x1024x24 -nolisten tcp",
            os.environ["BLENDER"],
            "--factory-startup",
            "-b",
            "-Y",
            "-t",
            "6",
            "--python-exit-code",
            "1",
            "-P",
            str(ROOT / "multiview_studio.py"),
            "--",
            tmp,
        ]
        env = dict(
            PATH=os.environ["PATH"],
            LANG="C.UTF-8",
            HOME=tmp,
            TMPDIR=tmp,
            XDG_RUNTIME_DIR=tmp,
            PYTHONDONTWRITEBYTECODE="1",
            OPENBLAS_NUM_THREADS="1",
            LIBGL_ALWAYS_SOFTWARE="1",
        )
        proc = subprocess.run(
            ["timeout", "-k", "10", "600", *launch],
            env=env,
            cwd=tmp,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        check(proc.returncode == 0, "多视出图失败 " + proc.stdout.decode(errors="replace")[-660:])
        output = verify(folder, request)
        key = stamp(output)
        dest = target / key
        check(not dest.is_symlink(), "缓存结果不能使用链接")
        if not dest.exists():
            staging = folder / "ready"
            staging.mkdir()
            for name in [
                "result.json",
                *("%02d.%s" % (i, ext) for i in range(len(views)) for ext in ("png", "json")),
            ]:
                (folder / name).rename(staging / name)
            try:
                staging.rename(dest)
            except OSError:
                if not dest.exists():
                    raise
        check(verify(dest, request) == output, "同摘要视图不符")
        if not verbose:
            output.pop("视图")
        output.update(
            图片={s["名称"]: str(dest / ("%02d.png" % i)) for i, s in enumerate(views)},
            记录=str(dest / "result.json"),
            请求用时秒=round(monotonic() - started, 3),
        )
        return output


def command(args, verbose):
    if args == ["--示例"]:
        return run(*example(), verbose), 0
    check(
        len(args) in (2, 4, 6, 8)
        and args.count("-") <= 1
        and args[2::2] == ["--控制", "--绑定", "--随面映射"][: len(args) // 2 - 1],
        USAGE,
    )
    doc, views = map(read_recipe, args[:2])
    fields = [read_recipe(f) for f in args[3::2]]
    return run(doc, views, fields[0] if fields else None, verbose, *fields[1:]), 0
