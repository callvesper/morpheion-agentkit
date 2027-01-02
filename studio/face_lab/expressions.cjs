'use strict'
// Adapter for Face Lab, toyxyz/Anime-Character-AI-Guide at a235c57 (software MIT).
// Keep the fitted cage, UVs, region labels and vertex order across every pose.
const fs = require('node:fs')
const {lab} = require('./Engine/face.cjs')
const {fit, solver, connect, rig} = require('./Wrap/fit.cjs')

const credit = {
  author: 'toyxyz', source: 'https://github.com/toyxyz/Anime-Character-AI-Guide/tree/a235c57/Face_Lab',
  license: 'CC BY 4.0', license_url: 'https://creativecommons.org/licenses/by/4.0/',
  changes: 'Fitted neutral and expression meshes. Rebuilt the sclera transition and added independent mouth corners.'
}

function check(ok, message) {
  if (!ok) throw Error(message)
}

function controls(options) {
  const ranges = {blink: [.98, 0, .98], smile: [.042, 0, .08], mouthGap: [.16, 0, .28], corner: [.03, 0, .08]}
  check(options && typeof options === 'object' && !Array.isArray(options), 'Expected expression settings')
  const out = {expressions: true, ...options}
  check(typeof out.expressions === 'boolean', 'expressions must be boolean')
  for (const key of Object.keys(out)) check(key === 'expressions' || Object.hasOwn(ranges, key), 'Unknown expression control')
  for (const [key, [value, lo, hi]] of Object.entries(ranges)) {
    if (!Object.hasOwn(out, key)) out[key] = value
    check(Number.isFinite(out[key]) && out[key] >= lo && out[key] <= hi, key + ' must be in [' + lo + ', ' + hi + ']')
  }
  return out
}

const mix = (a, b, t) => a.map((v, i) => v + t * (b[i] - v))
function smooth(x) {
  const t = Math.max(0, Math.min(1, x))
  return t*t*(3 - 2*t)
}
const loops = (mesh, label) => mesh.paths.filter(([tag]) => tag === label).map(([, ring]) => ring)

// Wrap joins a sparse socket to a dense analytic cup. Use the neutral
// stitch's arclength in every pose. The first dense rings can otherwise
// return through the socket, especially on a closed lid.
function seatCup(points, rim, count) {
  const v = points.slice()
  const n = rim.length
  check(n % 2 === 0 && count + n*5 <= v.length, 'Invalid eye cup')
  for (const start of [0, n/2]) {
    const s = [0]
    for (let i = start; i < start+n/2; i++) {
      s.push(s.at(-1) + Math.hypot(...rim[i].map((x, k) => x - rim[(i+1) % n][k])))
    }
    check(s.at(-1) > 0, 'Degenerate eyelid')
    for (let j = 0; j < n/2; j++) {
      const u = count * (start/n + .5 * s[j]/s.at(-1))
      const a = Math.floor(u)
      const outer = mix(v[a], v[(a+1) % count], u-a)
      const k = count + start+j
      const inside = v[k+4*n]
      for (let row = 0; row < 4; row++) v[k+n*row] = mix(outer, inside, (row+1)/5)
    }
  }
  return v
}

function parts(head) {
  // The native forked lash strip keeps its own tip ordering. Refitting
  // every tip independently to a narrow eyelid can cross neighbouring forks.
  const out = solver.appearance(head).objs.slice(1).map(o =>
    o.name.startsWith('Lashes_') ? head.model.objs.find(q => q.name === o.name) : o)
  // Closed mouths still need the native enamel and tongue at rest. Wrap
  // already builds the inner wall into the skin, so never double that wall.
  for (const part of head.model.objs) {
    if (part.group === 'lip' && part.name !== 'Mouth_interior' && !out.some(o => o.name === part.name)) out.push(part)
  }
  return out
}

// A traced aperture can be taller than the maximum analytic opening.
// Splitting an asymmetric curve at the parameter midpoint can put two
// neighbouring half-cage samples in reverse X order. Re-sample directly
// on the fitted lip, keeping both corners and the actual midline crossings.
function fitAperture(mesh) {
  const {model, v, f, regions} = mesh
  const {p, oralEdge} = model
  if (!p.lipTrace || p.mouthGap <= .63*p.mouth) return mesh
  const rim = loops(mesh, 'mouth')[0]
  const n = rim.length
  check(oralEdge.length === 108 && [20, 40].includes(n), 'Unexpected mouth chart')

  function split(path) {
    const cx = p.lipShift || 0
    const j = path.findIndex(([x], i) => i > 0 && (x <= cx) !== (path[i-1][0] <= cx))
    check(j > 0, 'The fitted lip does not cross its midline')
    const a = path[j-1], b = path[j]
    const centre = mix(a, b, (cx-a[0])/(b[0]-a[0]))
    return [path.slice(0, j).concat([centre]), [centre, ...path.slice(j)]]
  }

  function sample(path, fraction) {
    const s = [0]
    for (let i = 1; i < path.length; i++) {
      s.push(s.at(-1) + Math.hypot(...path[i].map((x, k) => x-path[i-1][k])))
    }
    const t = fraction*s.at(-1)
    const i = s.findIndex(x => x > t)
    check(i > 0, 'Collapsed fitted lip arc')
    return mix(path[i-1], path[i], (t-s[i-1])/(s[i]-s[i-1]))
  }

  // Face Lab's two corner samples on the analytic cycle are 65 and 11.
  const arc = k => Array.from({length: 55}, (_, i) => oralEdge[(k-i+108)%108])
  const [ul, ur] = split(arc(65))
  const [lr, ll] = split(arc(11))
  const arcs = [ur, lr, ll, ul]
  const out = v.slice()
  rim.forEach((index, i) => {
    const t = 4*i/n
    out[index] = sample(arcs[Math.floor(t)], t%1)
  })
  // Traverse the quads away from the opening. Keep the outer mouth
  // support and deep cavity boundary fixed on both resolutions.
  for (const tag of ['mouth', 'inside']) {
    const faces = f.filter((_, i) => regions[i] === tag)
    const rows = [rim]
    const steps = mesh.level ? 6 : 3
    for (let j = 0; j < steps; j++) {
      const previous = new Set(rows[j-1])
      const ids = rows[j]
      const next = ids.map((a, k) => {
        const b = ids[(k+1)%n]
        const face = faces.find(q => q.includes(a) && q.includes(b) && !q.some(i => previous.has(i)))
        check(face?.length === 4, 'Missing fitted lip quad')
        const i = face.indexOf(a)
        return face[(i+(face[(i+1)%4] === b ? 3 : 1))%4]
      })
      check(new Set(next).size === n, 'Folded fitted lip ring')
      rows.push(next)
    }
    for (let j = 1; j < steps; j++) {
      const u = j/steps
      const t = tag === 'mouth' ? u*(.25+.75*u) : u*(.06+.94*u)
      rows[j].forEach((index, i) => {
        const q = mix(out[rim[i]], v[rows[steps][i]], t)
        if (tag === 'mouth') q[2] += .012*Math.sin(Math.PI*u)
        out[index] = q
      })
    }
  }
  return {...mesh, v: out}
}

function faceMask(head, eye) {
  const keep = new Set(eye ? ['eye', 'lid'] : ['mouth', 'inside'])
  const edges = head.v.map(() => new Set())
  const dist = head.v.map(() => Infinity)
  head.f.forEach((face, f) => face.forEach((i, j) => {
    const k = face[(j+1) % face.length]
    edges[i].add(k)
    edges[k].add(i)
    if (keep.has(head.regions[f])) dist[i] = 0
  }))
  const queue = dist.flatMap((d, i) => d === 0 ? [i] : [])
  for (const i of queue) {
    for (const k of edges[i]) if (dist[k] === Infinity) {
      dist[k] = dist[i]+1
      queue.push(k)
    }
  }
  for (const i of head.neck) dist[i] = Infinity
  return dist.map(d => smooth(1-d/(head.level ? 6 : 3)))
}

function smileParameters(p, lift) {
  const q = {...p}
  if (p.lipTrace) {
    // An explicitly fitted mouth uses two quadratic chains. The engine
    // intentionally ignores the generic smile slider in this mode.
    const flat = p.lipSpan > 0 && p.mouthGap === 0
    if (flat) q.lipSpan = 0
    for (let i = 0; i < 12; i++) {
      const y = 'lipPt' + i + 'Y'
      q[y] = (flat ? 0 : p[y]) + lift * (2*p['lipPt' + i + 'X'])**2
    }
  } else {
    q.smile += lift
    if (q.smile > .044) q.mouth *= 1 + Math.min(.06, q.smile - .044)
  }
  return q
}

// Keep the eye frames and brows in their fitted positions. On very steep
// drawn eyes an independently fitted temple can overlap the outer lid when
// interpolated. Register both lid sheets to the same line between canthi.
function eyelids(head, pose) {
  const rings = loops(head, 'eye')
  const v = head.v.slice()
  const adjacent = v.map(() => new Set())
  for (const f of head.f) f.forEach((i, j) => {
    const k = f[(j+1) % f.length]
    adjacent[i].add(k)
    adjacent[k].add(i)
  })
  const amount = smooth((pose.model.p.blink-head.model.p.blink)/(1-head.model.p.blink))
  for (let side = 0; side < 2; side++) {
    const wall = rings[side], rim = rings[2+side], support = rings[4+side]
    const n = rim.length, inner = n-n/9, outer = n*7/18
    const a = v[rim[inner]], b = v[rim[outer]]
    for (const row of [wall, rim]) {
      for (let i = 0; i <= n/2; i++) {
        const up = row[(inner+i) % n], lo = row[(inner-i+n) % n]
        const centre = mix(pose.v[up], pose.v[lo], .5)
        const y = mix(a, b, (centre[0]-a[0])/(b[0]-a[0]))[1]
        const dy = .8*amount*(y-centre[1])
        for (const j of [up, lo]) {
          v[j] = pose.v[j].slice()
          v[j][1] += dy
        }
      }
    }
    // In the subdivided cage an extra row separates each of these loops.
    if (head.level) for (const [r, s] of [[wall, rim], [rim, support]]) {
      r.forEach((j, k) => {
        for (const i of adjacent[j]) if (adjacent[s[k]].has(i)) v[i] = mix(v[j], v[s[k]], .5)
      })
    }
  }
  return {...head, v, model: pose.model}
}

function closeLashes(head, part, blink) {
  const rim = loops(head, 'eye')[part.side > 0 ? 2 : 3]
  const a = head.v[rim[rim.length*8/9]], b = head.v[rim[rim.length*7/18]]
  const amount = (blink-head.model.p.blink)/(.98-head.model.p.blink)
  // Compress the fitted strip in its own canthus frame. Keep thickness
  // and the original lash ordering, including pointed and forked tips.
  return part.v.map(q => {
    const u = (q[0]-a[0])/(b[0]-a[0])
    const line = mix(a,b,u)
    const y = line[1] - .4*head.model.p.eyeH*u*(1-u)
    return head.world(mix(q, [q[0], y+.08*(q[1]-y), line[2]+.25*(q[2]-line[2])+.024], amount))
  })
}

function pose(head, settings, eye, mask) {
  const m = lab.build(settings, head.model.palette, eye ? null : head.model)
  // Fix adaptive temple reductions across the neutral and all variants.
  const low = solver.fitLow(m, head.info.reduce ? 'fixed' : 'adaptive')
  const q = fitAperture(head.level ? solver.refit(solver.subdivide(low, head.torso.binding)) : low)
  check(q.v.length === head.v.length && q.f.length === head.f.length &&
    q.f.every((face, i) => face.every((v, j) => v === head.f[i][j])), 'Expression changed fitted head topology')
  if (eye && m.p.blink > head.model.p.blink) return eyelids(head, q)
  const v = head.v.map((p, i) => mask[i] ? mix(p, q.v[i], mask[i]) : p)
  return {...head, v, model: m}
}

function measure(mesh, positions) {
  const eyes = loops(mesh, 'eye').slice(2, 4)
  const lip = loops(mesh, 'mouth')[0]
  const mm = x => +((x * 1000).toFixed(5))
  const at = i => positions[lip[i]][1]
  const n = lip.length
  function span(ring) {
    const points = ring.map(i => positions[i])
    const x = points.map(v => v[0])
    const mid = .5*(Math.max(...x) + Math.min(...x))
    const y = []
    points.forEach((a, i) => {
      const b = points[(i+1)%points.length]
      if ((a[0] <= mid) !== (b[0] <= mid)) y.push(mix(a, b, (mid-a[0])/(b[0]-a[0]))[1])
    })
    check(y.length >= 2, 'Missing expression section')
    return mm(Math.max(...y)-Math.min(...y))
  }
  return {
    eye_aperture_mm: eyes.map(span),
    mouth_gap_mm: span(lip),
    corner_height_mm: [mm(at(n/4)-at(0)), mm(at(3*n/4)-at(0))]
  }
}

function expressions(input, stage = 'final', scope = 'head', options = {}, fitted = null) {
  check(input?.format === 'face-lab/v1', 'Expected a solved face-lab/v1 fit')
  check(['low', 'final'].includes(stage) && ['head', 'body'].includes(scope), 'Expected low/final and head/body')
  const settings = controls(options)
  const source = fitted || fit(input, stage)
  check(Boolean(source.level) === (stage === 'final'), 'Fitted stage mismatch')
  const mesh = scope === 'body' ? connect(source) : source
  const index = mesh.headIndex ?? source.v.map((_, i) => i)
  const skin = solver.appearance(mesh).objs[0]
  const head = fitAperture(source)
  const basis = mesh.positions.slice()
  const adaptation = {same_topology: true, fitted: measure(mesh, basis), changed_vertices: 0, peak_mm: 0}
  if (source !== head) {
    adaptation.method = 'Resampled the fitted lip arcs and redistributed the surrounding quad strips'
    head.v.forEach((v, i) => {
      if (source.v[i] === v) return
      const j = index[i]
      const target = head.world(v)
      const moved = Math.hypot(...target.map((x, k) => x-basis[j][k])) * 1000
      if (moved > 1.e-7) adaptation.changed_vertices++
      adaptation.peak_mm = Math.max(adaptation.peak_mm, moved)
      basis[j] = target
    })
  }
  adaptation.adapted = measure(mesh, basis)
  const convert = obj => {
    const rim = head.model.rims[obj.side > 0 ? 1 : 0]
    const points = obj.group === 'white' ? seatCup(obj.v, rim, loops(head, 'eye')[0].length) : obj.v
    return points.map(head.world)
  }
  const attachments = parts(head)
  const objects = [skin, ...attachments].map(({name, group, v, f, c, uv, side}, i) => ({
    name, group, v: i ? convert({v, group, side}) : basis, f, c, uv, shapes: {}
  }))
  objects[0].regions = mesh.regions
  const report = {before: adaptation.adapted, after: {}, requested: settings, skin_adaptation: adaptation}
  const data = {stage, scope, objects, neck: mesh.neck, paths: mesh.paths, shapes: [],
                expression_report: report, attribution: credit}
  if (scope === 'body' && mesh.binding?.rest) {
    const {joints, weights} = rig.bind(mesh)
    data.rig = {joints, weights}
  }
  if (!settings.expressions) return data
  const p = head.model.p
  const eyes = faceMask(head, true)
  const mouth = faceMask(head, false)
  function add(name, model, eye, weight = null) {
    const source = new Map(parts(model).map(part => [part.name, part]))
    const vertices = basis.slice()
    for (let i = 0; i < head.v.length; i++) {
      if (model.v[i] === head.v[i]) continue
      const a = index[i]
      const q = head.world(model.v[i])
      vertices[a] = weight ? mix(vertices[a], q, weight(head.v[i])) : q
    }
    if (!vertices.some((q, i) => q.some((x, j) => Math.abs(x-basis[i][j]) > 1.e-8))) return
    objects[0].shapes[name] = vertices
    // One rigid translation per optical stack. Independently projecting
    // the iris, pupil and highlight onto the folded lid destroys layer gaps.
    const optical = new Map()
    if (eye) for (const part of attachments) {
      if (!['iris', 'pupil', 'glint'].includes(part.group)) continue
      const next = source.get(part.name)
      check(next?.v.length === part.v.length, 'Optical layer changed vertex count')
      let offset = optical.get(part.side) ?? 0
      for (let i = 0; i < part.v.length; i++) offset = Math.min(offset, next.v[i][2]-part.v[i][2])
      optical.set(part.side, offset)
    }
    for (const obj of objects.slice(1)) {
      if (eye !== (obj.group !== 'lip') || obj.name.startsWith('Brows_')) continue
      const part = source.get(obj.name)
      check(part && part.v.length === obj.v.length, 'Expression attachment vertex count changed')
      const base = attachments.find(item => item.name === obj.name)
      let target
      if (name === 'Blink' && obj.name.startsWith('Lashes_')) {
        target = closeLashes(head, base, settings.blink)
      } else if (['iris', 'pupil', 'glint'].includes(part.group)) {
        const dz = optical.get(part.side)*head.scale
        target = obj.v.map(([x, y, z]) => [x, y, z+dz])
      } else {
        target = convert(part)
      }
      obj.shapes[name] = weight ? target.map((q, i) => mix(obj.v[i], q, weight(part.v[i]))) : target
    }
    data.shapes.push(name)
    report.after[name] = measure(mesh, vertices)
  }
  if (settings.blink > p.blink) add('Blink', pose(head, {...p, blink: settings.blink}, true, eyes), true)
  if (p.blink > .01) add('Eyes_Open', pose(head, {...p, blink: 0}, true, eyes), true)
  if (settings.smile || settings.corner) {
    const lift = Math.max(settings.smile, settings.corner)
    const smile = pose(head, smileParameters(p, lift), false, mouth)
    // An open analytic mouth needs room for the rolled inner lip as the
    // corner rises. Stay within the useful interval of the limited target.
    const gain = !p.lipTrace && p.mouthGap > 0 ? .75 : 1
    if (settings.smile) add('Smile', smile, false, () => gain * settings.smile/lift)
    if (settings.corner) for (const side of [1, -1]) {
      const amount = v => gain * settings.corner/lift * smooth(side*(v[0] - (p.lipShift || 0))/(.4*p.mouth))
      add(side === 1 ? 'Mouth_Corner_L' : 'Mouth_Corner_R', smile, false, amount)
    }
  }
  if (settings.mouthGap > p.mouthGap) {
    add('Mouth_Open', pose(head, {...p, mouthGap: settings.mouthGap}, false, mouth), false)
  }
  if (p.mouthGap > .001) add('Mouth_Close', pose(head, {...p, mouthGap: 0}, false, mouth), false)
  for (const o of objects) for (const key of Object.values(o.shapes)) {
    check(key.length === o.v.length && key.every(q => q.length === 3 && q.every(Number.isFinite)),
          'Invalid expression coordinates')
  }
  return data
}

module.exports = {expressions}
async function main() {
  const [source, dest, stage, scope, options, file, rigMode, ...rest] = process.argv.slice(2)
  check(!rest.length && (file === undefined || file === 'portrait.glb') &&
    (rigMode === undefined || rigMode === 'static'), 'Expected portrait.glb and optional static')
  check(!file || !fs.existsSync(file), 'Portrait GLB already exists')
  const input = JSON.parse(fs.readFileSync(source, 'utf8').replace(/^\uFEFF/, ''))
  const data = expressions(input, stage, scope, options ? JSON.parse(options) : {})
  if (rigMode === 'static') delete data.rig
  const binary = file ? await require('./glb.cjs').glb(data) : null
  fs.writeFileSync(dest, JSON.stringify(data), {flag: 'wx'})
  if (binary) fs.writeFileSync(file, binary, {flag: 'wx'})
  console.log(JSON.stringify({stage, scope, shapes: data.shapes, ...data.expression_report}))
}

if (require.main === module) main().catch(error => {
  console.error(error.code ? 'Could not read fit or write new expression file' : error.message)
  process.exitCode = 1
})
