"""Two entry points share a passive JSON contract."""

from pathlib import Path
import argparse
from .figure_guide import hip
from .figure_guide.guide import require


def help_text():
    return dict(
        单位="毫米，角度为度。参数及轨迹均须显式提供，不读取场景。",
        用法=[
            "胯部 示例",
            "胯部 采样 --场景 A.blend --配方 C.json --另存 new.npz",
            "胯部 预制 --预制 P.json [--股骨长 mm] [--截面 rings.json] [--明细]",
            "胯部 随动 --预制 P.json --屈髋 左 右",
            "胯部 复查 --预制 P.json --轨迹 A.npz --中心 点号 [--股骨长 mm] [--明细]",
            "胯部 拟合 --预制 P.json --轨迹 A.npz --目标 B.npz --另存 map-new.json",
            "胯部 试修 --预制 P.json --轨迹 A.npz --中心 点号 --映射 M.json [--体量 0..1] [--展褶 0..1] [--另存 new.npz] [--明细]",
            "胯部复验",
        ],
        说明="预制加 --明细 输出深度场和桥面曲线。随动输入正屈髋，轨迹遵循捕获端负屈髋。",
    )


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def command(args, detail=False):
    if not args or args[0] in ("帮助", "--help", "-h"):
        return help_text()
    op = args[0]
    if op == "示例":
        require(len(args) == 1, "示例不接受路径")
        return hip.read(Path(__file__).with_name("hip.json"))
    require(op in ("预制", "随动", "试修", "复查", "拟合", "采样"), "未知胯部操作")
    q = Parser(add_help=False, allow_abbrev=False)
    if op == "采样":
        for k in ["场景", "配方", "另存"]:
            q.add_argument("--" + k, type=Path, required=True)
        return capture(q.parse_args(args[1:]))
    q.add_argument("--预制", type=Path, required=True)
    if op == "随动":
        q.add_argument("--屈髋", nargs=2, type=float, required=True)
    if op in ("预制", "复查"):
        q.add_argument("--股骨长", type=float)
    if op == "预制":
        q.add_argument("--截面", type=Path)
    if op in ("试修", "复查"):
        q.add_argument("--轨迹", type=Path, required=True)
        q.add_argument("--中心", type=int, required=True)
    if op == "拟合":
        q.add_argument("--轨迹", type=Path, required=True)
        q.add_argument("--目标", type=Path, required=True)
        q.add_argument("--另存", type=Path, required=True)
    if op == "试修":
        q.add_argument("--映射", type=Path, required=True)
        q.add_argument("--体量", type=float, default=1)
        q.add_argument("--展褶", type=float, default=1)
        q.add_argument("--另存", type=Path)
    a = q.parse_args(args[1:])
    p = hip.read(a.预制)
    hip.validate(p)
    if op == "预制":
        result = hip.surface(p, a.股骨长, hip.read(a.截面) if a.截面 else None)
        if not detail:
            for k in ["髋前", "桥面", "局部曲面"]:
                points = result.pop(k)
                result[k + "采样"] = (
                    len(points) if k != "局部曲面" else [len(points), len(points[0])]
                )
            result["中央凸高"] = p["凸高"] * result["股骨长"] / p["股骨长"]
        return result
    if op == "随动":
        return dict(
            zip(
                "静态 随动 左深屈 右深屈 边缘 左展褶 右展褶".split(),
                hip.weights(p, *a.屈髋),
            )
        )
    from .figure_guide import motion

    track = motion.load(a.轨迹)
    if op == "拟合":
        from morpheion_core import json_io as json

        mapping, result = motion.fit(track, motion.load(a.目标), p)
        raw = json.dumps(mapping, ensure_ascii=False, allow_nan=False).encode()
        require(len(raw) <= 2_000_000, "映射超出参数文件上限")
        with a.另存.open("xb") as f:
            f.write(raw)
        return dict(**result, 另存=str(a.另存))
    if op == "复查":
        return motion.audit(track, p, a.中心, a.股骨长, detail)
    new = motion.deform(track, p, hip.read(a.映射), a.体量, a.展褶)
    result = dict(
        原始=motion.audit(track, p, a.中心, detail=detail),
        试修=motion.audit(new, p, a.中心, detail=detail),
    )
    if a.另存:
        require(not any(x["缺测数"] for x in result.values()), "截面缺测，无法另存试修")
        import numpy as np

        with a.另存.open("xb") as f:
            np.savez(f, **new)
        result["另存"] = str(a.另存)
    return result


def capture(a):
    import tempfile, os, subprocess, shutil
    from storage import sha
    from .figure_guide.motion import load, topology

    scene = a.场景.resolve(strict=True)
    require(
        scene.suffix == ".blend" and not a.另存.exists(), "需要 .blend 和全新输出路径"
    )
    before = sha(scene)
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "motion.npz"
        r = subprocess.run(
            [
                os.environ.get("BLENDER", "blender"),
                "-b",
                "--factory-startup",
                "--disable-autoexec",
                str(scene),
                "-t",
                "8",
                "--python-exit-code",
                "1",
                "-P",
                str(Path(__file__).with_name("hip_capture.py")),
                "--",
                str(a.配方.resolve(strict=True)),
                str(dest),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        require(not r.returncode, r.stdout.decode(errors="replace")[-1000:])
        data = load(dest)
        require(before == str(data["model"]) == sha(scene), "采样期间场景变化")
        with a.另存.open("xb") as out, dest.open("rb") as src:
            shutil.copyfileobj(src, out)
        return dict(
            点数=len(data["ids"]),
            样本=len(data["t"]),
            模型=before,
            拓扑=topology(data),
            另存=str(a.另存),
        )
