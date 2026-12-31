"""Explicit mesh inputs only. No Blender file or scene lookup."""

from pathlib import Path

import numpy as np
from morpheion_agentkit.core import check
from morpheion_agentkit.grid_lod import reduce_grid
from station import read_recipe


def example():
    y, x = np.indices((33, 33), dtype=float)
    z = 2 * np.exp(-((x - 12) ** 2 + (y - 18) ** 2) / 22)
    ring = np.stack([x, y, z], -1)
    flex = ring.copy()
    flex[..., 2] += 0.012 * np.maximum(0, x - 14) ** 2
    return dict(positions=np.stack([ring, flex])), dict(positions=0.05, tile=8, protect=[340])


def command(args):
    check(args.count("--核对") <= 1 and args.count("--交叉") <= 1, "重复减面选项")
    dest = None
    if "--输出" in args:
        check(
            len(args) >= 2 and args.count("--输出") == 1 and args[-2] == "--输出" and "--核对" in args,
            "仅在 --check 后用 --output 新索引.npz 局部恢复超差区域",
        )
        dest = args[-1]
        args = args[:-2]
    check(args.count("--保护区") <= 1, "重复 --guard")
    optimize = "--优化减面" in args
    check(
        args.count("--优化减面") <= 1 and not (optimize and "--核对" in args),
        "--optimize 只用于新方案，复验不要重选点",
    )
    strict = "--严格" in args
    check(args.count("--严格") <= 1 and (not strict or optimize), "--strict 仅与 --optimize 一起用于新方案")
    guarded = "--保护区" in args or optimize
    verify = "--核对" in args
    contacts = "--交叉" in args
    args = [item for item in args if item not in ("--核对", "--交叉", "--保护区", "--优化减面", "--严格")]
    if args[:1] == ["--取样"]:
        check(len(args) == 3 and not verify, "mesh --lod --capture spec.json new-dir [--intersections]")
        from lod_capture_cli import capture

        return capture(args[1], args[2], contacts, guarded, optimize=optimize, strict=strict)
    if args == ["--示例", "折返"]:
        import patch_lod_cli

        data, params = patch_lod_cli.example()
        return patch_lod_cli.command(
            data, dict(params, guard=guarded), [], verify, contacts, optimize=optimize, strict=strict
        )
    if args == ["--示例"]:
        data, params = example()
    else:
        check(len(args) in (2, 3, 4), "mesh --lod grid.npz limits.json [out.npz]")
        params = read_recipe(args[1])
        check(isinstance(params, dict), "限差应为 JSON 对象")
        with np.load(args[0], allow_pickle=False) as obj:
            data = dict(obj)
    if guarded:
        check(params.setdefault("guard", True) is not False, "--guard 与配方 guard=false 冲突")
    if "triangles" in data:
        import patch_lod_cli

        return patch_lod_cli.command(
            data, params, args[2:], verify, contacts, dest, optimize=optimize, strict=strict
        )
    check(not optimize, "--optimize 仅用于三角网或 Blender 取样")
    check(
        not contacts and len(args) <= 3 and not ({"verify", "repair", "guard_report"} & params.keys()),
        "自交和回装复测仅用于三角网格",
    )
    table = None
    if verify:
        check(len(args) == 3, "mesh --lod --check grid.npz limits.json out.npz")
        with np.load(args[2], allow_pickle=False) as src:
            table = dict(src)
    info = {}
    mesh, errors = reduce_grid(data, verify=table, repair=dest is not None, guard_report=info, **params)
    samples, rows, cols, _ = data["positions"].shape
    source = 2 * (rows - 1) * (cols if params.get("wrap") else cols - 1)
    total = len(mesh["triangles"]) + 2 * len(mesh["quads"])
    report = dict(
        网格=[rows, cols],
        样本=samples,
        参数=params,
        保留点数=len(mesh["ids"]),
        原三角面=source,
        现三角面=total,
        保留四边面=len(mesh["quads"]),
        最大插值误差=errors,
        范围="单张规则网格的给定样本。另验回装、面向、接触和未参与选点的姿势。",
    )
    if info:
        report["动态保护"] = info
    if dest is not None:
        report["恢复点数"] = len(mesh["ids"]) - len(table["ids"])
    if dest is not None or (len(args) == 3 and not verify):
        path = Path(dest if dest is not None else args[2])
        check(path.suffix == ".npz", "输出须为新的 npz 文件")
        with path.open("xb") as out:
            np.savez(out, **mesh)
        report["索引"] = str(path)
    return report
