/** Boot the installed DSH Web host on loopback under an empty home. Offline delegation fixture, no model account. */
import assert from 'node:assert/strict'
import { mkdtemp, mkdir, rm, realpath, writeFile, readFile, copyFile } from 'node:fs/promises'
import { randomUUID } from 'node:crypto'
import { homedir } from 'node:os'
import { join, dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const host = process.env.DSH_INSTALL || resolve(dirname(process.execPath),'../lib/node_modules/@deepseek-ai/dsh')
const pkg = '@local/dsh-morpheion-agentkit'
const input = process.argv[2] ? resolve(process.argv[2]) : join(here,'dist','dsh-morpheion-agentkit-'+JSON.parse(await readFile(join(here,'package.json'))).version+'.tgz')
// DSH mounts a private /tmp for each Bash execution. Use a disposable home like a real profile.
const dir = await mkdtemp(join(homedir(),'.dsh-morpheion-agentkit-test-'))
const work = join(dir,'project')
const home = join(dir,'home')
const profile = join(home,'profiles','probe')
const archive = join(dir,'morpheion-agentkit.tgz')
const installed = join(profile,'node_modules',pkg)
const handles = []
let boot
try {
  await mkdir(work)
  const config = join(homedir(),'.config/dsh-morpheion-agentkit/runtime.json')
  const overrides = await readFile(config,'utf8').catch(err => {
    if(err.code!=='ENOENT') throw err
    return '{}'
  })
  const {BLENDER,MORPHEION_AGENTKIT_PYTHON} = JSON.parse(overrides)
  await mkdir(join(dir,'.config/dsh-morpheion-agentkit'),{recursive:true})
  await writeFile(join(dir,'.config/dsh-morpheion-agentkit/runtime.json'),JSON.stringify({BLENDER,MORPHEION_AGENTKIT_PYTHON}))
  await mkdir(profile,{recursive:true})
  await copyFile(input,archive)
  await writeFile(join(profile,'pnpm-workspace.yaml'),'packages: ["."]\nnodeLinker: hoisted\nautoInstallPeers: false\n')
  await writeFile(join(profile,'package.json'),JSON.stringify({
    name:'dsh-morpheion-agentkit-probe',private:true,dependencies:{},
    dsh:{profile:{bundles:['@deepseek-ai/dsh-base','@deepseek-ai/dsh-web-app']}}
  }))
  process.chdir(work)
  for(const key of Object.keys(process.env)) if(!['PATH','LANG','TERM','BLENDER','MORPHEION_AGENTKIT_PYTHON'].includes(key)) delete process.env[key]
  Object.assign(process.env,{HOME:dir,DSH_HOME:home,npm_config_offline:'true',npm_config_ignore_scripts:'true',XDG_CONFIG_HOME:join(dir,'config')})
  const {runProfile} = await import(join(host,'lib/profile-boot.js'))
  const {createLaunchEnvironmentSnapshot} = await import(join(host,'node_modules/@deepseek-ai/dsh-launch-environment/lib/index.js'))
  boot = await runProfile({profile:'probe',patchFiles:[],args:['--no-open','--host','127.0.0.1','--port','0'],
    environment:createLaunchEnvironmentSnapshot([{source:'process',values:process.env}])})
  const {ctx} = boot
  assert.ok(!(await ctx.agentPresets.list()).some(p=>p.id==='morpheion-agentkit'))
  const info = await ctx.pluginManager.inspect(archive)
  assert.equal(info.status,'accepted')
  assert.equal(info.kind,'tarball')
  const added = await ctx.pluginManager.installBundle(archive)
  assert.equal(added.application,'applied',JSON.stringify(added).slice(0,1500))
  assert.equal(added.bundle,pkg)
  assert.ok((await realpath(installed)).startsWith(profile+'/'))
  const manifest = JSON.parse(await readFile(join(profile,'package.json')))
  assert.ok(manifest.dependencies[pkg].startsWith('file:'))
  assert.ok(manifest.dsh.profile.bundles.includes(pkg))
  const preset = (await ctx.agentPresets.list()).find(p=>p.id==='morpheion-agentkit')
  assert.ok(preset && !preset.broken,preset?.broken)
  const {LlmAdapter}=await import(join(host,'node_modules/@deepseek-ai/dsh-llm/lib/index.js'))
  // Real DSH activations with a local deterministic response and no network credentials.
  const requests=[]
  class Offline extends LlmAdapter {
    async *stream({model,tools,messages}){
      requests.push({model, tools:tools?.map(t=>t.name),messages:JSON.stringify(messages)})
      const text='done'
      yield {type:'block-start',index:0,blockType:'text'}
      yield {type:'text-delta',index:0,text}
      yield {type:'block-end',index:0,block:{type:'text',text}}
      yield {type:'finish',reason:{kind:'stop'}}
    }
  }
  const offline={provider:'morpheion-offline',model:'fixture'}
  const unregister=ctx.llm.registerAdapter([offline.provider],new Offline())
  const delegation=['subagent','subagent_fork','list_subagent_models','list_agents','send_message','wait_agent']
  let standardDelegation
  async function open(agentPreset){
    const handle = await ctx.agents.create({
      sessionId:'morpheion-agentkit-test-'+randomUUID(),meta:{cwd:work,agentPreset},
      setup:async c=>{await ctx.agentPresets.mount(c,agentPreset)}
    })
    handles.push(handle)
    const {agent} = handle
    agent.model.select(offline)
    const tools=ctx.tools.getAll(agent)
    const names=tools.map(t=>t.name)
    // Compare mounted definitions, including spawn model selection and fork inheritance.
    assert.ok(!names.includes('interrupt_agent'))
    const contract=delegation.map(name=>{
      const matches=tools.filter(t=>t.name===name)
      assert.equal(matches.length,1,agentPreset+' · '+name)
      const [tool]=matches
      return {name,description:tool.description,parameters:tool.parameters}
    })
    if(agentPreset==='standard') standardDelegation=contract
    else assert.deepEqual(contract,standardDelegation)
    assert.equal(names.filter(n=>n.startsWith('morpheion_agentkit_')).length,agentPreset==='morpheion-agentkit'?6:0)
    if(agentPreset==='morpheion-agentkit'){
      for(const name of ['read','read_image','write','edit','apply_patch','glob','grep','bash','job_list','job_output',
        'job_kill','skill','present','todo_write','ask_user_question']) assert.ok(names.includes(name),name)
    }
    return async (name,args={})=>{
      const b=await ctx.tools.execute({agent,signal:AbortSignal.timeout(30000),calls:[
        {type:'tool-call',id:randomUUID(),name,arguments:JSON.stringify(args)}
      ]})
      const r=b.results[0].result
      if(r.isError) throw Error(name+' '+r.error.message)
      return name.startsWith('morpheion_agentkit_') ? JSON.parse(r.value) : r.value
    }
  }
  const standard=await open('standard')
  const call=await open('morpheion-agentkit')
  const inventory=await call('list_agents')
  assert.equal(inventory.running,0)
  assert.equal(inventory.limit,(await standard('list_agents')).limit)
  const routes=await call('list_subagent_models')
  assert.equal(routes,await standard('list_subagent_models'))
  assert.ok(routes.includes(offline.provider))
  async function verifyChild(name,marker) {
    for(let n=0;n<150;n++){
      const view=await call('list_agents')
      const request=requests.find(r=>r.messages.includes(marker))
      if(request && !view.running && view.agents.some(a=>a.name===name && a.status==='inactive')){
        assert.equal(request.model,offline.model)
        assert.equal(request.tools.filter(t=>t.startsWith('morpheion_agentkit_')).length,6)
        return
      }
      await new Promise(done=>setTimeout(done,100))
    }
    assert.fail('Offline child did not process the expected request: '+name)
  }
  for(const [tool,name] of [['subagent','probe-one'],['subagent_fork','probe-two']]){
    const prompt='Check local fixture '+name
    const reply=await call(tool,{description:'Check local fixture',name,prompt})
    assert.equal(reply.name,name)
    await verifyChild(name,prompt)
  }
  const followup='Check fixture follow-up'
  const message=await call('send_message',{agent:'probe-one',message:followup})
  assert.ok(message.messageId)
  await verifyChild('probe-one',followup)
  assert.equal(typeof (await call('wait_agent',{timeout_ms:10000})).timedOut,'boolean')
  unregister()
  const skill=await call('skill',{name:'morpheion-agentkit-modeling'})
  assert.ok(JSON.stringify(skill).includes('morpheion_agentkit_execute'))
  const guard = await call('morpheion_agentkit_plan',{task:'guard',query:'轮廓'})
  const source = join(installed,'runtime/studio/samples/shell.json')
  const initial = await call('morpheion_agentkit_execute',{argv:['outline','--fit',source]})
  const shape = initial.model_results
  await writeFile('reference.json',JSON.stringify(shape))
  shape.silhouette.model_front[2][2] += 2
  await writeFile('shifted.json',JSON.stringify(shape))
  const fail = await call('morpheion_agentkit_execute',{task:'guard',item:guard.current_items[0].id,
    argv:['outline','shifted.json','--target','reference.json','--tolerance','.2','--next']})
  assert.equal(fail.exit_code,2)
  assert.equal(fail.model_results.measurement_diagnosis.model_steps[0].model_rule,'outline')
  await assert.rejects(call('morpheion_agentkit_review',{task:'guard',item:guard.current_items[0].id,state:'已复测',
    evidence:[fail.full_result],note:'应当拒绝'}),/实测/)
  assert.equal((await call('morpheion_agentkit_status',{task:'guard'})).item_name[0].model_status,'未通过')
  const task='knob'
  const query='袖口穿手，黑线'
  assert.ok((await call('morpheion_agentkit_search',{query:'减面'})).model_tools['mesh --lod'])
  for(const query of ['曲面','curvature','zebra','光顺','inspect_surface.scan']){
    const entry=await call('morpheion_agentkit_search',{query})
    assert.ok(entry.model_tools['surface-scan'],query)
    assert.equal(entry.recommended_tool,'surface-scan')
    assert.equal(entry.example_argv[0],'surface-scan')
  }
  for(const query of ['曲面 光顺 zebra','曲面 光顺 zebra curvature']){
    const entry=await call('morpheion_agentkit_search',{query})
    assert.equal(entry.search_ranking[0],'surface-scan')
    assert.ok(entry.model_tools['surface-scan'])
  }
  await assert.rejects(call('morpheion_agentkit_execute',{argv:['sculpt','','head']}),/exit_code.*1/)
  const characterTerms=['原画拟合','全身反求','眼口拓扑','表情键']
  for(const query of characterTerms){
    const entry=await call('morpheion_agentkit_search',{query})
    assert.ok(entry.model_tools['generate character'],query)
    assert.equal(entry.recommended_tool,'generate character',query)
    assert.deepEqual(entry.example_argv,['generate','character','--output','actor-01','--draft'],query)
  }
  for(const query of ['generate character',characterTerms.join(' ')]){
    const help=await call('morpheion_agentkit_search',{query,help:true})
    assert.equal(help.tool,'generate character',query)
    assert.ok(help.usage.some(line=>line.includes('--body-front') && line.includes('--body-side')),query)
    assert.ok(help.usage.some(line=>line.includes('--reuse') && line.includes('--params')),query)
  }
  const rulersSearch=await call('morpheion_agentkit_search',{query:'头坯 标尺'})
  assert.equal(rulersSearch.recommended_tool,'generate head')
  assert.equal(rulersSearch.example_argv[2],'--fit-view')
  const earHelp=await call('morpheion_agentkit_search',{query:'精灵耳',help:true})
  assert.ok(earHelp.ear_controls.includes('--ear-outline'))
  const earSearch=await call('morpheion_agentkit_search',{query:'飞机耳'})
  assert.deepEqual(earSearch.example_argv,['generate','head','--list-ears'])
  const surfaceHelp=await call('morpheion_agentkit_search',{query:'曲面',help:true})
  assert.ok(surfaceHelp.model_usage.includes('--roi-box') && surfaceHelp.model_usage.includes('--maps'))
  const guide=await call('morpheion_agentkit_search',{query:'blender',help:true})
  assert.equal(guide.topic,'blender')
  assert.equal((await call('morpheion_agentkit_search',{query:'inspect --delivery',help:true})).tool,'inspect --delivery')
  await assert.rejects(call('morpheion_agentkit_search',{query:'inspect --delivery --list',help:true}))
  assert.equal((await call('morpheion_agentkit_status')).image_context.max_images,50)
  assert.equal((await call('morpheion_agentkit_plan',{query,task})).current_items.length,2)
  assert.equal((await call('morpheion_agentkit_plan',{query,task})).total_count,2)
  assert.equal((await call('morpheion_agentkit_plan',{query:"旋钮放样 '$(touch INJECTED)'",preview:true})).acceptance,0)
  assert.equal((await call('morpheion_agentkit_status',{})).task_exists,false)
  const {existsSync}=await import('node:fs')
  assert.ok(!existsSync('INJECTED'))
  await writeFile('knob.json',JSON.stringify({cross_sections:[[0,12,12],[8,16,16],[14,12,12]],capped:true,ring_points:24,segments:4}))
  const a=await call('morpheion_agentkit_plan',{task,query:'旋钮放样'})
  const item=a.current_items[0].id
  const review={task,item,state:'已复测',note:'独立旋钮，仅检查求值和复原',evidence:['mesh.json']}
  await call('morpheion_agentkit_execute',{task,item,argv:['example','knob']})
  await assert.rejects(call('morpheion_agentkit_review',{...review,evidence:['knob.json']}),/实测/)
  const argv=['loft','knob.json','--validate','--next']
  const r=await call('morpheion_agentkit_execute',{task,item,argv,output:'mesh.json'})
  assert.ok(r.model_results?.model_reset && r.model_results?.model_parts && r.exit_code===0,JSON.stringify(r).slice(0,500))
  await assert.rejects(call('morpheion_agentkit_execute',{argv,output:'mesh.json'}),/新文件/)
  const diag=await call('morpheion_agentkit_diagnose',{task,item,reports:['mesh.json']})
  assert.deepEqual(diag.model_results,r.model_results.measurement_diagnosis)
  await call('morpheion_agentkit_review',review)
  const resume=await open('morpheion-agentkit')
  assert.deepEqual((await resume('morpheion_agentkit_status',{task})).model_unresolved,['F1','F2'])
  assert.deepEqual((await resume('morpheion_agentkit_status',{recent:true})).recent_tasks,[task,'guard'])
  // Exercise real evaluation after a second DSH session opens the same workspace.
  for (const op of ['adaptive','series']) {
    const result=await resume('morpheion_agentkit_execute',{argv:[op,'--example','--validate'],output:op+'.json'})
    assert.equal(result.exit_code,0)
    assert.equal(JSON.parse(await readFile(op+'.json','utf8')).model_reset,true)
  }
  const saved=await resume('morpheion_agentkit_execute',{argv:['export','knob.json','model.blend','--verify'],summary:true})
  assert.ok(saved.model_results.truncated && saved.full_result)
  assert.ok(saved.model_results.project.endsWith('model.blend'))
  assert.ok(saved.model_results.verified)
  await writeFile('spec.json',JSON.stringify({unit:'mm',dimensions:{height:{target:14,tolerance:.01}}}))
  const checked=await resume('morpheion_agentkit_execute',{argv:['inspect','--delivery','model.blend','--spec','spec.json']})
  assert.equal(checked.model_results.model_sha256,saved.model_results.sha256)
  assert.equal(checked.model_results.passed,true)
  const scanInventory=await resume('morpheion_agentkit_execute',{argv:['inspect','--delivery','model.blend','--list']})
  const name=scanInventory.model_results.mesh_candidates[0]
  const firstMesh=scanInventory.model_results.mesh_inventory[0]
  assert.equal(firstMesh.object,name)
  assert.equal(firstMesh.dimensions_mm.length,3)
  assert.equal(firstMesh.bounds_mm.length,2)
  const measured=await resume('morpheion_agentkit_execute',{argv:['surface-scan','model.blend','--object',name,
    '--view','-Y','--roi-box','-30','-30','-5','30','30','25','--reference','model.blend',
    '--maps','surface-maps','--verbose'],summary:true,output:'surface.json'})
  assert.ok(existsSync(measured.preview_sheet))
  assert.equal(measured.model_results.surface_maps.images.length,3)
  assert.ok(measured.model_results.model_version)
  assert.ok(existsSync(measured.model_results.surface_maps.scan_file))
  const rawSurface=JSON.parse(await readFile('surface.json','utf8'))
  assert.equal(rawSurface.source_mesh.model_sha256,saved.model_results.sha256)
  assert.equal(rawSurface.surface_comparison.identical_triangle_indices,true)
  const report=await resume('morpheion_agentkit_execute',{argv:['report-diagnose','--report','surface.json']})
  const compat=await resume('morpheion_agentkit_diagnose',{reports:['surface.json']})
  assert.deepEqual(report.model_results,compat.model_results)
  const checks=['surface_quality','dimensional_accuracy','topology','deformation','delivery'].map(category=>({category}))
  const qa={task:'qa'}
  const menu=await resume('morpheion_agentkit_search',{capabilities:true,category:'delivery',input:'blend',limit:1})
  assert.equal(menu.entries[0].tool,'inspect --delivery')
  await assert.rejects(resume('morpheion_agentkit_plan',{checks:[{category:'delivery',extra:true}]}))
  await assert.rejects(resume('morpheion_agentkit_plan',{checks:[{category:'topology',region:false}]}))
  const fresh=await call('morpheion_agentkit_plan',{...qa,intent:{checks,inputs:['input.blend','spec.json']}})
  assert.deepEqual(fresh.current_items.map(r=>r.category),checks.map(r=>r.category))
  const items=['F2','F3','F5']
  if(process.platform==='linux'){
    const head=args=>resume('morpheion_agentkit_execute',args)
    for (const bad of [
      {argv:['status'],params:{eyes:true}}, {action:'generate',reuse_report:'proof.json'},
      {action:'adjust',adjust:{eye_height:1}}, {model_id:'D_BAD',params:{eyes:false}},
      {action:'generate',params:{ears:{outline:[[1,2]]}}}, {params:{eyes:{width:true}}},
      {params:{ears:{left:{bend:'one'}}}}, {params:{brows:{unknown:1}}},
      {params:{unknown_option:0}}, {params:{crown_profile:'untested'}},
    ]) await assert.rejects(head(bad))
    const character=await head({argv:['generate','character','--output','check','--draft']})
    assert.equal(character.exit_code,0)
    const draft=character.model_results
    assert.equal(draft.draft,true)
    assert.equal(draft.verified,false)
    assert.equal(draft.project,undefined)
    assert.deepEqual(draft.expression_keys,['Blink_L','Blink_R','Smile','Mouth_Open','Mouth_Corner_L','Mouth_Corner_R'])
    const folder=await realpath('check')
    assert.equal(draft.character_dir,folder)
    for(const [key,file] of Object.entries({result_file:'Result.json',character_recipe:'Character.json',
      head_blank_file:'Blank.json',viewer_file:'index.html',measurements:'Measurements.json',preview_sheet:'expressions.png'})){
      assert.equal(draft[key],join(folder,file),key)
      assert.ok(existsSync(draft[key]),key)
    }
    const receipt=JSON.parse(await readFile(draft.result_file,'utf8'))
    assert.deepEqual(receipt.expression_keys,draft.expression_keys)
    const rulers=await head({action:'generate',params:{jaw_follow:.5},fit:{crown_z:254},fit_view:'head-fit.html',inspect:'head-blank',validate:true})
    assert.equal(rulers.exit_code,0)
    assert.ok(rulers.model_id && rulers.model_results.head_fit.view_file.endsWith('head-fit.html'))
    assert.ok(Math.abs(rulers.model_results.head_fit.error_mm.crown_z)<=.25)
    assert.ok(Math.abs(rulers.model_results.head_fit.evaluated_error_mm.crown_z)<=.25)
    assert.equal(rulers.model_results.head_fit.tolerance_mm,.25)
    assert.ok(existsSync('head-fit.html'))
    const refusedFit=await head({action:'generate',params:{jaw_offset:0},fit:{jaw_width:123}})
    assert.equal(refusedFit.exit_code,2)
    assert.equal(refusedFit.model_id,undefined)
    assert.deepEqual(refusedFit.model_results.head_fit.outside_tolerance,['jaw_width'])
    const made=await head({action:'generate',type:'head',multiplier:1,
      params:{eyes:{height:.5},nose:{position:.3},mouth:{width:1},ears:{preset:'elf',length:36}},
      inspect:'head',validate:true,preview:'gray',export:'generated-head.blend'})
    assert.equal(made.exit_code,0,JSON.stringify(made).slice(0,900))
    assert.match(made.model_id,/^D[0-9a-f]{20}$/)
    assert.ok(made.full_result && made.model_results.truncated)
    assert.ok(existsSync(made.preview_sheet))
    assert.equal(made.model_results.verified,true)
    assert.ok(existsSync(made.model_results.project))
    const edited=await head({model_id:made.model_id,
      adjust:{eye_height:.5,nose_projection:-.25,eyes:false,brows:true,ears:{left:{bend:1}}},
      preview:true})
    assert.equal(edited.exit_code,0,JSON.stringify(edited).slice(0,900))
    assert.notEqual(edited.model_id,made.model_id)
    assert.equal(edited.model_id,edited.sculpt_id)
    assert.ok(existsSync(edited.preview_sheet))
    await writeFile('head-receipt.json',JSON.stringify(edited))
    const undone=await head({argv:['sculpt','head-receipt.json','--undo'],summary:true})
    assert.equal(undone.model_id,made.model_id)
    const blank=await head({action:'generate',params:{head_basis:0,crown_profile:'legacy'},preview:false})
    const detail=await head({model_id:blank.model_id,add_features:true,adjust:{mouth:true,ears:false}})
    assert.equal(detail.exit_code,0)
    assert.equal(detail.parent_sculpt_id,blank.model_id)
    const shot=await resume('morpheion_agentkit_execute',{...qa,items,argv:[
      'loft','knob.json','--render','--quick','--size','128','160','--output','quick-check']})
    assert.equal(shot.model_results.preview_only,true)
    assert.ok(shot.bindings.every(r=>!r.linked && !r.eligible))
    assert.ok(existsSync('quick-check/view-03.png'))
  }
  const listing=await resume('morpheion_agentkit_execute',{...qa,items,argv:['inspect','--delivery','model.blend','--list']})
  assert.equal(listing.model_results.mesh_count,1)
  assert.equal(listing.model_results.passed,undefined)
  assert.ok(listing.model_results.runtime_environment.cpp)
  assert.ok(listing.bindings.every(r=>!r.linked && !r.eligible))
  const guided=await resume('morpheion_agentkit_plan',{preview:true,object_type:'hair',stage:'create'})
  assert.equal(guided.entries[0].tool,'locks')
  const starter=guided.entries[0].starter
  await resume('morpheion_agentkit_execute',{argv:[...starter.example_argv,'--pretty'],output:starter.file_name})
  assert.ok((await readFile(starter.file_name,'utf8')).includes('\n  '))
  const next=await resume('morpheion_agentkit_execute',{argv:['plan','--recipe',starter.file_name,'--stage','refine']})
  assert.deepEqual(next.model_results.entries[0].argv_template,starter.run_argv)
  const criteria=['inspect','--delivery','model.blend','--spec','spec.json','--next']
  const part=await resume('morpheion_agentkit_execute',{...qa,items,argv:criteria})
  assert.deepEqual(part.bindings.map(r=>r.eligible),[true,false,false])
  await assert.rejects(resume('morpheion_agentkit_review',{...qa,item:'F3',state:'已复测',
    evidence:[part.full_result],note:'没有拓扑限值'}),/证据/)
  await writeFile('spec.json',JSON.stringify({unit:'mm',dimensions:{height:{target:14,tolerance:.01}},
    geometry:{boundary_edges:0,non_manifold_edges:0,self_intersections:0,loose_vertices:0},require_standalone:true}))
  const full=await resume('morpheion_agentkit_execute',{...qa,items,argv:criteria,summary:true,output:'proof.json'})
  assert.ok(full.model_results.summary.items.length>0 && full.bindings.every(r=>r.eligible))
  const paired={category:'assembly_relation',target:{a:'Base',b:'Cover',min_gap_mm:1,max_gap_mm:1.6,max_intersections:0}}
  const check=await resume('morpheion_agentkit_plan',{preview:true,checks:[paired]})
  assert.deepEqual(check.entries[0].target,paired.target)
  await assert.rejects(resume('morpheion_agentkit_plan',{checks:[{...paired,target:{...paired.target,min_gap_mm:true}}]}))
  const fromSpec=await resume('morpheion_agentkit_plan',{...qa,from_spec:'spec.json'})
  const replayed=await resume('morpheion_agentkit_execute',{...qa,items:fromSpec.current_items.map(r=>r.id),reuse_report:full.full_result})
  assert.ok(replayed.reused && replayed.bindings.length===3 && replayed.bindings.every(b=>b.eligible))
  const whole=await resume('morpheion_agentkit_execute',{...qa,bind_spec:true,reuse_report:full.full_result})
  assert.equal(whole.binding_summary.eligible_count,3)
  await assert.rejects(resume('morpheion_agentkit_execute',{...qa,bind_spec:true,items,reuse_report:full.full_result}))
  const point=await resume('morpheion_agentkit_execute',{argv:['report',full.full_result,'--level','raw',
    '--pointer','/dimensions/height/target_mm']})
  assert.equal(point.model_results.data,14)
  const legacy={__utf8_e794a8e98094:1,tool_purpose:2}
  await writeFile('old.json',JSON.stringify(legacy))
  const raw=await resume('morpheion_agentkit_execute',{argv:['report','old.json','--level','raw']})
  assert.deepEqual(raw.model_results.data,legacy)
  for(const id of items){
    await call('morpheion_agentkit_review',{...qa,item:id,state:'已复测',note:'仅核对冷开规格',evidence:['proof.json']})
  }
  const states=async state=>(await resume('morpheion_agentkit_status',qa)).item_name.filter(r=>r.model_status===state).map(r=>r.id)
  assert.deepEqual(await states('已复测'),items)
  await writeFile('spec.json','{}')
  assert.deepEqual(await states('需复核'),[...items,fromSpec.current_items[0].id])
  if(process.env.MORPHEION_AGENTKIT_LOG!=='0'){
    const audits=await resume('morpheion_agentkit_execute',{argv:['audit','--sessions']})
    assert.ok(audits.model_results.sessions.length>=2)
  }
  await resume('morpheion_agentkit_execute',{argv:['stop']})
  await writeFile('mesh.json','{}')
  assert.equal((await resume('morpheion_agentkit_status',{task})).item_name[2].model_status,'需复核')
  assert.equal((await resume('morpheion_agentkit_plan',{task,query:'旋钮放样'})).current_items[0].model_status,'需复核')
  await call('morpheion_agentkit_plan',{task:'based',query,baseline:'knob.json'})
  await writeFile('knob.json','{}')
  assert.equal((await resume('morpheion_agentkit_status',{task:'based'})).baseline_changed,true)
  await assert.rejects(call('morpheion_agentkit_plan',{task:'based',query}),/基线/)
  await call('morpheion_agentkit_execute',{argv:['stop']})
  for(const handle of handles) await handle.dispose()
  const removed = await ctx.pluginManager.removeBundle(pkg)
  assert.equal(removed.application,'applied',JSON.stringify(removed).slice(0,1500))
  assert.ok(!(await ctx.agentPresets.list()).some(p=>p.id==='morpheion-agentkit'))
  assert.ok((await ctx.agentPresets.list()).some(p=>p.id==='standard'))
  assert.ok(!existsSync(installed) && existsSync('.work/morpheion-agentkit-dsh/knob/task.json'))
  console.log('MORPHEION_AGENTKIT_DSH_PASS native install/remove, 6 tools, 15 basics, 6 standard delegation tools, isolated standard, skill, Blender, diagnosis, guard, resume, stale evidence')
} catch(error) {
  process.exitCode=1
  console.error('MORPHEION_AGENTKIT_DSH_FAIL',error)
} finally {
  if(boot) await boot.shutdown.shutdown(process.exitCode||0)
  process.chdir(here)
  await rm(dir,{recursive:true,force:true})
}
