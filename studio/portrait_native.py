"""Private Blender entry for fitted portraits. Input is passive geometry only."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import sys

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
import numpy as np


def require(ok, why):
    if not ok:
        raise ValueError(why)


def xyz(values):
    # Wrap uses metres, Y up, +Z forward. Rotate 90 degrees around X
    # without reflection and keep both winding and physical units.
    a = np.asarray(values, dtype=np.float64)
    require(a.ndim == 2 and a.shape[1] == 3 and len(a) and np.max(abs(a)) < 20, "Invalid fitted positions")
    return (a[:, [0, 2, 1]] * [1, -1, 1]).astype(np.float32)


def array(items, field, width, dtype=np.float32):
    values = np.empty(len(items)*width, dtype)
    items.foreach_get(field, values)
    return values.reshape(-1, width)


def color_data(part):
    colors = np.asarray(part["c"], float)
    require(colors.shape == (len(part["v"]), 3) and np.isfinite(colors).all(), "Invalid vertex pigments")
    c = np.clip(colors, 0., 1.)
    linear = np.where(c <= .04045, c / 12.92, ((c+.055)/1.055)**2.4)
    return np.column_stack([linear, np.ones(len(linear))]).astype(np.float32)


def material(obj, part):
    mesh = obj.data
    layer = mesh.color_attributes.new(name="Pigment", domain="POINT", type="FLOAT_COLOR")
    layer.data.foreach_set("color", color_data(part).ravel())
    mat = bpy.data.materials.new("Portrait " + part["name"])
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    color = nodes.new("ShaderNodeVertexColor")
    color.layer_name = "Pigment"
    color.location = (-450, 230)
    shader = next(node for node in nodes if node.type == "BSDF_PRINCIPLED")
    mat.node_tree.links.new(color.outputs["Color"], shader.inputs["Base Color"])
    shader.inputs["Roughness"].default_value = .28 if part["group"] in ("white", "iris", "glint") else .67
    mat.diffuse_color = tuple(np.mean(color_data(part), axis=0))
    mesh.materials.append(mat)


def uv_check(mesh):
    """Sweep UV boxes then test the six triangle edge normals. Touching edges are allowed."""
    mesh.calc_loop_triangles()
    uv = array(mesh.uv_layers.active.data, "uv", 2)
    require(len(uv) == len(mesh.loops) and np.isfinite(uv).all(), "Missing UV coordinates")
    tri = uv[array(mesh.loop_triangles, "loops", 3, np.int32)].astype(float)
    a, b, c = tri.transpose(1, 0, 2)
    area = (b[:, 0]-a[:, 0])*(c[:, 1]-a[:, 1]) - (b[:, 1]-a[:, 1])*(c[:, 0]-a[:, 0])
    flat = np.flatnonzero(abs(area) < 1e-12)
    lo, hi = tri.min(axis=1), tri.max(axis=1)
    order = np.argsort(lo[:, 0])
    lo, hi = lo[order], hi[order]
    ends = np.searchsorted(lo[:, 0], hi[:, 0])
    conflicts = set(int(i) for i in flat)
    overlaps = 0
    for start in range(0, len(tri), 256):
        left, right = [], []
        for i in range(start, min(start+256, len(tri))):
            j = ends[i]
            hits = np.flatnonzero((lo[i+1:j, 1] < hi[i, 1]) & (hi[i+1:j, 1] > lo[i, 1]))
            left.extend([i]*len(hits))
            right.extend(i+1+hits)
        if not left:
            continue
        x, y = tri[order[left]], tri[order[right]]
        active = np.ones(len(x), bool)
        for both in (x, y):
            for k in range(3):
                edge = both[:, k]-both[:, k-1]
                normal = np.column_stack((-edge[:, 1], edge[:, 0]))
                p, q = (np.einsum("ijk,ik->ij", points, normal) for points in (x, y))
                active &= np.minimum(p.max(1), q.max(1)) - np.maximum(p.min(1), q.min(1)) > 1e-12
        overlaps += int(active.sum())
        conflicts.update(order[left][active])
        conflicts.update(order[right][active])
    faces = sorted({mesh.loop_triangles[int(i)].polygon_index for i in conflicts})
    return uv, dict(collapsed_triangles=len(flat), overlap_pairs=overlaps,
                    outside_corners=int(((uv < -1e-5) | (uv > 1.00001)).any(1).sum())), faces


def separate_uv(mesh):
    """Reserve a strip only for conflicting projected faces, without changing XYZ or point order."""
    uv, _, faces = uv_check(mesh)
    if not faces:
        return 0
    n = max(8, int(np.ceil(np.sqrt(max(len(mesh.polygons), len(faces)*3)))))
    strip = (1 + (len(faces)-1)//n)/n
    uv *= 1-strip
    uv[:, 0] += strip*.5
    for i, index in enumerate(faces):
        face = mesh.polygons[index]
        row, col = divmod(i, n)
        # Keep local edge proportions. Bent quads can fold under projection;
        # a convex patch also remains valid if Blender flips the diagonal.
        corners = np.array([mesh.vertices[v].co[:] for v in face.vertices])
        segment = np.linalg.norm(corners-np.roll(corners, -1, axis=0), axis=1)
        if len(corners) == 3:
            a, b, c = segment
            x = (a*a+c*c-b*b)/(2*a) if a else 0.
            y = np.sqrt(max(0., c*c-x*x))
            local = np.array([[0., 0.], [a, 0.], [x, y]])
        else:
            width, height = .5*(segment[:2]+segment[2:])
            local = np.array([[0., 0.], [width, 0.], [width, height], [0., height]])
        size = np.ptp(local, axis=0)
        require(size.min() > 0, "Degenerate face has no valid UV patch")
        local = (local-local.min(axis=0)-size*.5) / size.max() * .9
        uv[list(face.loop_indices)] = (local + [col+.5, n-row-.5])/n
    mesh.uv_layers.active.data.foreach_set("uv", uv.ravel())
    return len(faces)


def unwrap(ob, part):
    mesh = ob.data
    if part.get("uv") is not None:
        uv = np.asarray(part["uv"], dtype=np.float32)
        require(uv.shape == (len(mesh.vertices), 2) and np.isfinite(uv).all(), "Invalid iris UV")
        indices = array(mesh.loops, "vertex_index", 1, np.int32).ravel()
        mesh.uv_layers.new(name="Iris UV").data.foreach_set("uv", uv[indices].ravel())
        ob["uv_source"] = "native"
    else:
        # The original mesh only supplies iris UVs. Unwrap each remaining
        # editable object in its own tile; no GLB seam duplication.
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(angle_limit=np.pi/3, island_margin=.002)
        bpy.ops.object.mode_set(mode="OBJECT")
        ob.select_set(False)
        ob["uv_source"] = "smart_project"
        ob["uv_split_faces"] = separate_uv(mesh)


def part_object(part, master):
    name = part["name"]
    points = xyz(part["v"])
    faces = part["f"]
    require(faces and all(len(f) in (3, 4) and len(f) == len(set(f)) and
                          all(type(i) is int and 0 <= i < len(points) for i in f) for f in faces),
            "Invalid point or face in " + name)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points.tolist(), [], faces)
    mesh.update()
    require(not mesh.validate() and len(mesh.polygons) == len(faces), "Invalid topology in " + name)
    mesh.polygons.foreach_set("use_smooth", np.ones(len(faces), bool))
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    require(obj.name == name, "Invalid or duplicate object name")
    obj["portrait_group"] = part["group"]
    material(obj, part)
    unwrap(obj, part)
    if part.get("regions"):
        regions = part["regions"]
        require(len(regions) == len(faces), "Region count mismatch")
        labels = sorted(set(regions))
        obj["region_names"] = json.dumps(labels)
        indices = np.asarray([labels.index(x) for x in regions], np.int32)
        mesh.attributes.new("Region", "INT", "FACE").data.foreach_set("value", indices)
    if part.get("shapes"):
        obj.shape_key_add(name="Basis", from_mix=False)
        for label, values in part["shapes"].items():
            q = xyz(values)
            require(len(q) == len(points), "Expression topology differs: " + label)
            key = obj.shape_key_add(name=label, from_mix=False)
            require(key.name == label, "Invalid or duplicate shape key")
            key.data.foreach_set("co", q.ravel())
            if master is not None:
                # A non-scripted single-property driver synchronises the
                # separate eye, lash and oral parts with the skin sliders.
                source = master.data.shape_keys
                driver = key.driver_add("value").driver
                driver.type = "AVERAGE"
                variable = driver.variables.new()
                variable.type = "SINGLE_PROP"
                target = variable.targets[0]
                target.id_type = "KEY"
                target.id = source
                target.data_path = source.key_blocks[label].path_from_id("value")
    return obj


def bind_rig(objects, data):
    joints = data["joints"]
    points = xyz([j["position"] for j in joints])
    require(len(joints) <= 512 and len({j["name"] for j in joints}) == len(joints), "Invalid body skeleton")
    arm = bpy.data.armatures.new("Standing")
    rig = bpy.data.objects.new("Standing", arm)
    bpy.context.scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bones = []
    for i, j in enumerate(joints):
        parent = j["parent"]
        require(type(parent) is int and -1 <= parent < i, "Invalid joint parent")
        bone = arm.edit_bones.new(j["name"])
        require(bone.name == j["name"], "Invalid joint name")
        bone.head = points[i]
        if parent >= 0:
            bone.parent = bones[parent]
        child = next((k for k, item in enumerate(joints) if item["parent"] == i), None)
        direction = Vector(points[child]-points[i]) if child is not None else Vector(points[i]-points[parent])*.4
        bone.tail = bone.head + (direction if direction.length > .0005 else Vector((0, 0, .01)))
        bones.append(bone)
    bpy.ops.object.mode_set(mode="OBJECT")
    rig.select_set(False)
    arm.display_type = "STICK"
    head = next(i for i, j in enumerate(joints) if j["name"] == "Head")
    for index, obj in enumerate(objects):
        mod = obj.modifiers.new("Standing", "ARMATURE")
        mod.object = rig
        weights = data["weights"] if index == 0 else [[(head, 1.)]]*len(obj.data.vertices)
        require(len(weights) == len(obj.data.vertices), "Incompatible skin weights")
        groups = {}
        for v, entries in enumerate(weights):
            require(len({k for k, w in entries}) == len(entries)
                    and abs(sum(w for _, w in entries)-1) < 1e-5, "Invalid skin weight sum")
            for k, w in entries:
                require(type(k) is int and 0 <= k < len(joints) and 0 <= w <= 1.00001, "Invalid skin influence")
                if k not in groups:
                    groups[k] = obj.vertex_groups.new(name=joints[k]["name"])
                groups[k].add([v], float(w), "REPLACE")


def credits(data):
    attr = data.get("attribution", {})
    return "\n".join([
        "Face Lab by toyxyz, Anime Character AI Guide",
        "https://github.com/toyxyz/Anime-Character-AI-Guide/tree/a235c57/Face_Lab",
        "CC BY 4.0 https://creativecommons.org/licenses/by/4.0/",
        str(attr.get("changes", "Fitted meshes based on Face Lab.")),
        "Morpheion converted axes, generated missing UVs and linked native materials and expression sliders.",
        "The fitted body uses its supplied skin weights where available.",
    ])


def create(data):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.
    notice = bpy.data.texts.new("CREDITS.txt")
    notice.use_fake_user = True
    notice.write(credits(data))
    scene["attribution"] = "Face Lab by toyxyz (CC BY 4.0), see CREDITS.txt"
    objects = []
    for part in data["objects"]:
        objects.append(part_object(part, objects[0] if objects else None))
    if data.get("rig"):
        bind_rig(objects, data["rig"])
    skin = objects[0]
    bpy.context.view_layer.update()
    # Keep the refitted Wrap stage as delivered. A second, non-destructive
    # subdivision is available for editing and checked before publication.
    sub = skin.modifiers.new("Subdivision preview", "SUBSURF")
    sub.levels = sub.render_levels = 1
    sub.show_viewport = sub.show_render = False
    bpy.context.view_layer.objects.active = skin
    skin.select_set(True)
    from mathutils import Quaternion
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            space = area.spaces.active
            space.overlay.show_overlays = False
            space.shading.color_type = "VERTEX"
            view = space.region_3d
            view.view_rotation = Quaternion((1, 0, 0), np.pi/2)
            view.view_location = sum((Vector(c) for c in skin.bound_box), Vector())/8
            view.view_distance = max(skin.dimensions)*1.8
            view.view_perspective = "ORTHO"
    bpy.context.view_layer.update()


def topology(mesh, data, subdivided):
    vertices = len(mesh.vertices)
    quads = len(mesh.polygons)
    require(len(mesh.loops) == quads*4, "Skin lost its quad grid")
    loops = array(mesh.loops, "vertex_index", 1, np.int32).reshape(-1, 4)
    edges = np.column_stack((loops.ravel(), np.roll(loops, -1, axis=1).ravel()))
    keys = np.sort(edges, axis=1) @ np.array([vertices, 1])
    ids, counts = np.unique(keys, return_counts=True)
    require(len(ids) == len(mesh.edges) and len(np.unique(edges)) == vertices, "Loose skin elements")
    require(counts.max() == 2 and len(np.unique(edges @ np.array([vertices, 1]))) == len(edges),
            "Non-manifold skin or inconsistent winding")
    boundary = ids[counts == 1]
    neck = data["neck"]
    # Only two eye openings and (on the separate head) one neck ring.
    faces = data["scope"] == "head"
    n = 12 if data["stage"] == "low" else 24
    require(len(neck) == n and len(boundary) == (3+int(faces))*n*(2 if subdivided else 1),
            "Unexpected skin opening")
    if not subdivided:
        eyes = [line for label, line in data["paths"] if label == "eye"][:2]
        require(len(eyes) == 2 and all(len(x) == n*3//2 for x in eyes), "Missing eyelid loops")
        for ring in [*eyes, neck]:
            links = np.sort(np.column_stack([ring, np.roll(ring, -1)]), axis=1) @ np.array([vertices, 1])
            require(np.all(np.isin(links, ids)) and np.all(np.isin(links, boundary) == (ring is not neck or faces)),
                    "Broken eye or neck seam")
    return dict(vertex_count=vertices, quad_count=quads, boundary_edges=len(boundary),
                neck_edges=n*(2 if subdivided else 1), nonmanifold_edges=0, winding_errors=0)


def triangles(mesh):
    mesh.calc_loop_triangles()
    points = array(mesh.vertices, "co", 3)
    tri = array(mesh.loop_triangles, "vertices", 3, np.int32)
    a, b, c = points[tri].astype(float).transpose(1, 0, 2)
    area = np.linalg.norm(np.cross(b-a, c-a), axis=1)*5e5
    require(len(area) and np.isfinite(area).all(), "Invalid evaluated triangles")
    tree = BVHTree.FromPolygons(points.tolist(), tri.tolist(), all_triangles=True)
    contacts = [(i, j) for i, j in tree.overlap(tree) if i < j and set(tri[i]).isdisjoint(tri[j])]
    report = dict(degenerate_triangles=int((area <= 1e-8).sum()), min_triangle_mm2=round(float(area.min()), 9),
                  self_crossings=len(contacts))
    if contacts and mesh.attributes.get("Region"):
        region = mesh.attributes["Region"].data
        labels = json.loads(bpy.context.view_layer.objects.active["region_names"])

        def tag(i):
            return labels[region[mesh.loop_triangles[i].polygon_index].value]

        report["crossing_regions"] = dict(Counter("/".join(sorted((tag(i), tag(j)))) for i, j in contacts))
    return points, tree, report


def span(points):
    # Central vertical chord across a closed lip or eye profile. Do not
    # substitute the height of a slanted ring for the opening.
    mid = .5*(points[:, 0].min()+points[:, 0].max())
    other = np.roll(points, -1, axis=0)
    sel = (points[:, 0] <= mid) != (other[:, 0] <= mid)
    p = points[sel]
    d = other[sel]-p
    require(len(p) >= 2, "Missing opening section")
    return round(float(np.ptp(p[:, 2]+(mid-p[:, 0])*d[:, 2]/d[:, 0]))*1000, 4)


def landmarks(points, data):
    def loops(tag):
        return [points[ids] for name, ids in data["paths"] if name == tag]
    eyes, mouth, ears = loops("eye"), loops("mouth"), loops("ear")
    require(len(eyes) >= 4 and mouth and len(ears) >= 2, "Missing eye, lip or ear landmarks")
    lip = mouth[0].astype(float)
    corners = lip[[len(lip)//4, 3*len(lip)//4], 2]
    return dict(eye_gap_mm=[span(p) for p in eyes[2:4]], mouth_gap_mm=span(lip),
                corner_height_mm=((corners-lip[0, 2])*1000).round(4).tolist(),
                ear_height_mm=[round(float(np.ptp(np.vstack(ears[i::2])[:, 2]))*1000, 4) for i in (0, 1)])


def validate_rig(objects, data):
    spec = data.get("rig")
    if not spec:
        return dict(joint_count=0, weighted_vertices=0)
    rig = bpy.data.objects["Standing"]
    joints = spec["joints"]
    names = [j["name"] for j in joints]
    for j in joints:
        bone = rig.data.bones[j["name"]]
        parent = j["parent"]
        require((bone.parent.name if bone.parent else None) == (names[parent] if parent >= 0 else None),
                "Joint hierarchy changed")
        require(np.max(abs(np.array(bone.head_local)-xyz([j["position"]])[0])) < 1e-6, "Joint position changed")
    for index, obj in enumerate(objects):
        require(obj.modifiers["Standing"].object == rig, "Detached skin")
        groups = [names.index(vg.name) for vg in obj.vertex_groups]
        for v in obj.data.vertices:
            expected = dict(spec["weights"][v.index]) if index == 0 else {names.index("Head"): 1.}
            actual = {groups[g.group]: g.weight for g in v.groups}
            require(actual.keys() == expected.keys() and all(abs(w-actual[k]) < 1e-6 for k, w in expected.items()),
                    "Skin weights changed")
    # Exercise a real posed evaluation before returning to the neutral rest pose.
    bone = rig.pose.bones["Head"]
    saved = bone.matrix_basis.copy()
    bone.rotation_mode = "XYZ"
    bone.rotation_euler[2] = np.deg2rad(5.)
    bpy.context.view_layer.update()
    evaluated = objects[0].evaluated_get(bpy.context.evaluated_depsgraph_get())
    delta = array(evaluated.data.vertices, "co", 3) - xyz(data["objects"][0]["v"])
    movement = np.linalg.norm(delta, axis=1)
    require(movement.max() > .001 and np.median(movement) < .001, "Head joint does not deform locally")
    bone.matrix_basis = saved
    bpy.context.view_layer.update()
    return dict(joint_count=len(joints), weighted_vertices=sum(len(o.data.vertices) for o in objects),
                head_test_deg=5, peak_motion_mm=round(float(movement.max())*1000, 4))


def static_checks(objects, data):
    signature = hashlib.sha256()
    uv = Counter()
    for obj, part in zip(objects, data["objects"], strict=True):
        mesh = obj.data
        v = xyz(part["v"])
        require(np.array_equal(array(mesh.vertices, "co", 3), v), "Control positions changed: " + obj.name)
        require([list(poly.vertices) for poly in mesh.polygons] == part["f"], "Control faces changed: " + obj.name)
        if part.get("regions"):
            tags = json.loads(obj["region_names"])
            faces = array(mesh.attributes["Region"].data, "value", 1, np.int32).ravel()
            require([tags[i] for i in faces] == part["regions"], "Anatomical regions changed")
        require(len(mesh.materials) == 1 and mesh.materials[0].use_nodes, "Missing portrait material")
        shader = next(n for n in mesh.materials[0].node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        require(shader.inputs["Base Color"].links[0].from_node.layer_name == "Pigment", "Unbound vertex colors")
        pigment = mesh.color_attributes["Pigment"]
        require(np.allclose(array(pigment.data, "color", 4), color_data(part), atol=2e-7), "Vertex colors changed")
        coords, counters, _ = uv_check(mesh)
        signature.update(coords)
        uv.update(counters)
        uv[obj["uv_source"]] += 1
        uv["split_faces"] += obj.get("uv_split_faces", 0)
        for label, values in part.get("shapes", {}).items():
            key = mesh.shape_keys.key_blocks[label]
            require(key.value == 0 and np.array_equal(array(key.data, "co", 3), xyz(values)),
                    "Expression key changed: " + label)
    return dict(**dict(uv), uv_sha256=signature.hexdigest())


def evaluate(objects, data, label):
    skin = objects[0]
    if label:
        skin.data.shape_keys.key_blocks[label].value = 1
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    trees, defects, seams = [], {}, {}
    for i, (obj, part) in enumerate(zip(objects, data["objects"], strict=True)):
        evaluated = obj.evaluated_get(deps)
        mesh = evaluated.to_mesh()
        points, tree, report = triangles(mesh)
        expected = xyz(part.get("shapes", {}).get(label, part["v"]))
        require(points.shape == expected.shape and np.max(abs(points-expected)) < 1e-6,
                "Evaluated coordinates differ: " + obj.name + " " + str(label))
        if i == 0:
            cage = dict(**topology(mesh, data, False), **report)
            regions = np.asarray(part["regions"])[array(mesh.loop_triangles, "polygon_index", 1, np.int32).ravel()]
            sockets = [points[ids] for name, ids in data["paths"] if name == "eye"][:2]
            measures = landmarks(points, data)
            dimensions = (np.ptp(points.astype(float), axis=0)*1000).round(3).tolist()
        elif report["self_crossings"] or report["degenerate_triangles"]:
            defects[obj.name] = report
        if obj["portrait_group"] == "white":
            rim = points[:len(sockets[0])]
            side = 0 if rim[:, 0].mean() > 0 else 1
            distances = np.linalg.norm(rim[:, None] - sockets[side][None, :], axis=2)
            seams[side] = round(float(max(distances.min(1).max(), distances.min(0).max()))*1000, 6)
        trees.append((obj, tree))
        evaluated.to_mesh_clear()
    require(len(seams) == 2, "Missing eye cup")
    # The cup meets its wall, the liner seats on the face and the teeth
    # meet the inner mouth. Do not excuse the same parts hitting a cheek,
    # an ear, an unrelated part, or their own non-adjacent triangles.
    interfaces = {"ink": ("eye", "lid", "face"), "white": ("eye", "lid"), "lip": ("inside",)}
    contacts, unexpected = {}, {}
    for i, (obj, a) in enumerate(trees):
        for other, b in trees[i+1:]:
            hits = a.overlap(b)
            if hits:
                pair = obj.name+"/"+other.name
                allowed = interfaces.get(other["portrait_group"], ()) if i == 0 else ()
                expected_count = sum(regions[x] in allowed for x, _ in hits)
                if expected_count:
                    contacts[pair] = expected_count
                if expected_count < len(hits):
                    unexpected[pair] = len(hits) - expected_count
    sub = skin.modifiers["Subdivision preview"]
    sub.show_viewport = True
    bpy.context.view_layer.update()
    evaluated = skin.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = evaluated.to_mesh()
    _, _, report = triangles(mesh)
    refined = dict(**topology(mesh, data, True), **report)
    require(refined["quad_count"] == 4*cage["quad_count"], "Subdivision was not evaluated")
    evaluated.to_mesh_clear()
    sub.show_viewport = False
    if label:
        skin.data.shape_keys.key_blocks[label].value = 0
    bpy.context.view_layer.update()
    return dict(**measures, eye_seam_mm=[seams[0], seams[1]], skin_dimensions_mm=dimensions,
                skin_cage=cage, skin_subdivided=refined,
                part_defects=defects, attachment_contacts=contacts, other_contacts=unexpected)


def snapshot(data):
    objects = [bpy.data.objects[o["name"]] for o in data["objects"]]
    require(len(bpy.data.objects) == len(objects)+int(bool(data.get("rig")))
            and not bpy.data.libraries and not bpy.utils.blend_paths(), "Unexpected objects or dependencies")
    require(bpy.context.scene.unit_settings.scale_length == 1., "Portrait unit scale changed")
    require(bpy.data.texts["CREDITS.txt"].as_string() == credits(data), "Missing attribution")
    bpy.context.view_layer.objects.active = objects[0]
    uv = static_checks(objects, data)
    rig = validate_rig(objects, data)
    static = evaluate(objects, data, None)
    cases = {key: evaluate(objects, data, key) for key in data["objects"][0].get("shapes", {})}
    review = []
    if uv["collapsed_triangles"] or uv["outside_corners"] or uv["overlap_pairs"]:
        review.append("uv")
    for case, row in [("Basis", static), *cases.items()]:
        if max(row["eye_seam_mm"]) > .001:
            review.append(case+"/eye_seam")
        for name in ("skin_cage", "skin_subdivided"):
            if row[name]["self_crossings"] or row[name]["degenerate_triangles"]:
                review.append(case+"/"+name)
        for name in ("part_defects", "other_contacts"):
            if row[name]:
                review.append(case+"/"+name)
    for row in cases.values():
        row["attachment_pairs"] = sum(row.pop("attachment_contacts").values())
        for name in ("skin_cage", "skin_subdivided"):
            if not row[name]["self_crossings"] and not row[name]["degenerate_triangles"]:
                row[name] = dict(self_crossings=0, degenerate_triangles=0)
    return dict(scope=data["scope"], stage=data["stage"], object_count=len(objects),
                attribution="Face Lab by toyxyz, CC BY 4.0, CREDITS.txt",
                axes="X right, -Y forward, Z up", unit="m", uv=uv, rig=rig,
                expressions=cases, review_required=bool(review), review_reasons=review, **static)


def run():
    mode, folder = sys.argv[sys.argv.index("--")+1:]
    work = Path(folder)
    data = json.loads((work / "geometry.json").read_bytes())
    target = work / "portrait.blend"
    if mode == "create":
        create(data)
    elif mode == "reopen":
        bpy.ops.wm.open_mainfile(filepath=str(target), load_ui=False, use_scripts=False)
    else:
        raise ValueError("Unknown export phase")
    report = snapshot(data)
    if mode == "create":
        bpy.ops.wm.save_as_mainfile(filepath=str(target), compress=True, check_existing=True)
    (work / (mode + ".json")).write_text(json.dumps(
        dict(phase=mode, pid=os.getpid(), snapshot=report), allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    run()
