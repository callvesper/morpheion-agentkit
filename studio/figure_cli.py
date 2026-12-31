"""Body comparison commands. Input locations are always explicit."""

from pathlib import Path
import numpy as np
from figure_io import output, save
from storage import sha
from morpheion_agentkit.core import check


def example(where):
    from scan_cli import sample

    rows = []
    for i, (name, scale, sx, sy) in enumerate(
        [
            ("试样", 1, 1, 1),
            ("宽型", 1.2, 1.09, 0.95),
            ("宽型 · 同组", 0.6, 1.09, 0.95),
            ("窄型", 0.58, 0.92, 1.1),
        ]
    ):
        v, f = sample(scale)
        v[:, 0] *= sx
        v[:, 1] *= sy
        joints = {}
        for side, s in [("左", 1), ("右", -1)]:
            p = [
                [s * 22 * sx, 0, 85],
                [s * 41 * sx, -2, 72],
                [s * 58, -3, 58],
                [s * 9, 1, 38],
                [s * 9, 0, 20],
                [s * 9, 0, 2],
            ]
            joints[side] = dict(zip("肩肘腕髋膝踝", (np.array(p) * scale).tolist()))
        path = where / f"sample{i}.npz"
        np.savez(path, v=v, f=f)
        rows.append(
            dict(
                名称=name,
                分组=name.split()[0],
                数据=path.name,
                数据摘要=sha(path),
                关节=joints,
                标高=dict(颅顶=scale * 100, 足底=0, 颏底=scale * 88),
                锚高=[80 * scale, 50 * scale, 20 * scale],
            )
        )
    save(where / "recipe.json", dict(当前=rows[0], 参照=rows[1:]))


def command(args, verbose):
    op = args[0]
    if op == "帮助":
        op = args[1]
        if op == "局部保护":
            return dict(
                用法="局部保护 recipe.json 新目录 [--明细]",
                试跑="局部保护 --示例 新目录",
                取样="局部保护 --取样 sample.json 新目录",
                分层="取样时给控制各加层名，合计两层。可用浮点属性或修改器开关，逐姿对照四种组合和联动。",
                范围="逐姿比较同号点、邻环、锁定点、跨界边和法线。0 保护通过，2 拦截或无响应，1 输入或求值失败。",
                说明="protect.md",
            ), 0
        return dict(
            用法=f"{op} recipe.json 新目录 [--明细]",
            试跑=f"{op} --示例 新目录",
            取样=f"{op} --取样 sample.json 新目录，显式指定装配、网格和帧",
            输入="当前、参照，自带样本或引用相对样本路径。分组后等权，缺项跳过。",
            **(dict(四肢="可选掌面配准、距远端加站、弦段四缘外凸与宽厚峰位。足弓和提踵另用 plan foot。") if op == "曲线对标" else {}),
            说明=op + ".md",
        ), 0
    if op.endswith("复验"):
        check(len(args) == 1, "复验无需参数")
        from figure_test import verify

        return verify(op[:-2]), 0
    if args[1:2] == ["--取样"]:
        check(len(args) == 4, "指定取样配方与新目录")
        from figure_capture import launch

        note = launch(Path(args[2]), Path(args[3]), "保护" if op == "局部保护" else "量形")
        if op == "局部保护" and not verbose:
            return dict(
                配方=str(Path(args[3]) / "recipe.json"),
                **{
                    k: note[k]
                    for k in ("装配摘要", "姿势数", "目标点数", "保护点数", "复原最大误差")
                },
            ), 0
        return (
            note
            if verbose
            else {k: note[k] for k in ("目录", "场景", "网格", "装配摘要", "文件")}
        ), 0
    check(len(args) == 3, f"用法 {op} recipe.json 新目录")
    dest = Path(args[2])
    if op == "局部保护":
        import local_compare as action

        demo = action.example
    elif op == "曲线对标":
        import figure_curves as action

        demo = action.example
    else:
        import figure_stats as action

        demo = example
    with output(dest) as work:
        if args[1] == "--示例":
            demo(work)
            return dict(配方=str(dest / "recipe.json")), 0
        report, summary = action.run(Path(args[1]), work)
    code = 2 if op == "局部保护" and report["结论"] != "保护通过" else 0
    return (report if verbose else dict(**summary, 审阅=str(dest / "index.html"))), code
