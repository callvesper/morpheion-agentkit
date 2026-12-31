"""One self-contained, silent H.264 track. Check all presentation times and decode every frame."""

import json
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path

from burst_archive import FRAMES, MOVIE, SHOT, plain, read, sequence, write
from morpheion_agentkit.core import check
from storage import canonical, digest, sha

NAME = "burst.mp4"
PAGE = "playback.html"
STATUS = "burst.json"
TEMPLATE = Path(__file__).with_name(PAGE)


def invoke(cmd, *, cwd=None):
    result = subprocess.run(
        cmd, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=14400
    )
    check(result.returncode == 0 and not result.stderr.strip(), cmd[0] + " 未通过 " + result.stderr[-850:])
    return result.stdout


def encode(root, path, proof):
    num, den = proof["帧率"]
    # Use a fixed relative pattern even when the parent directory contains a percent sign.
    invoke(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-v",
            "error",
            "-xerror",
            "-n",
            "-f",
            "image2",
            "-framerate",
            f"{num}/{den}",
            "-start_number",
            "1",
            "-start_number_range",
            "1",
            "-threads",
            "2",
            "-i",
            FRAMES + "/%06d/" + SHOT,
            "-map",
            "0:v:0",
            "-map_chapters",
            "-1",
            "-map_metadata",
            "-1",
            "-an",
            "-sn",
            "-dn",
            "-vf",
            "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setsar=1",
            "-colorspace",
            "bt709",
            "-color_primaries",
            "bt709",
            "-color_trc",
            "iec61966-2-1",
            "-color_range",
            "tv",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "15",
            "-threads",
            "4",
            "-g",
            str(max(1, min(120, round(num / den)))),
            "-frames:v",
            str(proof["取景数"]),
            "-fps_mode",
            "passthrough",
            "-movie_timescale",
            str(num),
            "-video_track_timescale",
            str(num),
            "-movflags",
            "+faststart",
            "-f",
            "mp4",
            str(path.absolute()),
        ],
        cwd=root,
    )


def timing(streams, frames, proof):
    check(len(streams) == 1, "成片仅限一条静音视频轨")
    s = streams[0]
    count = proof["取景数"]
    rate = Fraction(*proof["帧率"])
    check(
        s["codec_type"] == "video"
        and s["codec_name"] == "h264"
        and s["pix_fmt"] == "yuv420p"
        and [s["width"], s["height"]] == proof["尺寸"]
        and Fraction(s["avg_frame_rate"]) == rate
        and s["start_pts"] == 0
        and int(s["nb_frames"]) == count == len(frames),
        "成片尺寸、编码、起点、帧率或总帧数不同",
    )
    base = Fraction(s["time_base"])
    check(
        s["duration_ts"] * base == count / rate
        and all(f["pts"] * base == i / rate for i, f in enumerate(frames)),
        "时间戳不连续或片长不符",
    )
    return float(count / rate)


def verify(path, proof):
    check(plain(path).is_file(), "缺少成片")
    meta = json.loads(
        invoke(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-f",
                "mov",
                "-of",
                "json",
                "-show_entries",
                "stream=codec_type,codec_name,pix_fmt,width,height,avg_frame_rate,time_base,start_pts,duration_ts,nb_frames:frame=pts",
                str(path.absolute()),
            ]
        )
    )
    length = timing(meta["streams"], meta["frames"], proof)
    decoded = invoke(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-protocol_whitelist",
            "file",
            "-f",
            "mov",
            "-threads",
            "3",
            "-i",
            str(path.absolute()),
            "-map",
            "0:v:0",
            "-an",
            "-sn",
            "-dn",
            "-fps_mode",
            "passthrough",
            "-c:v",
            "rawvideo",
            "-threads",
            "1",
            "-f",
            "framemd5",
            "-",
        ]
    )
    values = [line.split(",") for line in decoded.splitlines() if line and not line.startswith("#")]
    w, h = proof["尺寸"]
    check(
        len(values) == proof["取景数"]
        and all(
            len(r) == 6
            and int(r[0]) == 0
            and int(r[2]) == i
            and int(r[4]) == w * h * 3 // 2
            and len(r[5].strip()) == 32
            for i, r in enumerate(values)
        ),
        "解码中有缺帧、乱序或画幅变化",
    )
    return dict(
        pixel_provenance="FITTED",
        sha256=sha(path),
        片长秒=length,
        音轨=0,
        解码帧数=len(values),
        解码摘要=digest([r[-1].strip() for r in values]),
        实拍=proof,
    )


def traces(cloud, factor):
    """Show the peak sample of each bin when a precise line would exceed the display budget."""
    import numpy as np

    def path(values):
        bins = max(1, (len(values) + 511) // 512)
        line = []
        for k in range(0, len(values), bins):
            j = k + int(np.argmax(values[k : k + bins]))
            line.append([j + 1, round(float(values[j]), 6)])
        return line

    paths = []
    data = np.asarray(cloud, dtype=np.float64)
    for p in range(data.shape[1]):
        steps = np.diff(data[:, p, :], axis=0) * factor
        speed = np.linalg.norm(steps, axis=1)
        changes = np.linalg.norm(np.diff(steps, axis=0) * factor, axis=1)
        paths.append([path(speed), path(changes)])
    return paths


def plots(root, proof, doc):
    if not doc["观察点"]:
        return []
    samples = [read(root / FRAMES / f"{i:06}" / "capture.json")["连拍"] for i in range(1, proof["取景数"] + 1)]
    check(digest(samples) == proof["形体时序"], "轨迹数据变化")
    return traces([r["点位mm"] for r in samples], doc["时段"][2])


def render(meta, record, curves=()):
    info = dict(
        表=meta["连拍"],
        轨迹=curves,
        帧率=record["实拍"]["帧率"],
        尺寸=record["实拍"]["尺寸"],
        总数=record["实拍"]["取景数"],
        观察=record["实拍"]["观察"],
        视频=record["sha256"],
        来源=record["实拍"]["来源"],
    )
    data = canonical(info).replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    src = TEMPLATE.read_text(encoding="utf8")
    check(src.count("@@DATA@@") == 1, "回看模板有误")
    return src.replace("@@DATA@@", data).encode("utf8")


def movie(root, meta, proof, *, create=False):
    folder = plain(root / MOVIE)
    curves = plots(root, proof, meta["连拍"])
    if create and not folder.exists():
        with tempfile.TemporaryDirectory(dir=root.parent) as temp:
            out = Path(temp) / MOVIE
            out.mkdir()
            encode(root, out / NAME, proof)
            record = verify(out / NAME, proof)
            check(sequence(root) == (proof, meta), "编码中帧段或来源变化")
            page = out / PAGE
            page.write_bytes(render(meta, record, curves))
            record["回看"] = sha(page)
            write(out / STATUS, record)
            check(not folder.exists() and not folder.is_symlink(), "保留已有成片目录")
            out.rename(folder)
    check(
        folder.is_dir() and {p.name for p in folder.iterdir()} == {NAME, PAGE, STATUS},
        "缺少成片、来源或回看页",
    )
    note = read(folder / STATUS)
    path = plain(folder / NAME)
    page = plain(folder / PAGE)
    check(
        note["实拍"] == proof
        and sha(path) == note["sha256"]
        and page.read_bytes() == render(meta, note, curves),
        "成片、逐帧或回看页有改动",
    )
    check(dict(verify(path, proof), 回看=sha(page)) == note, "实际解码和记录不一致")
    return note
