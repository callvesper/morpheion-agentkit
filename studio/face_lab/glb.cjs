'use strict'
// Build on Face Lab's MIT-licensed material, texture and skeleton exporters.
// Geometry is already in metres and in the glTF Y-up world frame.
const fittedGLB = require('./Wrap/texture.js')
const painter = require('./Engine/paint.js')()
const save = require('./Engine/export.js')(painter)

function check(ok, message) {
  if (!ok) throw Error(message)
}

function binding(data) {
  if (!data.rig) return undefined
  const {joints, weights} = data.rig
  const ids = Object.fromEntries(joints.map(({name}, i) => [name, i]))
  check(Number.isInteger(ids.Head) && Number.isInteger(ids.Hips) && joints.length <= 65535,
    'Expected head and hip bones')
  check(weights.length === data.objects[0].v.length && weights.every(row =>
    row.length > 0 && row.length <= 4 && row.every(([i, w]) =>
      Number.isInteger(i) && i >= 0 && i < joints.length && Number.isFinite(w) && w > 0) &&
    Math.abs(row.reduce((total, pair) => total + pair[1], 0) - 1) < 1e-5),
  'Invalid portrait skin weights')
  return {joints, weights, ids}
}

function pack(scene, binary, size) {
  scene.buffers[0].byteLength = size
  const text = Buffer.from(JSON.stringify(scene), 'utf8')
  const padded = (text.length+3) & ~3
  const header = Buffer.alloc(28+padded, 0x20)
  header.write('glTF')
  header.writeUInt32LE(2, 4)
  header.writeUInt32LE(header.length+size, 8)
  header.writeUInt32LE(padded, 12)
  header.write('JSON', 16)
  text.copy(header, 20)
  header.writeUInt32LE(size, 20+padded)
  header.write('BIN\0', 24+padded)
  return Buffer.concat([header, ...binary])
}

async function glb(data) {
  // The upstream writer stores triangle indices as uint16. Pass copies:
  // its renderer caches per-object typed arrays on the input meshes.
  check(data.objects.every(o => o.v.length <= 65535), 'Portrait mesh exceeds the GLB index range')
  const model = {objs: data.objects.map(({name, group, v, f, c, uv}) => ({name, group, v, f, c, uv})),
                 world: point => point}
  const raw = Buffer.from(await fittedGLB({appearance: value => value}, model, save, binding(data)))
  const end = 20+raw.readUInt32LE(12)
  const scene = JSON.parse(raw.toString('utf8', 20, end))
  const binary = [raw.subarray(end+8)]
  let size = binary[0].length
  check(size === scene.buffers[0].byteLength && size % 4 === 0 && scene.meshes.length === model.objs.length,
    'Unexpected Face Lab GLB layout')
  const credit = data.attribution
  scene.asset.generator = 'Morpheion Portrait / Face Lab'
  scene.asset.copyright = 'Copyright (c) 2026 toyxyz. Mesh and presets: CC BY 4.0.'
  scene.asset.extras = {attribution: credit, stage: data.stage, scope: data.scope,
                        expressionKeys: data.shapes, skinAdaptation: data.expression_report.skin_adaptation}

  // The upstream morph writer assumes a fixed 0.075 scale and an unrigged
  // single mesh. Here the bound nodes retain their indices and each mesh
  // has its own list of shape keys in the same order as the editable file.
  function vectors(values, bounds) {
    const bytes = Buffer.allocUnsafe(4*values.length)
    const accessor = {bufferView: scene.bufferViews.length, componentType: 5126,
                      count: values.length/3, type: 'VEC3'}
    if (bounds) {
      accessor.min = [Infinity, Infinity, Infinity]
      accessor.max = [-Infinity, -Infinity, -Infinity]
    }
    for (let i = 0; i < values.length; i++) {
      const x = Math.fround(values[i])
      check(Number.isFinite(x), 'Nonfinite portrait morph delta')
      bytes.writeFloatLE(x, 4*i)
      if (bounds) {
        accessor.min[i%3] = Math.min(accessor.min[i%3], x)
        accessor.max[i%3] = Math.max(accessor.max[i%3], x)
      }
    }
    scene.bufferViews.push({buffer: 0, byteOffset: size, byteLength: bytes.length, target: 34962})
    binary.push(bytes)
    size += bytes.length
    return scene.accessors.push(accessor)-1
  }

  scene.meshes.forEach((mesh, i) => {
    const obj = data.objects[i], primitive = mesh.primitives[0]
    check(mesh.name === obj.name && scene.accessors[primitive.attributes.POSITION].count === obj.v.length,
      'GLB changed the portrait material point order')
    const names = data.shapes.filter(key => Object.hasOwn(obj.shapes, key))
    if (!names.length) return
    mesh.weights = names.map(() => 0)
    mesh.extras = {targetNames: names}
    const normal = painter.prepare(model.objs[i]).norm
    primitive.targets = names.map(name => {
      const v = obj.shapes[name]
      check(v.length === obj.v.length, 'Mismatched portrait morph vertex count')
      const delta = new Float32Array(normal.length)
      const nd = painter.prepare({v, f: obj.f}).norm
      for (let j = 0; j < delta.length; j++) {
        const k = Math.floor(j/3)
        delta[j] = v[k][j%3] - obj.v[k][j%3]
        nd[j] -= normal[j]
      }
      return {POSITION: vectors(delta, true), NORMAL: vectors(nd, false)}
    })
  })
  return pack(scene, binary, size)
}

module.exports = {glb}
