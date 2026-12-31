"""Portable recipe, trial, replay and diagnostics for two weighted rotations."""
from pathlib import Path
import hashlib
import os
import tempfile

import numpy as np

from morpheion_agentkit.core import check
from morpheion_agentkit.coupled_case import material, run, strip
from station import read_recipe
from storage import atomic, canonical, sha


def fingerprint(spec, data):
    h = hashlib.sha256(canonical({k: v for k, v in spec.items() if k != "数据"}).encode())
    for key, v in sorted(data.items()):
        check(np.asarray(v).dtype.kind in 'fiub', "输入需要数值或布尔数组")
        h.update(canonical([key, list(v.shape), v.dtype.str]).encode())
        h.update(memoryview(np.ascontiguousarray(v)).cast('B'))
    return h.hexdigest()


def flag(args, name):
    if name not in args:
        return False
    args.remove(name)
    return True


def option(args, name):
    if name not in args:
        return None
    i = args.index(name)
    check(i + 1 < len(args) and not args[i + 1].startswith('--'), "选项缺少路径 " + name)
    args.pop(i)
    return Path(args.pop(i))


def load(path):
    before = sha(path)
    with np.load(path, allow_pickle=False) as archive:
        check(len(archive.files) == len(set(archive.files)), "输入键重复")
        result = {k: archive[k] for k in archive.files}
    check(before == sha(path), "读取时输入已变化")
    return result


def command(args, detail=False):
    args = list(args)
    destination = option(args, "--输出")
    replay = option(args, "--重放")
    envelope = option(args, "--包络")
    sparse = flag(args, "--稀疏")
    measure = flag(args, "--量尺")
    check(not (measure and replay), "量测和重放请分别执行")
    if destination:
        check(not destination.exists() and not destination.is_symlink(), "输出需新目录")
    example = args == ["--示例"]
    if example:
        spec, data = strip()
    else:
        check(len(args) == 1 and not args[0].startswith("--"), "需要一个双轴配方路径或示例")
        source = Path(args[0])
        spec = read_recipe(args[0])
        check(type(spec) is dict and type(spec.get("数据")) is str, "未给出双轴网格与姿势数据")
        data = load(source.parent / spec["数据"])
    identity = fingerprint(spec, data)
    fixed = None
    if replay:
        saved = load(replay)
        check(set(saved) == {"fields", "source"} and saved["source"].shape == () and
              saved["source"].item() == identity, "权重与原配方、姿势或网格不对应")
        fixed = saved["fields"]
    elif measure:
        fixed = np.zeros(material(spec, data).shape)
    values, results = run(spec, data, backend="scipy" if sparse else "numpy", replay=fixed)
    results["source"] = identity
    results["mode"] = "measure" if measure else "replay" if replay else "solve"
    if envelope:
        from morpheion_agentkit.coupled_cover import screen
        control = read_recipe(str(envelope))
        check(type(control) is dict, "区间核查需要 JSON 参数文件")
        extra = {}
        if "附加位移" in control:
            check(type(control["附加位移"]) is str and control["附加位移"], "需要附加位移数据路径")
            extra = load(envelope.parent / control["附加位移"])
        result = screen(material(spec, data), values, data, control, extra, results["settings"]["upper"])
        result["input"] = fingerprint(control, extra)
        results["envelope"] = result
        results["sample_state"] = results["state"]
        if results["state"] == "measured" and result["state"] != "bounded":
            results["state"] = result["state"]
    if destination:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=destination.parent) as name:
            target = Path(name) / 'result'
            target.mkdir()
            if example:
                np.savez_compressed(target / 'input.npz', **data)
                atomic(target / 'recipe.json', dict(spec, 数据="input.npz"))
            if not measure:
                np.savez_compressed(target / 'weights.npz', fields=values, source=identity)
                results["weights_sha256"] = sha(target / 'weights.npz')
            atomic(target / 'result.json', results)
            check(not destination.exists() and not destination.is_symlink(), "输出目录已占用")
            os.rename(target, destination)
        results['directory'] = str(destination)
    if not detail:
        for key in ("solve", "observations", "attribution", "settings"):
            results.pop(key)
    passed = measure or results['state'] == 'measured'
    if envelope:
        passed = results["state"] == "measured" and results["envelope"]["state"] == "bounded"
    return results, 0 if passed else 2
