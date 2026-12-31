"""Select real Cycles devices for each pass. Never retry a failed render on another device."""

from morpheion_core.core import check


HYBRID_ERROR = (
    "未能启用 CUDA 与 CPU 混合渲染，已停止。几何快渲可用 --quick。"
    "在允许纯 CPU 出图的环境中可显式使用 --render --device cpu。"
)


def devices(scene, policy="hybrid"):
    import bpy

    check(policy in ("hybrid", "cpu"), "渲染设备选 hybrid 或 cpu")
    check(scene.render.engine == "CYCLES", "需要 Cycles 渲染引擎")
    pref = bpy.context.preferences.addons["cycles"].preferences
    hybrid = policy == "hybrid"
    error = HYBRID_ERROR if hybrid else "未能启用 Cycles CPU，已停止。几何快渲可用 --quick。"
    # Blender's saved preferences can contain disconnected hardware. Query
    # only this backend; in particular a CPU job should never probe CUDA.
    try:
        if hybrid:
            pref.compute_device_type = "CUDA"
        online = pref.get_devices_for_type("CUDA" if hybrid else "CPU")
    except (TypeError, ValueError, RuntimeError) as exc:
        raise ValueError(error) from exc

    chosen = [d for d in online if d.type == "CPU"]
    if hybrid:
        cards = [d for d in online if d.type == "CUDA"]
        preferred = [d for d in cards if "RTX 3060" in d.name]
        chosen.extend(preferred or cards)
    required = {"CPU", "CUDA"} if hybrid else {"CPU"}
    check({d.type for d in chosen} == required, error)
    selected = {(d.type, d.id) for d in chosen}
    for device in pref.devices:
        device.use = (device.type, device.id) in selected

    target = "GPU" if hybrid else "CPU"
    scene.cycles.device = target
    active = [(d.type, d.name) for d in pref.devices if d.use]
    check(scene.cycles.device == target and {kind for kind, _ in active} == required
          and (not hybrid or pref.compute_device_type == "CUDA"), error)
    return active
