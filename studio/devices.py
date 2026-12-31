from morpheion_agentkit.core import check

def devices(scene):
    import bpy

    pref = bpy.context.preferences.addons["cycles"].preferences
    pref.compute_device_type = "CUDA"
    pref.refresh_devices()
    for device in pref.devices:
        device.use = device.type == "CPU" or (device.type == "CUDA" and "RTX 3060" in device.name)
    active = [(d.type, d.name) for d in pref.devices if d.use]
    check(
        scene.cycles.device == "GPU"
        and scene.render.engine == "CYCLES"
        and {a for a, b in active} == {"CUDA", "CPU"}
        and any("RTX 3060" in b and a == "CUDA" for a, b in active),
        "未启用 RTX 3060 CUDA 和 CPU 混合渲染，停止",
    )
    return active
