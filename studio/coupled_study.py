"""Independent Geometry Nodes replay on an unnamed generated strip, including save, reload and bypass."""
from pathlib import Path
import sys
import os
import tempfile
import subprocess
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from morpheion_core.core import check
from morpheion_core.coupled_case import strip, material, run
from morpheion_core.coupled_nodes import build
from storage import atomic, sha

TITLE = "Pair travel"
LABEL = "Curved strip"
UNIT = .001
SIGNS = (-1., 1.)


def example():
    spec, data = strip(True)
    # Exercise a multi-ramp union, a negative input and a partially overlapping channel.
    spec['通道'][0].append([[60., 100.], [-80., -105.]])
    spec['通道'].append([[[76., 95.], [-62., -100.]]])
    spec['滑移mm'] = .30
    pair = material(spec, data)
    return spec, data, pair


def install(spec, data, pair, values):
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mesh = bpy.data.meshes.new(LABEL)
    mesh.from_pydata((data['v'] * UNIT).tolist(), [], data['f'].tolist())
    mesh.update()
    obj = bpy.data.objects.new(LABEL, mesh)
    bpy.context.scene.collection.objects.link(obj)

    def attribute(name, v, scalar=False):
        k = mesh.attributes.new(name, 'FLOAT' if scalar else 'FLOAT_VECTOR', 'POINT')
        k.data.foreach_set('value' if scalar else 'vector', v.astype('f').ravel())

    for j in range(2):
        attribute(f'weight{j}', pair.w[:, j], True)
    for j, value in enumerate(values):
        attribute(f'field{j}', value)
    tree = bpy.data.node_groups.new("Rotation chain", 'GeometryNodeTree')
    for k in ('INPUT', 'OUTPUT'):
        tree.interface.new_socket(name='Geometry', in_out=k, socket_type='NodeSocketGeometry')
    mod = obj.modifiers.new("Chain", 'NODES')
    mod.node_group = tree

    def wire(s, val):
        if isinstance(val, bpy.types.NodeSocket):
            tree.links.new(val, s)
        else:
            s.default_value = val

    def node(kind, inputs=None, **props):
        n = tree.nodes.new(kind)
        for k, v in props.items():
            setattr(n, k, v)
        for k, v in (inputs or {}).items():
            wire(n.inputs[k], v)
        return n

    def read(key, dtype):
        return node('GeometryNodeInputNamedAttribute', {'Name': key}, data_type=dtype).outputs['Attribute']

    def scalar(a, b):
        return node('ShaderNodeMath', {0:a, 1:b}, operation='MULTIPLY').outputs[0]

    def control(name, value=0.):
        n = node('ShaderNodeValue', name=name)
        n.outputs[0].default_value = value
        return n.outputs[0]

    enabled = control('Enable', 1.)
    inputs = [control('Axis A'), control('Axis B')]
    weights = [read(f'weight{j}', 'FLOAT') for j in range(2)]
    for j in range(len(values)):
        val = read(f'field{j}', 'FLOAT_VECTOR')
        inputs.append(node('ShaderNodeVectorMath', {0:val, 'Scale':enabled}, operation='SCALE').outputs[0])
    joint = build(TITLE, spec['通道'], axis=pair.axis, unit=UNIT, signs=SIGNS)
    group = node('GeometryNodeGroup', node_tree=joint)
    for i, socket in enumerate([*inputs[:2], *weights, *inputs[2:]]):
        wire(group.inputs[i], socket)
    position = node('GeometryNodeInputPosition').outputs[0]
    for i in range(2):
        angle = scalar(scalar(inputs[i], SIGNS[i]), group.outputs[i])
        position = node('ShaderNodeVectorRotate', {'Vector':position, 'Axis':tuple(pair.axes[i]),
                       'Center':tuple(pair.centers[i] * UNIT), 'Angle':angle}, rotation_type='AXIS_ANGLE').outputs[0]
    result = node('GeometryNodeSetPosition', {'Geometry': node('NodeGroupInput').outputs[0],
                  'Position':position, 'Offset':group.outputs[2]}).outputs[0]
    node('NodeGroupOutput', {0:result})


def check_live(pair, data, fields):
    import bpy
    obj = bpy.data.objects[LABEL]
    nodes = obj.modifiers['Chain'].node_group.nodes
    n = len(pair.rest)
    def read(ab, enabled):
        for i, name in enumerate(('Axis A','Axis B')):
            nodes[name].outputs[0].default_value = float(SIGNS[i] * np.deg2rad(ab[i]))
        nodes['Enable'].outputs[0].default_value = float(enabled)
        obj.update_tag()
        bpy.context.view_layer.update()
        mesh = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        coords = np.empty((n, 3), 'f')
        mesh.vertices.foreach_get('co', coords.ravel())
        return coords.astype(float) / UNIT

    peak = raw = raised = restored = 0.
    before = read((0., 0.), False)
    changed = 0
    for ab, p in zip(data['angles'], data['poses']):
        q = read(ab, True)
        prediction = pair.replay(p, ab, fields)
        peak = max(peak, float(np.linalg.norm(q - prediction, axis=1).max()))
        raised = max(raised, float(pair.window.values(q)[1].max()))
        unmodified = read(ab, False)
        raw = max(raw, float(np.linalg.norm(unmodified - p, axis=1).max()))
        if not np.array_equal(q, unmodified):
            changed += 1
        if np.array_equal(prediction, p):
            check(np.array_equal(q, unmodified), "非联动姿势被改变")
        check(np.array_equal(q[pair.locked], unmodified[pair.locked]), "实机锁点变化")
    check(np.array_equal(before, read((0.,0.), True)), "原姿回位错误")
    check(peak < .00005 and raw < .00005 and changed > 0 and raised <= 1.5, "原生联动或撤回与求解不符")
    return dict(姿势=len(data['angles']), 改变=changed, 手动旁路峰差mm=raw, 求解峰差mm=peak, 最长主伸缩=raised,
                锁点=len(pair.locked), 回位=True)


def process(mode, path):
    import bpy
    spec, data, pair = example()
    weight_file = path / 'solution.npz'
    original = path / 'strip.blend'
    if mode == 'build':
        fields, report = run(spec, data)
        check(report['state'] == 'measured', '双轴倾斜试片未通过')
        install(spec, data, pair, fields)
        np.savez(weight_file, delta=fields)
        check('FINISHED' in bpy.ops.wm.save_as_mainfile(filepath=str(original),compress=True), "试片保存失败")
    else:
        check(mode == 'cold' and Path(bpy.data.filepath) == original, "未重开指定试片")
        with np.load(weight_file) as m:
            fields=m['delta']
    out = check_live(pair, data, fields)
    atomic(path / (mode+'.json'), out)


def verify():
    blender = os.environ['BLENDER']
    with tempfile.TemporaryDirectory() as d:
        folder = Path(d)
        result = {}
        for k in ('build','cold'):
            cmd = [blender, '-b', '--factory-startup', '--disable-autoexec', '-t', '4']
            if k == 'cold':
                file = folder/'strip.blend'
                original = sha(file)
                cmd.append(str(file))
            proc = subprocess.run(cmd + ['--python-exit-code', '1', '-P', str(Path(__file__).resolve()),
                                  '--', k, str(folder)], env=dict(os.environ, HOME=d),
                                  text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            check(proc.returncode == 0, "双轴节点复验失败 " + proc.stdout[-1200:])
            if k == 'cold':
                check(original == sha(file), '重开改写原文件')
            result[k] = json.loads((folder/(k+'.json')).read_text())
        check(result['build'] == result['cold'], "调用与重开读数不一致")
        return dict(result['cold'], 重开一致=True)


if __name__ == '__main__':
    process(sys.argv[-2],Path(sys.argv[-1]))
