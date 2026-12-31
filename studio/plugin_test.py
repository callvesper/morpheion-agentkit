"""Exercise an isolated install of the standalone add-on in the empty worker."""
import bpy, tempfile, sys, importlib
from morpheion_core import json_io as json
from contextlib import contextmanager
from pathlib import Path
import numpy as np
from morpheion_core.core import check
from addon_reference import verified

@contextmanager
def installed(*, separate=False):
    name = "_morpheion_agentkit_station_bundle"
    check(name not in sys.modules, "验证包未卸载")
    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder) / name
        base.mkdir()
        for item, data in verified().items():
            (base / Path(item).name).write_bytes(data)
        sys.path.insert(0, folder)
        try:
            plugin = importlib.import_module(name)
            if separate:
                plugin.register_layout(separate=True)
            else:
                plugin.register()
            try:
                yield plugin
            finally:
                plugin.unregister()
        finally:
            sys.path.remove(folder)
            for k in tuple(sys.modules):
                if k == name or k.startswith(name + "."):
                    del sys.modules[k]


def compare_surface(c, raw, *, repair=False, adaptive=None):
    """Rebuild the passive recipe with the installed package in a separate scene."""
    from storage import digest
    from loft_studio import snapshot
    import hashlib

    before=snapshot(c)
    origin,layer=c.scene,c.view_layer
    scene=bpy.data.scenes.new("造型台 · 安装包面检")
    try:
        c.window.scene=scene
        with installed() as addon:
            panel=addon.surface_panel
            bench=importlib.import_module(addon.__name__+".workbench")
            group=bench.Assembly(c.scene)
            try:
                group.populate(raw)
                check(len(group.parts)==1,"对测只收单件")
                obj=next(iter(group.parts.values()))
                obj.select_set(True)
                c.view_layer.objects.active=obj
                c.view_layer.update()
                initial=snapshot(c)
                stamp=bench.fingerprint(obj.data)
                flags=array_selection(obj)
                if adaptive is not None:
                    check(not obj.modifiers and not group.details and len(group.objects)==1,"仅支持独立试片")
                    try:
                        return check_adaptive(c,addon,obj,stamp,adaptive)
                    finally:
                        group.blocks=[(bpy.data.meshes,obj.data)]
                op=bpy.ops.view3d.morpheion_agentkit_surface_inspect
                settings=c.window_manager.morpheion_agentkit_scan
                settings.balls='[]'
                settings.view='ALL'
                check(op(action='JAW')=={'FINISHED'},'安装包侧颌算子失败')
                jaw=panel._last['rows']
                check(op(action='SCAN')=={'FINISHED'},'安装包全表面算子失败')
                state=panel._last
                p,f=state['p'],state['f']
                report=state['report']
                for mode in ('HEAT','CURVE','STRIPE'):
                    colors=panel.colors(state['fields'],mode,np.eye(4))
                    check(colors.shape==(len(p),4) and np.isfinite(colors).all(),"显示层无效")
                if report['候选']:
                    settings.token=report['版本']+'/J1'
                    check(op(action='FOCUS')=={'FINISHED'} and len(state['section'])>=2,'峰位截面为空')
                check(op(action='CLEAR')=={'FINISHED'},'清除失败')
                check(initial==snapshot(c) and bench.fingerprint(obj.data)==stamp and
                      array_selection(obj)==flags,"只读诊断改变了原件或选择状态")
                def sha_array(a,t):
                    return hashlib.sha256(np.ascontiguousarray(a,dtype=t)).hexdigest()
                result=dict(点摘要=sha_array(p,'<f8'),面摘要=sha_array(f,'<i4'),侧颌=digest(jaw),扫描=digest(report),
                    版本=report['版本'],对测点=len(p),对测面=len(f),显示字段=3,原件与选择不变=True)
                if repair:
                    check(not obj.modifiers and not group.details and len(group.objects)==1,"仅支持独立试片")
                    try:
                        result["试修"]=check_surface_edit(c, panel, obj, stamp)
                    finally:
                        # update() releases the previous mesh after its atomic swap.
                        group.blocks=[(bpy.data.meshes,obj.data)]
            finally:
                group.clear()
    finally:
        c.window.scene=origin
        c.window.view_layer=layer
        bpy.data.scenes.remove(scene)
        check(before==snapshot(c),'安装包现场未回位')
    return result


def array_selection(obj):
    from morpheion_core.live import array
    return tuple(array(items,'select',1,'?').tobytes() for items in (obj.data.vertices,obj.data.edges,obj.data.polygons))


def check_surface_edit(c,panel,obj,stamp):
    from storage import digest
    from morpheion_core.workbench import fingerprint
    op=bpy.ops.view3d.morpheion_agentkit_surface_inspect
    edit=bpy.ops.view3d.morpheion_agentkit_try_brush
    c.window_manager.morpheion_agentkit_brush.preserve=True
    c.window_manager.morpheion_agentkit_brush.volume=True
    check(op(action="SCAN")=={"FINISHED"},"缺失全表诊断")
    state=panel._last
    p,f=state['p'],state['f']
    c.window_manager.morpheion_agentkit_scan.token=state['report']['版本']+'/J1'
    check(edit(action='TRY')=={'FINISHED'} and stamp==fingerprint(obj.data),"预览修改原件")
    result=state['preview']
    check(result['复核']['通过'] and len(result['前后线'][0]),"未能生成复核线框")
    opts=c.window_manager.morpheion_agentkit_brush
    old=opts.maximum
    opts.maximum=.001
    try:
        rejected=edit(action='APPLY')=={'CANCELLED'}
    except RuntimeError as exc:
        rejected='条件或配方变化' in str(exc)
    check(rejected and stamp==fingerprint(obj.data),"条件已变仍应用旧试算")
    opts.maximum=old
    check(edit(action='APPLY')=={'FINISHED'} and stamp!=fingerprint(obj.data),"试片安装失败")
    c.view_layer.update()
    q,g,_=panel.read(c)
    check(np.array_equal(g,f) and np.max(abs(q-p))>0,"试片无位移或接线变化")
    check(bpy.ops.view3d.morpheion_agentkit_loft(action='REVERT')=={'FINISHED'},"插件撤回失败")
    c.view_layer.update()
    x,y,_=panel.read(c)
    check(stamp==fingerprint(obj.data) and np.array_equal(x,p) and np.array_equal(y,f),"插件撤回后原件改变")
    return dict(试修后点摘要=digest(q.tolist()),复核=result['复核'],预览只读=True,过期拦截=True,撤回一致=True)

def compare_controls(c,data):
    from types import SimpleNamespace
    from loft_studio import separate, snapshot
    from morpheion_core.pose import plan, projected
    from morpheion_core.live import Frame,array
    from morpheion_core.core import check
    source,program=data['基准'],data['控制']
    centers,edits,cases=plan(source,program)
    before=snapshot(c)
    try:
        with installed() as package, separate(c,source) as group:
            panel=package.panel
            kit=importlib.import_module(package.__name__+".actuator")
            master=group.parts[program['主件']]
            original={name:array(ob.data.vertices,"co",3).astype(float)*group.unit for name,ob in group.parts.items()}
            kit.install(group,program,centers,edits)
            c.view_layer.objects.active=master
            master.select_set(True)
            c.view_layer.update()
            check(panel.Controls.poll(c) and panel.ResetControls.poll(c),"活动主件未显示动作面板")
            fields=[]
            class Layout:
                def label(self,**options):pass
                def prop(self,obj,path,**options):
                    check(obj==master and obj.path_resolve(path)==0.,"滑块未指向主件数值属性")
                    fields.append(path)
                def operator(self,name):
                    check(name==panel.ResetControls.bl_idname,"未知复位算子")
            panel.Controls.draw(SimpleNamespace(layout=Layout()),c)
            check(fields==sorted('["'+kit.PREFIX+k+'"]' for k in edits),"滑块与控制不一致")
            _,weights,_=cases[-1]
            kit.apply(c,group.parts,program['主件'],edits,centers,weights,{})
            def compare(expected):
                frame=Frame(c)
                return max(float(np.linalg.norm(frame.surface(ob.name)['v']-expected[name],axis=1).max()) for name,ob in group.parts.items())
            moved=compare(projected(original,centers,edits,weights,{}))
            check(bpy.ops.object.morpheion_agentkit_reset_controls()=={'FINISHED'} and all(master[k]==0. for k in panel.control_keys(master)),"实际复位算子失败")
            returned=compare(original)
            check(max(moved,returned)<.00001,"安装包形态或复位求值不同")
            result=dict(面板属性=fields,后台算子复位=True,求值峰差mm=round(moved,8),复位偏差mm=round(returned,8),桌面点击="未测")
    finally:
        check(snapshot(c)==before,"安装包动作试验未回位")
    return dict(**result,回位=True)


def check_adaptive(c,addon,obj,stamp,pen):
    """Drive the installed operators including a refused stale apply and a real revert."""
    from storage import digest

    panel = addon.adaptive_panel
    bench = panel.workbench
    op = bpy.ops.view3d.morpheion_agentkit_adaptive
    opts = c.window_manager.morpheion_agentkit_adaptive
    opts.source = "JSON"
    opts.pen = json.dumps(pen, ensure_ascii=False)
    p, f, _ = addon.surface_panel.read(c)
    initial = array_selection(obj)

    def attempt():
        check(op(action="TRY") == {"FINISHED"}, "安装包批量试算失败")
        state = panel.checked(c)
        check(state["new"] and not state["reason"], str(state["reason"]))
        check(stamp == bench.fingerprint(obj.data) and initial == array_selection(obj), "试算修改原件或选区")
        return state

    def refused():
        try:
            error = op(action="APPLY") == {"CANCELLED"}
        except RuntimeError as exc:
            error = "请重新试算" in str(exc) or "原独立单件" in str(exc)
        check(error and stamp == bench.fingerprint(obj.data), "未阻断旧结果或拒绝稿")

    state = attempt()
    for key in ("BASE", "OLD", "NEW"):
        opts.layer = key
        check(panel.showing(state, opts) == key, "安装包缺少预览层")
        for display in ("LIT", "RISK", "STRIPE"):
            values = panel.tints(state["normals"][key], np.eye(3), display, state["heat"])
            check(values.shape == (len(state["ix"]),4) and np.isfinite(values).all(), "显示字段异常")
    opts.peak = "折角"
    check(len(panel.peak_ids(state, opts)) == 2, "无法定位折边")
    if not pen.get("保护"):
        from batch_accept import gauges

        opts.windows = json.dumps(gauges(), ensure_ascii=False)
        opts.index = 1
        opts.band = "横带"
        check(op(action="BAND") == {"FINISHED"}, "格纹选区失败")
        selected = np.flatnonzero(panel.picker.masks(obj.data)[0]).tolist()
        check(selected and selected == panel.picker.current(c)["item"]["点号"], "格纹点号未回读")
        # A manual edit to the selected set must not be overwritten by a stale restore.
        choice = panel.picker.masks(obj.data)
        altered = [a.copy() for a in choice]
        altered[0][selected[0]] = False
        panel.picker.write(c, obj.data, altered)
        try:
            blocked = op(action="RESTORE") == {"CANCELLED"}
        except RuntimeError as exc:
            blocked = "已手动改变" in str(exc)
        check(blocked and panel.picker.same(panel.picker.masks(obj.data), altered), "覆盖了手动选点")
        panel.picker.write(c, obj.data, choice)
        check(op(action="RESTORE") == {"FINISHED"} and initial == array_selection(obj), "格纹选区未撤回")
        panel.checked(c)
    opts.layer = "OLD"
    refused()
    opts.layer = "NEW"
    group = obj.vertex_groups[0]
    weight = group.weight(0)
    group.add([0], .4, "REPLACE")
    check(not panel.eligible(obj, c), "手动权重被错误放行")
    try:
        bench.update(c, obj, state["new"])
    except ValueError:
        check(abs(group.weight(0)-.4)<1e-6, "破坏了手工权重")
    else:
        raise ValueError("手动权重被覆盖")
    group.add([0], weight, "REPLACE")
    c.view_layer.update()
    check(panel.eligible(obj,c), "没有恢复原有面组")
    state = attempt()
    opts.pen = json.dumps(dict(pen, 半径=pen["半径"] * .8))
    refused()
    opts.pen = json.dumps(pen, ensure_ascii=False)
    state = attempt()
    check(op(action="APPLY") == {"FINISHED"}, "批量应用失败")
    c.view_layer.update()
    q, _, _ = addon.surface_panel.read(c)
    check(stamp != bench.fingerprint(obj.data) and np.max(abs(p - q)) > 0, "未产生位移")
    check(bpy.ops.view3d.morpheion_agentkit_loft(action="REVERT") == {"FINISHED"}, "无法撤回")
    c.view_layer.update()
    x, y, _ = addon.surface_panel.read(c)
    check(stamp == bench.fingerprint(obj.data) and np.array_equal(x,p) and np.array_equal(y,f), "撤回不一致")
    # A transformed object can be previewed in world space but cannot receive a recipe.
    obj.location.x += .001
    c.view_layer.update()
    check(op(action="TRY") == {"FINISHED"} and not panel._last["new"], "非独立坐标应只预览")
    refused()
    obj.location.x = 0
    c.view_layer.update()
    check(not panel._last, "变换后预览未清除")
    return dict(格纹点号=selected if not pen.get("保护") else [],点摘要=digest(q.tolist()),参数=state["info"]["选择"]["参数"],预览只读=True,过期拦截=True,
                变换拦截=True,手改权重拦截=True,原笔应用拦截=True,撤回一致=True,显示组合=9)


def compare_topology(c, raw):
    """Installed module, read-only overlay, evaluated independent copy and stale-state rejection."""
    from loft_studio import snapshot, separate
    from morpheion_core.live import array

    start = snapshot(c)
    try:
        with installed() as addon, separate(c, raw) as group:
            panel = addon.topology_panel
            op = bpy.ops.view3d.morpheion_agentkit_topology
            source = next(iter(group.parts.values()))
            source.select_set(True)
            c.view_layer.objects.active = source
            c.view_layer.update()
            source.vertex_groups.new(name="锚").add([84], 1., "REPLACE")
            c.view_layer.update()
            prior = panel.fingerprint(source.data), array_selection(source)
            s = c.window_manager.morpheion_agentkit_topology
            s.mode, s.region, s.index, s.radius = "细分", "BRUSH", 84, 3.4
            s.kind, s.protect, s.angle = "FACET", "84", 23
            check(op(action="TRY") == {"FINISHED"}, "安装包试算失败")
            state = panel.checked(c)
            check(state["new"].n>state["before"].n, "安装包细分没有加点")
            n = state["new"].n
            obj = panel.copy_mesh(c, state)
            try:
                check(len(obj.data.vertices)==n and obj.data!=source.data,"副本网格错误")
                check(np.array_equal(array(obj.data.uv_layers.active.uv,"vector",2),state["new"].uv),
                      "副本 UV 不匹配")
                expected = state["path"].apply(np.eye(1,state["before"].n,84).ravel())
                actual = np.asarray([sum(g.weight for g in v.groups if g.group == 0) for v in obj.data.vertices])
                check(np.allclose(expected,actual) and actual[84]==1,"顶点组转移不符")
            finally:
                mesh=obj.data
                bpy.data.objects.remove(obj,do_unlink=True)
                bpy.data.meshes.remove(mesh)
                c.view_layer.update()
            # A corrupted preview can still agree with its own newly built vertices.
            # Compare its actual surface against the untouched source before accepting the copy.
            damaged = state["new"].p
            old_point = damaged[-1].copy()
            objects = set(bpy.data.objects)
            meshes = set(bpy.data.meshes)
            try:
                damaged[-1, 2] += 0.05
                panel.copy_mesh(c, state)
            except ValueError as exc:
                check("保面副本形差" in str(exc), "副本未按实测形差拒收")
            else:
                raise ValueError("保面副本仍接受超限形差")
            finally:
                damaged[-1] = old_point
            check(set(bpy.data.objects) == objects and set(bpy.data.meshes) == meshes, "超限的副本未清理")
            check(prior==(panel.fingerprint(source.data),array_selection(source)), "生成副本改变原网")
            check(op(action="TRY")=={"FINISHED"},"无法再次试算")
            source.location.x+=0.01
            c.view_layer.update()
            try:
                panel.checked(c)
            except ValueError:
                pass
            else:
                raise ValueError("变换后仍能复用旧布线")
            check(op(action="CLEAR")=={"FINISHED"} and panel._preview is None,"预览未清空")
            return dict(回位=True,原件未变=True,副本点数=n,角点一致=True,顶点组一致=True,过期拦截=True,副本形差拦截=True)
    finally:
        check(snapshot(c)==start,"安装包布线复验未回位")
