'use strict'
// The parent stages bounded JSON and decoded pixels in a private working directory.
// Only the installed fitting modules run here. No command names or paths come from input.
const fs = require('node:fs')
const kit = require('./Wrap/fit.cjs')
const {save} = require('./Engine/face.cjs')
const {rig, solver, bodyFit, classic} = kit
const engine = require('./Wrap/standing.js')(bodyFit, rig, solver)
const reader = require('./Wrap/silhouette.js')()
const poseReader = require('./Wrap/pose.js')()

function requireInput(ok, message) {
  if (!ok) throw Error(message)
}
function object(value) {
  return value && typeof value === 'object' && !Array.isArray(value)
}
function keys(row, allowed, label) {
  requireInput(object(row) && Object.keys(row).every(name => allowed.includes(name)), 'Invalid ' + label)
}
function write(name, data) {
  fs.writeFileSync('result/' + name, data, {flag:'wx'})
}
function json(name, data) {
  write(name + '.json', JSON.stringify(data, null, 2) + '\n')
}

function measure(job) {
  const observations = {}, detection = {}, images = {}, guides = {}
  keys(job.observations, ['front','side'], 'observations')
  for (const view of ['front','side']) {
    const raw = job.observations[view]
    let image
    if (job.images[view]) {
      const [width, height] = job.images[view]
      const data = fs.readFileSync(view + '.rgba')
      requireInput(width * height * 4 === data.length, 'Image and pixels do not agree')
      image = images[view] = {width, height, data}
      if (view === 'side' && job.profile_left) image.direction = -1
      if (job.poses[view]) {
        requireInput(!raw, 'Use landmarks or observations, not both for a single view')
        const predictions = Array.isArray(job.poses[view]) ? job.poses[view] : [job.poses[view]]
        for (const pred of predictions) {
          keys(pred, ['layout','points','width','height'], 'pose fields')
          requireInput(Array.isArray(pred.points) && pred.points.every(p => p === null ||
            (Array.isArray(p) && (p.length === 2 || (p.length === 3 && p[2] >= 0 && p[2] <= 1)))),
            'Expected nullable landmark pairs with optional confidence between 0 and 1')
        }
        const {guide, hints} = poseReader.combine(image, predictions)
        image.hints = hints
        image.hands = guide.hands
        guides[view] = guide
      }
    }
    if (raw === undefined && !image) continue
    if (raw !== undefined) {
      keys(raw, ['points','widths','width','height','direction','curves','covered','hands'], view + ' observation fields')
      requireInput(object(raw.points) && (raw.widths === undefined || object(raw.widths)), 'Expected named body measurements')
      for (const k of ['width','height']) if (k in raw)
        requireInput(Number.isInteger(raw[k]) && raw[k] > 0 && raw[k] <= 100000, 'Invalid observation size')
      for (const row of Object.values(raw.curves ?? {})) keys(row, ['points','enabled','locked'], 'guide fields')
    }
    const source = raw ?? reader.observe(image, view)
    if (guides[view]) source.hands = guides[view].hands
    const obs = engine.clean(source, view)
    if (view === 'side' && job.profile_left) obs.direction = -1
    if (image) {
      for (const k of ['width','height']) {
        requireInput(!obs[k] || obs[k] === image[k], 'Observation dimensions differ from the cropped image')
        obs[k] = image[k]
      }
      if (!obs.curves || !obs.covered) {
        const mask = reader.segment(image)
        obs.curves ??= engine.curves.trace(obs, view, mask)
        obs.covered ??= engine.curves.detect(obs, view, image, mask)
      }
    }
    if (raw && obs.width && obs.height) {
      requireInput(Object.values(obs.points).every(([x,y]) =>
        x >= 0 && y >= 0 && x <= obs.width && y <= obs.height), 'Landmark outside image')
    }
    observations[view] = engine.clean(obs, view)
    detection[view] = {method:raw ? 'provided' : source.method, warnings:source.warnings ?? []}
    if (guides[view]) {
      const {conflicts, uncertain} = guides[view]
      Object.assign(detection[view], {conflicts, uncertain})
    }
  }
  requireInput(observations.front, 'Curve fitting requires front observations or a standing front image')
  json('Observations', observations)
  if (Object.keys(guides).length) json('PoseGuide', guides)
  return {observations, detection, images}
}

function verifySkin(skin, mesh) {
  const count = skin.joints.length
  requireInput(count > 0 && skin.weights.length === mesh.positions.length, 'Missing body weights')
  for (const row of skin.weights) {
    const total = row.reduce((sum, pair) => sum + pair[1], 0)
    requireInput(row.length >= 1 && row.length <= 4 && Math.abs(total - 1) < 1e-6 &&
      row.every(([i, w]) => Number.isInteger(i) && i >= 0 && i < count && w > 0), 'Invalid body weights')
  }
  return count
}

async function deliver(stage, head, job, solved, views) {
  const mesh = kit.connect(head)
  const out = stage + '/'
  fs.mkdirSync('result/' + stage)
  requireInput(mesh.positions.every(p => p.every(Number.isFinite)) && mesh.f.every(f =>
    f.length === 4 && f.every(i => Number.isInteger(i) && i >= 0 && i < mesh.positions.length)),
    'Unexpected fitted mesh')
  write(out + 'Body_Fitted.obj', solver.obj(mesh))
  write(out + 'Body_Fitted.glb', await kit.glb(mesh))
  const info = {
    vertices:mesh.positions.length, quads:mesh.f.length, neck_vertices:mesh.neck.length,
    dimensions:bodyFit.dimensions(mesh), applied:head.bodyParams ?? (views ? bodyFit : classic).defaults,
    adjusted:!!head.adjusted, added_loops:head.loops ?? {arm:0, leg:0},
    rest_needs_review:views ? views.report[stage].restNeedsReview : bodyFit.unsafe(mesh)
  }
  if (views) {
    const skin = rig.bind(mesh)
    info.joints = verifySkin(skin, mesh)
    if (job.rigged) write(out + 'Body_Rigged.glb', await kit.glb(mesh, skin))
    for (const [view, obs] of Object.entries(views.observations)) {
      const pose = view === 'front' ? solved.pose : solved.sidePose
      const camera = views.report[stage].projections[view]
      if (obs.width && obs.height) {
        const masks = reader.compare(rig.preview(mesh, skin, pose), view, obs, camera, views.images[view])
        views.report[stage].views[view].silhouetteIoU = masks.iou
        if (stage === 'final') {
          const filtered = engine.curves.filter(engine.clean(obs, view))
          write(view + '.svg', reader.overlay(filtered, camera, masks))
        }
      }
      if (job.rigged) {
        const {transforms} = rig.evaluate(skin, pose)
        write(out + (view === 'front' ? 'Body_Posed.glb' : 'Body_Profile.glb'),
          await kit.glb(mesh, {...skin, transforms}))
      }
    }
  }
  return info
}

async function run() {
  requireInput(process.argv[2] === 'input.json' && process.argv[3] === 'result', 'Use the portrait body adapter')
  const job = JSON.parse(fs.readFileSync('input.json', 'utf8'))
  const curve = job.method === 'curve'
  requireInput(curve || job.method === 'classic', 'Unknown fitting method')
  const low = kit.prepare({...job.face, topology:curve ? job.topology : undefined})
  const face = JSON.parse(save.preset(low.model))
  fs.mkdirSync('result')
  let views, cage, head, solved
  if (curve) {
    views = measure(job)
    const options = {body:job.params, stance:job.stance, lock:job.lock, lockPose:job.lock_pose}
    const fit = engine.run(low, views.observations, options)
    solved = {...face, ...fit.settings}
    views.report = {...fit.report, detection:views.detection}
    cage = fit.cage
    head = fit.head
  } else {
    solved = {...face, body:job.params}
    cage = classic.fit(low, job.params, 'low')
    head = classic.fit(low, job.params, 'final')
  }
  json('Fit', solved)
  const stages = {}
  for (const [name, model] of [['low', cage], ['final', head]])
    stages[name] = await deliver(name, model, job, solved, views)
  if (curve) json('StandingReport', views.report)
  json('BodyReport', {method:job.method, rigged:job.rigged, inputs:job.inputs,
    height_mode:job.params.heightCm ? 'specified' : 'relative',
    requested:solved.body, stages, pixel_provenance:'FITTED'})
  process.stdout.write(JSON.stringify({method:job.method, stages:Object.keys(stages)}))
}
run().catch(error => {
  console.error(error.code ? 'Body input or output is inaccessible' : error.message)
  process.exitCode = 1
})
