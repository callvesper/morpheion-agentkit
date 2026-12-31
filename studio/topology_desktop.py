"""Exercise the distributed topology panel in the isolated test viewport."""

from morpheion_core import json_io as json
import bpy
from mathutils import Euler
from topology_accept import grid
from plugin_test import array_selection


def trial(send, shot, installed):
    c = bpy.context
    send("key", "Escape")
    yield 0.45
    c.preferences.view.language = "zh_HANS"
    c.preferences.view.use_translate_interface = True
    for ob in c.scene.objects:
        ob.hide_set(True)
    c.scene.unit_settings.scale_length = 0.001
    area = next(a for a in c.screen.areas if a.type == "VIEW_3D")
    sp = area.spaces.active
    view = sp.region_3d
    sp.overlay.show_overlays = False
    sp.shading.color_type = "SINGLE"
    sp.shading.single_color = (0.36, 0.40, 0.48)
    sp.shading.studio_light = "paint.sl"
    view.view_perspective = "ORTHO"
    view.view_location = (0.0, 0.0, 0.0)
    view.view_rotation = Euler((0.41, 0.1, -0.16)).to_quaternion()
    view.view_distance = 14
    with installed() as kit:
        panel = kit.topology_panel
        group = kit.adaptive_panel.workbench.create(c, grid())
        obj = group.parts["弧片"]
        obj.select_set(True)
        c.view_layer.objects.active = obj
        c.view_layer.update()
        sp.show_region_ui = True
        yield 0.78
        ui = next(r for r in area.regions if r.type == "UI")
        ui.active_panel_category = "布线"
        s = c.window_manager.morpheion_agentkit_topology
        s.mode = "细分"
        s.index = 84
        s.radius = 3.4
        s.angle = 23
        s.protect = "84"
        s.kind = "FACET"
        yield 0.93
        send("mousemove", 200, 734)
        assert ui.active_panel_category == "布线"
        stamp = panel.fingerprint(obj.data)
        flags = array_selection(obj)

        def click(x, y):
            send("mousemove", x, y)
            yield 0.2
            send("click", 1)
            yield 0.36
            send("mousemove", 196, 804)
            yield 0.45

        yield from click(1100, 309)
        assert panel._preview
        state = panel.checked(c)
        old_name = obj.name
        assert state["new"].n == 319
        for x, layer, title in [(1100, "OLD", "原线"), (1220, "NEW", "新线")]:
            yield from click(x, 335)
            assert s.layer == layer and panel.checked(c) == state
            shot(title)
        yield from click(1150, 454)
        assert json.loads(c.window_manager.clipboard) == [state["op"]]
        assert panel.fingerprint(obj.data) == stamp and array_selection(obj) == flags
        # The test constructed the source through Python, before the first real user edit.
        bpy.ops.ed.undo_push(message="布线原试片")
        yield 0.35
        yield from click(1160, 481)
        yield 0.45
        assert not panel._preview
        copies = [o for o in c.scene.objects if o.name.startswith(old_name + " · 布线")]
        assert len(copies) == 1 and len(copies[0].data.vertices) == 319
        assert panel.fingerprint(obj.data) == stamp and array_selection(obj) == flags
        view.view_location = (10.7, 0.0, 0.0)
        view.view_distance = 34
        sp.overlay.show_overlays = True
        sp.overlay.show_floor = False
        sp.overlay.show_axis_x = False
        sp.overlay.show_axis_y = False
        sp.overlay.show_wireframes = True
        sp.overlay.wireframe_threshold = 1.0
        area.tag_redraw()
        yield 0.85
        shot("副本")
        send("mousemove", 365, 462)
        send("key", "ctrl+z")
        yield 1.22
        assert not any(o.name.startswith(old_name + " · 布线") for o in c.scene.objects)
        obj = c.scene.objects[old_name]
        assert panel.fingerprint(obj.data) == stamp and array_selection(obj) == flags
        shot("撤回")

        # Reuse the source after a real Ctrl-Z, then constrain a second preview.
        c.view_layer.objects.active = obj
        obj.select_set(True)
        s = c.window_manager.morpheion_agentkit_topology
        s.mode = "局部环切"
        s.edge = "84,85"
        s.forward = 5
        s.backward = 2
        s.fraction = 0.375
        s.barrier = "123,124"
        s.keep_ring = True
        s.angle = 8.0
        view.view_location = (0.0, 0.0, 0.0)
        view.view_distance = 14
        sp.overlay.show_overlays = False
        area.tag_redraw()
        yield 0.85
        yield from click(1100, 361)
        state = panel.checked(c)
        route = state["row"]["线路"][0]
        assert route["两侧"][0]["停止"] == "止边"
        assert route["连边数"] == 8 and state["new"].n == 178
        assert panel.fingerprint(obj.data) == stamp and array_selection(obj) == flags
        shot("局部环切")
        s.fraction = 0.5
        yield 0.30
        assert not panel._preview
