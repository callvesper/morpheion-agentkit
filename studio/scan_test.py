"""Regression at the CLI entry, plus a cold load of the actual add-on zip."""

import os, subprocess, tempfile
from morpheion_core import json_io as json
from pathlib import Path
import numpy as np
from morpheion_core.body_scan import mesh_reader, analyze, chain, compare, component, side
from scan_cli import sample
from addon_reference import verified, archive


def run():
    v, f = sample()
    read = mesh_reader(v, f)
    r = analyze(read, dict(锚高=[80, 50, 20]))
    assert r["状态统计"] == {"闭环": 121}
    assert abs(r["比例"]["腰宽/臀宽"] - 0.4) < 0.001
    assert read(50)["面积"] > 190 and read(50)["围"] > 48
    split = r["侧线分解"]["腰至臀"]
    assert abs(split["增厚"] - r["标点"]["臀厚"]["厚"] + r["标点"]["腰薄"]["厚"]) < 1e-7
    assert "中轴曲率" in r["逐站"][50]
    assert "前曲率" not in side([read(50), read(101), read(110)])[1]
    assert (
        compare(r, analyze(mesh_reader(v * 3, f), dict(锚高=[240, 150, 60])))[
            "最大侧差"
        ]
        < 1e-6
    )
    assert (
        abs(
            chain(dict(肩=[0, 0, 0], 肘=[0, 3, 4], 腕=[5, 3, 4]))["臂"]["关节位置"]
            - 0.5
        )
        < 1e-9
    )

    def pair(shift):
        return mesh_reader(np.vstack([v, v * 0.7 + shift]), np.vstack([f, f + len(v)]))(
            50
        )

    assert pair([60, 0, 0])["分量"] == 2 and pair([60, 0, 0])["宽"] == 16
    assert pair([0, 0, 0])["状态"] == "多层" and "宽" not in pair([0, 0, 0])
    assert read(-1)["状态"] == "缺测"
    assert "围" not in mesh_reader(v, f[(f % 40 != 0).all(1)])(50.5)
    line = np.array([[-1, -1], [1, 1], [-1, 1], [1, -1], [-1, -1]])
    assert component(np.stack([line[:-1], line[1:]], axis=1), 0)["状态"] == "自交"
    assert not analyze(read, dict(锚高=[60, 50, 40]))["比例"]
    verified()
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        np.savez(d / "mesh.npz", v=v, f=f)
        (d / "ref.json").write_text(json.dumps(r))
        env = dict(
            os.environ,
            BLENDER_USER_CONFIG=str(d / "config"),
            BLENDER_USER_SCRIPTS=str(d / "scripts"),
        )
        cmd = [
            os.environ["BLENDER"],
            "-b",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "-P",
            str(Path(__file__).with_name("scan_blender_test.py")),
            "--",
            str(archive()),
            str(d),
        ]
        p = subprocess.run(cmd, env=env, text=True, capture_output=True)
        if p.returncode or "SCAN_ZIP_OK" not in p.stdout:
            raise RuntimeError((p.stdout + p.stderr)[-1500:])
    return dict(
        站数=121,
        分离=True,
        多层拒测=True,
        缺测断开=True,
        开链无围=True,
        自交识别=True,
        等比对标=True,
        插件回装=True,
    )
