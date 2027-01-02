'use strict'
// Morpheion adapter. The pinned third-party solver reads no project paths.
const fs = require('node:fs')
const {fit, lab, save, compile} = require('./Engine/face.cjs')
const agent = require('./Engine/agent.cjs')
const kit = require('./Wrap/fit.cjs')
const write = (file, data) => fs.writeFileSync(file, data, {flag:'wx'})
const json = (file, value) => write(file, JSON.stringify(value, (k,v) => {
  if (typeof v === 'number' && !Number.isFinite(v)) throw Error('Nonfinite fit measurement ' + k)
  return v
}, 2))
const read = file => JSON.parse(fs.readFileSync(file, 'utf8'))
const {hypot, max, min, acos, PI} = Math
const sub = (a,b) => a.map((x,i) => x-b[i])
function railStats(mesh, ids) {
  const points = ids.map(i => mesh.positions[i])
  const tangents = points.slice(1).map((p,i) => sub(p,points[i]))
  const lengths = tangents.map(t => hypot(...t))
  if (min(...lengths) < 1e-10) throw Error('Collapsed jaw edge')
  const turns = tangents.slice(1).map((v,i) => {
    const dot = v.reduce((s,x,k) => s+x*tangents[i][k],0)
    return acos(max(-1,min(1,dot/(lengths[i]*lengths[i+1]))))*180/PI
  })
  const ratios = lengths.slice(1).map((x,i)=>max(x/lengths[i],lengths[i]/x))
  return {edges:lengths.length, maxTurnDeg:max(...turns), maxStepRatio:max(...ratios),
          meanTurnDeg:turns.reduce((a,b)=>a+b,0)/turns.length,
          peakVertex:ids[turns.indexOf(max(...turns))+1]}
}
function inspect(mesh) {
  if (!mesh.positions.every(v => v.length===3 && v.every(Number.isFinite)) ||
      !mesh.f.every(f => f.length===4 && new Set(f).size===4 && f.every(i=>mesh.positions[i])))
    throw Error('Invalid fitted quad mesh')
  const jaw = mesh.paths.filter(p=>p[0]==='jaw').slice(-2)
  if (jaw.length!==2) throw Error('Missing paired jaw rails')
  return {vertices:mesh.positions.length,quads:mesh.f.length,neck:mesh.neck.length,
          jawInner:railStats(mesh,jaw[0][1]),jawOuter:railStats(mesh,jaw[1][1])}
}
function observation(roi) {
  const data = fs.readFileSync('face.rgba')
  const [x,y,width,height] = roi
  if (width*height*4!==data.length) throw Error('Incomplete crop')
  // Keep the frame in original pixels. Bound the symmetry search on wide art.
  const factor = Math.min(1,640/width,1000/height)
  const w=Math.max(64,Math.round(width*factor)), h=Math.max(42,Math.round(height*factor))
  let pixels=data
  if (factor<1) {
    pixels=Buffer.alloc(w*h*4)
    for (let j=0;j<h;j++) for (let i=0;i<w;i++) {
      const k=4*(Math.floor((j+.5)*height/h)*width+Math.floor((i+.5)*width/w))
      pixels.writeUInt32LE(data.readUInt32LE(k),4*(j*w+i))
    }
  }
  const result = fit.estimate({data:pixels,width:w,height:h},{x,y,w:width,h:height})
  const draft = {format:'face-landmarks/v1',palette:result.palette,points:result.pts}
  json('Draft.json',draft)
  return {job:draft,weak:result.weak}
}

async function run() {
  const config = read('input.json')
  const {job,weak} = config.roi ? observation(config.roi) : {job:config.job,weak:false}
  const solved = job.format==='face-lab/v1'
  let report
  if (solved) {
    const {mesh} = compile(job)
    fs.mkdirSync('face')
    write('face/Fit.json',save.preset(mesh))
    write('face/Fit.glb',save.glb(mesh,save.variants(mesh,lab)))
    write('face/Preview.png',require('./Engine/preview.cjs')(mesh))
    const clamped=Object.keys(job.parameters).filter(k=>Math.abs(mesh.p[k]-job.parameters[k])>1e-8)
    const cheekCheck=agent.cheekCheck(mesh)
    const warnings=[]
    if (clamped.length) warnings.push('parameters_adjusted')
    if (cheekCheck.maxSag>.009) warnings.push('check_cheek_sag')
    report = {warnings,source:'solved',clamped,cheekCheck}
    json('face/Report.json',report)
  } else {
    report = agent.run(job,'face')
  }
  const face = read('face/Fit.json')
  const input = {...face,topology:config.topology}
  const low = kit.fit(input,'low')
  const subdivided = kit.solver.subdivide(low,kit.binding)
  const plain = inspect(subdivided)
  const reference = subdivided.positions.map(p=>p.slice())
  const final = kit.fit(input,'final')
  const stats = {low:inspect(low),subdivided:plain,final:inspect(final)}
  if (JSON.stringify(subdivided.f)!==JSON.stringify(final.f)) throw Error('Refit changed quad connectivity')
  const delta=reference.map((p,i)=>1000*hypot(...sub(p,final.positions[i]))).sort((x,y)=>x-y)
  stats.refit = {sameFaces:true,movedPoints:delta.filter(x=>x>1e-5).length,
                 p95ShiftMm:delta[Math.floor(.95*delta.length)],maxShiftMm:delta.at(-1)}
  for (const [tag,model] of [['low',low],['final',final]]) {
    write('face/'+tag+'.obj',kit.solver.obj(model))
    write('face/'+tag+'.glb',await kit.glb(model))
  }
  json('face/Topology.json',stats)
  const predicted = job.points ? fit.evaluate(job.points,lab.limit(face.parameters)).proj : {}
  const display = {points:predicted,links:lab.lipLinks,lines:report.lines||{},jaw:[],profile:[]}
  const frame=job.points && fit.transform(job.points)
  if (frame && report.after?.jawDxPx) display.jaw = (job.jawline||[]).map((p,i)=>{
    const [u,v]=frame.unmap(p)
    return frame.map([u+report.after.jawDxPx[i]/frame.W,v])
  })
  if (job.profile && report.after?.profileDxPx) {
    display.profile=(job.silhouette||[]).map(([x,y],i)=>{
      const dx=report.after.profileDxPx[i]
      return Number.isFinite(dx)?[x+dx,y]:null
    })
  }
  json('face/Overlay.json',display)
  const warnings = [...report.warnings]
  if (weak) warnings.push('weak_image_landmarks')
  if (config.roi) warnings.push('confirm_image_landmarks')
  if (config.roi) fs.writeFileSync('face/Report.json',JSON.stringify({...report,warnings},null,2))
  console.log(JSON.stringify({stats,warnings}))
}
run().catch(e=>{ console.error(e.publicReason||e.message);process.exitCode=1 })
