"""Provenance for paired CPU previews. No automatic visual or surface verdict."""
import hashlib
import json
import math
from pathlib import Path
import struct

from morpheion_core import json_io


def inputs(argv, proof):
    """Preserve command order (candidate, reference), not display order."""
    if argv[:2] != ["views", "--quick"] or len(argv) < 5 or argv.count("--reference") != 1:
        return []
    pos = argv.index("--reference")
    if not 3 <= pos < len(argv) - 1:
        return []
    return [proof(argv[2]), proof(argv[pos + 1])]


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _direction(angle):
    # Viewing axis from quickview.basis, with the CLI's object yaw convention.
    yaw, pitch = map(math.radians, angle)
    return tuple(round(n, 10) for n in (-math.sin(yaw) * math.cos(pitch),
                                         -math.cos(yaw) * math.cos(pitch), math.sin(pitch)))


def _camera(report):
    camera, settings = report["camera"], report["settings"]
    center, span = camera["center_mm"], camera["height_mm"]
    angles, size = settings["angles"], settings["size"]
    return (len(center) == 3 and all(map(_finite, center)) and _finite(span) and span > 0
            and type(settings["gray"]) is bool and len(size) == 2
            and all(type(n) is int and 64 <= n <= 2048 for n in size)
            and 1 <= len(angles) <= 8 and len(angles) == len(report["frames"])
            and all(len(a) == 2 and all(_finite(n) and abs(n) <= 360 for n in a) for a in angles))


def _pair(argv, data, sources, proof):
    current, reference = sources
    if current["sha256"] == reference["sha256"]:
        return ["distinct_model_versions"], []
    path = Path(data["preview_report"])
    if path != Path(data["output_dir"]) / "result.json" or path.is_symlink():
        return ["preview_report_path"], []
    record = proof(str(path))
    if record["sha256"] != data.get("preview_report_sha256") or path.stat().st_size > 65536:
        return ["preview_report_sha256"], []
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != record["sha256"]:
        return ["preview_report_sha256"], []
    report = json.loads(raw)
    if (report["layout"] != "reference_left_current_right" or report["pixel_provenance"] != "FITTED"
            or any(row["renderer"] != "cpu_raster" or row["preview_only"] is not True
                   or row["acceptance"] != 0 for row in (data, report))):
        return ["paired_preview"], []
    if (data["model_sha256"] != current["sha256"] or data["cold_processes"] != 2
            or [s["model_sha256"] for s in report["sources"]] != [reference["sha256"], current["sha256"]]
            or any(s["cold_open"] is not True or s["autoexec_blocked"] is not False for s in report["sources"])):
        return ["paired_cold_inputs"], []
    if not _camera(report) or report["settings"]["gray"] != ("--gray" in argv):
        return ["shared_camera"], []
    angles = report["settings"]["angles"]
    if len(data["images"]) != len(angles):
        return ["paired_images"], []
    gaps, artifacts = [], [record]
    if len(set(map(_direction, angles))) < 2:
        gaps.append("multiple_directions")
    if data["clipped"] is not False or report["clipped"] is not False:
        gaps.append("unclipped_views")
    width, height = report["settings"]["size"]
    for idx, (frame, image, angle) in enumerate(zip(report["frames"], data["images"], angles, strict=True)):
        expected = path.with_name(f"view-{idx+1:02d}.png")
        if (Path(image) != expected or frame["file"] != expected.name or expected.is_symlink()
                or frame["angles"] != angle):
            return [f"frames.{idx}.paired_view"], []
        stats = frame["measurements"]
        if (len(stats) != 2 or any(row["clipped"] is not False or type(row["foreground_pixels"]) is not int
                                  or not 0 < row["foreground_pixels"] <= width * height for row in stats)):
            gaps.append(f"frames.{idx}.coverage")
        png = proof(image)
        if png["sha256"] != frame["sha256"]:
            return [f"frames.{idx}.sha256"], []
        with expected.open("rb") as stream:
            if stream.read(24) != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + struct.pack(">II", width * 2, height):
                return [f"frames.{idx}.size"], []
        artifacts.append(png)
    return gaps, artifacts


def assess(argv, data, sources, proof):
    """Return evidence gaps and the sidecar + paired PNG proofs for later review."""
    if argv[:2] != ["views", "--quick"] or "--reference" not in argv or len(sources) != 2:
        return ["reference_and_candidate"], []
    try:
        return _pair(argv, json_io.external(data), sources, proof)
    except (KeyError, TypeError, ValueError, OSError, OverflowError):
        return ["readable_preview_artifacts"], []
