"""Native Blender write and cold-open checks. Geometry packet units are metres."""
import hashlib
import json
import os
from pathlib import Path
import sys
import bpy
from mathutils import Quaternion
from mathutils.bvhtree import BVHTree
import numpy as np


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def collect(seq,prop,size,dtype=np.float32):
    data = np.empty(len(seq)*size,dtype=dtype)
    seq.foreach_get(prop,data)
    return data.reshape(-1,size)


def decode(src):
    meta = json.loads(str(src["manifest"]))
    for i,part in enumerate(meta["parts"]):
        prefix = "p%d_"%i
        part.update({k:src[prefix+k] for k in ("p","f","s","m")})
        part["poses"] = {}
        for k,name in enumerate(part["keys"]):
            coords = part["p"].copy()
            coords[src[prefix+str(k)+"i"]] = src[prefix+str(k)+"v"]
            part["poses"][name] = coords
    return meta


def make_part(part, master):
    name = part["name"]
    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name,mesh)
    bpy.context.scene.collection.objects.link(obj)
    sizes,indices = part["s"],part["f"]
    mesh.vertices.add(len(part["p"]))
    mesh.vertices.foreach_set("co",part["p"].ravel())
    mesh.loops.add(len(indices))
    mesh.loops.foreach_set("vertex_index",indices)
    mesh.polygons.add(len(sizes))
    mesh.polygons.foreach_set("loop_start",np.asarray(sizes.cumsum()-sizes,np.int32))
    mesh.update(calc_edges=True)
    require(not mesh.validate(clean_customdata=False),"Blender repaired invalid mesh "+name)
    for i,rgb in enumerate(part["colors"]):
        mat = bpy.data.materials.new(f"{name} {i+1}")
        c = np.array(rgb)
        linear = np.where(c<=.04045,c/12.92,((c+.055)/1.055)**2.4)
        mat.diffuse_color = (*linear,1.)
        mat.roughness = .32 if name.startswith("Eye") else .66
        mat.use_nodes = True
        shader = next(n for n in mat.node_tree.nodes if n.type=="BSDF_PRINCIPLED")
        shader.inputs["Base Color"].default_value = mat.diffuse_color
        shader.inputs["Roughness"].default_value = mat.roughness
        mesh.materials.append(mat)
    mesh.polygons.foreach_set("material_index",part["m"])
    mesh.polygons.foreach_set("use_smooth",np.ones(len(sizes),dtype=bool))
    if part["poses"]:
        obj.shape_key_add(name="Basis",from_mix=False)
        for label,coords in part["poses"].items():
            key = obj.shape_key_add(name=label,from_mix=False)
            key.data.foreach_set("co",coords.ravel())
            if master:
                # One control on Skin moves all oral parts. No Python expressions.
                driver = key.driver_add("value").driver
                driver.type = "AVERAGE"
                link = driver.variables.new()
                link.type = "SINGLE_PROP"
                t = link.targets[0]
                t.id_type = "KEY"
                t.id = master.data.shape_keys
                t.data_path = t.id.key_blocks[label].path_from_id("value")
    return obj


def create(meta):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.
    master = None
    for part in meta["parts"]:
        obj = make_part(part,master)
        if master is None:
            master = obj
    scene["geometry_source"] = "Morpheion / native parametric surfaces"
    bpy.context.view_layer.objects.active = master
    master.select_set(True)
    bpy.context.view_layer.update()
    v = meta["parts"][0]["p"]
    for area in bpy.context.screen.areas:
        if area.type=="VIEW_3D":
            sp = area.spaces.active
            sp.overlay.show_overlays = False
            sp.shading.color_type = "MATERIAL"
            sp.shading.light = "STUDIO"
            region = sp.region_3d
            region.view_rotation = Quaternion((1,0,0),np.pi/2)
            region.view_location = .5*(v.max(0)+v.min(0))
            region.view_distance = 1.67*np.ptp(v,axis=0).max()
            region.view_perspective = "ORTHO"


def check_part(part,obj):
    mesh = obj.data
    coords = collect(mesh.vertices,"co",3)
    indices = collect(mesh.loops,"vertex_index",1,np.int32).ravel()
    starts = collect(mesh.polygons,"loop_start",1,np.int32).ravel()
    mats = collect(mesh.polygons,"material_index",1,np.int32).ravel()
    require(np.array_equal(coords,part["p"]) and np.array_equal(indices,part["f"])
            and np.array_equal(np.diff(np.r_[starts,len(indices)]),part["s"])
            and np.array_equal(mats,part["m"]),"Changed vertex or face order "+obj.name)
    code = hashlib.sha256()
    for a in (coords,indices,starts,mats):
        code.update(a.tobytes())
    if part["keys"]:
        keys = mesh.shape_keys.key_blocks
        require(list(keys.keys())==["Basis",*part["keys"]],"Shape order "+obj.name)
        for name,values in part["poses"].items():
            q = collect(keys[name].data,"co",3)
            require(np.array_equal(q,values),"Shape drift "+name)
            code.update(q.tobytes())
    following = np.roll(indices,-1)
    following[(starts-1)%len(indices)] = np.roll(indices[starts],1)
    n = len(coords)
    directed = indices.astype(np.int64)*n+following
    reverse = following.astype(np.int64)*n+indices
    edges,count = np.unique(np.minimum(directed,reverse),return_counts=True)
    bad = int(np.sum(count!=2))
    winding = int(len(directed)-len(np.unique(directed)))
    require(len(np.unique(indices))==n,"Loose vertices "+obj.name)
    return dict(vertices=n,polygons=len(starts),quads=int(np.sum(part["s"]==4)),
                open_edges=int(np.sum(count==1)),nonmanifold_edges=bad,winding_errors=winding,
                euler=n-len(edges)+len(starts),digest=code.hexdigest(),keys=part["keys"])


def evaluate(meta, weights, inspect):
    master = bpy.data.objects["Skin"].data.shape_keys.key_blocks
    for key in meta["parts"][0]["keys"]:
        master[key].value = weights.get(key,0.)
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    trees,counts,contacts,degenerate = {},{},{},{}
    digest = hashlib.sha256()
    for part in meta["parts"]:
        name = part["name"]
        mesh = bpy.data.objects[name].evaluated_get(graph).data
        v = collect(mesh.vertices,"co",3)
        expected = part["p"].copy()
        for k,q in part["poses"].items():
            expected += (q-part["p"])*weights.get(k,0.)
        require(np.max(abs(v-expected))<5e-7,"Shape evaluation or driver mismatch on "+name)
        digest.update(v.tobytes())
        if name=="Skin":
            skin = v.astype(float)*1000
        if not inspect:
            continue
        mesh.calc_loop_triangles()
        tri = collect(mesh.loop_triangles,"vertices",3,np.int32)
        p,q,r = v[tri].astype(float).transpose(1,0,2)
        area = np.linalg.norm(np.cross(q-p,r-p),axis=1)*5e5
        tiny = int(np.sum(area<1e-8))
        if tiny:
            degenerate[name] = tiny
        tree = BVHTree.FromPolygons(v.tolist(),tri.tolist(),all_triangles=True)
        overlap = sum(1 for a,b in tree.overlap(tree) if a<b and set(tri[a]).isdisjoint(tri[b]))
        if overlap:
            counts[name] = overlap
        for other,other_tree in trees.items():
            cross = tree.overlap(other_tree)
            if cross:
                contacts[other+"/"+name] = len(cross)
        trees[name] = tree
    gaps = {}
    for key,ids in meta["rings"].items():
        points = skin[ids]
        gaps[key] = round(float(points[len(ids)//4,2]-points[3*len(ids)//4,2]),5)
    return dict(gaps_mm=gaps,span_mm=np.ptp(skin,axis=0).round(5).tolist(),
                intersections=counts,contacts=contacts,degenerate=degenerate,digest=digest.hexdigest())


def readback(meta,inspect):
    scene = bpy.context.scene
    require(not bpy.data.libraries and not bpy.utils.blend_paths() and
            len(scene.objects)==len(meta["parts"]),"External dependencies or unexpected objects")
    geo = {p["name"]:check_part(p,bpy.data.objects[p["name"]]) for p in meta["parts"]}
    keys = meta["parts"][0]["keys"]
    saved = scene.objects["Skin"].data.shape_keys.key_blocks
    require(all(abs(saved[k].value-meta["pose"].get(k,0.))<1e-6 for k in keys),"Saved pose changed")
    cases = {}
    issues = [k+"/topology" for k,v in geo.items() if v["nonmanifold_edges"] or v["winding_errors"]]
    if inspect:
        states = {"Basis":{},**{k:{k:1.} for k in keys}}
        for k in ("Blink_L","Mouth_Open"):
            states[k+"_half"] = {k:.5}
        states["Smile_Open"] = {"Smile":.65,"Mouth_Open":.7}
        states["Blink_Both"] = {"Blink_L":1.,"Blink_R":1.}
        if meta["pose"]:
            states["Selected"] = meta["pose"]
        for label,weights in states.items():
            row = evaluate(meta,weights,True)
            for k in ("degenerate","intersections","contacts"):
                if row[k]:
                    issues.append(label+"/"+k)
            cases[label] = row
    pose = evaluate(meta,meta["pose"],False)
    return dict(geometry=geo,pose=pose,states=cases,issues=issues)


def main():
    phase,folder,glb = sys.argv[sys.argv.index("--")+1:]
    root = Path(folder)
    with np.load(root/"geometry.npz",allow_pickle=False) as packet:
        meta = decode(packet)
    dest = str(root/"character.blend")
    if phase=="write":
        create(meta)
        evaluate(meta,meta["pose"],False)
        result = readback(meta,False)
        bpy.ops.wm.save_as_mainfile(filepath=dest,compress=True)
        if glb=="1":
            bpy.ops.export_scene.gltf(filepath=str(root/"character.glb"),export_format="GLB",
                export_morph=True,export_animations=False,export_apply=False)
    else:
        bpy.ops.wm.open_mainfile(filepath=dest,load_ui=False)
        result = readback(meta,True)
    (root/(phase+".json")).write_text(json.dumps(dict(phase=phase,pid=os.getpid(),
        result=result),allow_nan=False),encoding="utf-8")


if __name__=="__main__":
    main()
