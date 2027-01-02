/** Local morpheion-agentkit calls use the current agent's registered bash tool and its policies. */
import { randomUUID, createHash } from 'node:crypto'
import { fileURLToPath } from 'node:url'
import { imageContext, installBudget } from './image-budget.js'

export const name = 'morpheion-agentkit-tools'
export const inject = ['tools']

const bridge = fileURLToPath(new URL('./bridge.py', import.meta.url))
const string = description => ({ type: 'string', description })
const flag = description => ({ type: 'boolean', description })
const array = description => ({ type: 'array', items: { type: 'string' }, description })
const task = string('本工作区任务 ID。默认按会话隔离，跨会话可传回原 ID。')
const item = string('待查项 ID，如 F1。提供时绑定到已有任务。')
const verbose = flag('展开配方或证据。长结果会返回完整文件路径。')
const object = (properties, required = []) => ({type:'object', properties, required, additionalProperties:false})
const label = description => ({type:'string', minLength:1, maxLength:160, description})
const labels = description => ({type:'array', maxItems:64, items:label('单个名称或 ID'), description})
const category = {type:'string', enum:['surface_quality','dimensional_accuracy','topology','deformation','delivery','assembly_relation','visual_comparison']}
const region = label('目标区域。')
const tool = label('指定已登记的工具或专项，如 inspect --delivery。')
const distance = {type:'number', minimum:0, maximum:1e12}
const count = {type:'integer', minimum:0, maximum:Number.MAX_SAFE_INTEGER}
const dimension = object({target:distance, tolerance:distance}, ['target','tolerance'])
const diameter = object({...dimension.properties, z_mm:{type:'array', items:distance, minItems:2, maxItems:2}},
  ['target','tolerance','z_mm'])
const target = {...object({
  object: string('网格对象名。按对象检查时使用。'),
  dimensions: {...object({width:dimension, depth:dimension, height:dimension}),
    patternProperties:{'^[a-z][a-z0-9_]{0,60}_diameter$':diameter}},
  geometry: object({boundary_edges:count, non_manifold_edges:count, loose_vertices:count, loose_edges:count,
    degenerate_triangles:count, self_intersections:count}),
  a: string('关系端点 A'), b: string('关系端点 B'), min_gap_mm:distance, max_gap_mm:distance, max_intersections:count,
}), description:'验收目标。按规格填写 object 与 dimensions 或 geometry，或 a、b 与间距和相交限值。'}
const intent = {
  object_type: {...label('当前对象类型，独立选工具时用 preview。'), enum:['hair','ornament','material','loft','function_surface','assembly','cloth','scene']},
  stage: {...label('当前阶段，配合 object_type 使用。'), enum:['create','refine','motion','preview','delivery']},
  checks: {type:'array', minItems:1, maxItems:32,
    items:object({category, region, tool, target}, ['category']),
    description:'逐项指定检查类别、可选区域和工具。一次可建立 1–32 项。'},
  goal: label('目标类别或描述。'), region, tool,
  constraints: labels('保护约束，如 preserve_uv、preserve_weights。'),
  symptoms: labels('症状，如 sharp_transition、volume_loss。'),
  poses: labels('需要检查的姿势。'),
  inputs: labels('已有输入角色名，具体值见能力目录。'),
}

// The command line owns geometry limits. Keep the argument vocabulary closed
// here as well, including nested objects, while sharing the flat numeric keys.
const bool = {type:'boolean'}
const scalar = {type:'number'}
const choice = (...names) => ({type:'string', enum:names})
const either = other => ({oneOf:[bool, other]})
const options = (fields, patterns = {}) => ({...object(fields), minProperties:1, patternProperties:patterns})
const pair = {type:'array', minItems:2, maxItems:2, items:scalar}
const outline = {type:'array', minItems:20, maxItems:20, items:pair}
const earPreset = choice('normal','elf','horizontal','airplane')
const earNumbers = '(length|sharpness|width|bend|elevation|spread|sweep|rim|bowl|lobe)'
const earSide = prefix => ({...object({}), patternProperties:{
  ['^'+prefix+'preset$']:earPreset, ['^'+prefix+'outline$']:outline, ['^'+prefix+earNumbers+'$']:scalar,
}})
const earFields = {ear_preset:earPreset, ear_outline:outline}
const earPatterns = {['^ear_'+earNumbers+'$']:scalar, '^ear_(left|right)$':earSide('ear_')}
const facial = (...names) => either(options({
  enabled:bool, strength:{type:'number', minimum:0, maximum:3},
  ...Object.fromEntries(names.map(name=>[name, scalar])),
}))
const details = {
  features:bool, eyes:facial('width','gap','tip','height','position'), brows:facial(),
  nose:facial('width','position','projection','height'), mouth:facial('width','height','position','corner'),
  ears:either(options({enabled:bool, preset:earPreset, outline},{
    ['^'+earNumbers+'$']:scalar, '^(left|right)$':earSide('(ear_)?'),
  })),
  ...earFields, ear_params:options(earFields, earPatterns),
  nose_projection:scalar, nose_position:scalar, eye_height:scalar, mouth_height:scalar, lower_face_height:scalar,
}
const detailPatterns = {
  ...earPatterns,
  '^(eye_(width|gap|tip|position)|nose_(width|height)|mouth_(width|position|corner)|chin_(length|width|roundness|support)|jaw_width|ear_(span|height|root|shape|tilt|blend))$':scalar,
}
const headRequest = {
  action:choice('generate','adjust','sculpt'), type:choice('head'),
  model_id:string('已有 D 码、配方或成功回执路径。提供后默认调整。'),
  preset:choice('oval','round','long','square','heart','chibi'), multiplier:{type:'integer',enum:[1,2]},
  fit:{...object(Object.fromEntries(['crown_z','chin_z','face_width','jaw_width','chin_width','skull_width','skull_depth','neck_width']
    .map(key=>[key,scalar]))),minProperties:1,description:'生成时反求裸坯毫米目标。两项高度为绝对 Z。'},
  fit_view:string('生成头坯时另写新 .html 标尺页，允许只测量。'),
  fit_tolerance:{type:'number',exclusiveMinimum:0},fit_steps:{type:'integer',minimum:1,maximum:12},
  add_features:flag('给尚未雕刻的头坯加入五官层。'),
  params:{...options({...details, head_basis:{type:'integer',enum:[0,1]},
    crown_profile:{oneOf:[choice('current','legacy'),{type:'number',enum:[0,1]}]}}, {
    ...detailPatterns,
    '^(asymmetry|contour_blend|face_(height_scale|width_scale|width_support)|forehead_(height|slope)|midface_(height|support)|head_depth|skull_(width|arc)|model_crown|crown_follow|temple_arc|cheekbone_widening|lower_cheek_(widening|taper)|cheek_(offset|turn)|jaw_(width_factor|offset|follow)|chin_(length_offset|width_offset|forward|arc)|neck_width_offset)$':scalar,
  }), description:'生成参数。眼眉鼻嘴耳接受布尔或分组对象。例 {"eyes":{"height":0.5},"ears":{"preset":"elf","length":36,"left":{"bend":1}}}。outline 给 20 对坐标。'},
  adjust:{...options(details, detailPatterns),
    description:'续雕增量，单位 mm。例 {"eye_height":1,"nose_position":0.5,"nose_projection":-1,"mouth_height":1,"ears":false}。也接受与 params 相同的五官组。'},
  style:choice('stylized'), inspect:choice('head','head-blank','ear','jaw'),
  validate:flag('回装复测'), sample:flag('保存库样件'), verbose,
  preview:{...either(choice('gray','quick')), description:'true 生成灰模快览。'},
  export:string('另存新的 .blend 并冷开复验。'),
}

// Both object properties and matching patterns apply in JSON Schema.
// Publish the identical nested controls once while retaining each mode’s
// named fields and separate numeric allowlist. Execution uses the full rules.
function headSchema(parameters) {
  const properties = {...parameters.properties}
  const groups = ['eyes','brows','nose','mouth','ears','ear_params']
  const shared = Object.fromEntries(groups.map(k => [k, details[k]]))
  for (const mode of ['params','adjust']) {
    const fields = {...properties[mode].properties}
    for (const key of groups) fields[key] = {}
    properties[mode] = {...properties[mode], properties:fields}
  }
  return {...parameters, properties, patternProperties:{'^(params|adjust)$':{type:'object',properties:shared}}}
}

const tools = {
  plan: ['按一个或多个造型问题生成待查清单。相同任务追加去重，不会重置旧结论。', {
    query: string('用逗号分开的部位、姿态、症状或主题。提供 checks 或 intent 时可省略。'),
    from_spec: string('用完整验收规格 JSON 生成逐对象、逐关系待查项。大规格自动分批，执行时用 bind_spec。可附 task、baseline、preview。'),
    ...intent,
    intent: {...object(intent), description:'完整结构化意图，与顶层同名字段二选一。建项须给 checks，单独指定工具或症状可用 preview。'},
    task, baseline: string('可选，工作区内显式基线文件。变更基线请另起任务。'),
    preview: flag('只看方案，不写清单。'),
  }],
  search: ['查询造型台命令、输入模板、侧栏或验证方法。留空取短目录。', {
    query: string('中文症状、英文命令、工作台或子模式。支持多词组合，示例“曲面 光顺 zebra”。按 search_ranking 查看顺序。'),
    help: flag('查询命令、完整专项名称或环境主题，如 mesh、inspect --delivery、figure face --preset、blender、version。不要附文件或执行参数。'), verbose,
    capabilities: flag('列出能力目录，按检查类别、工具、工作台、输入筛选。'),
    category, tool, group: label('工作台 ID。'), input: label('输入角色名或扩展名。'),
    limit: {type:'integer', minimum:1, maximum:100, description:'每页条数，1–100。'},
    offset: {type:'integer', minimum:0, description:'结果偏移，第一页从 0 开始。'},
  }],
  execute: ['原画拟合、全身和表情用 argv 的 generate character --output 新目录，--draft 快速试算。生成头模用 action=generate 和 params，按毫米反求用 fit，标尺页用 fit_view，续雕用 model_id 和 adjust。也可给 argv 或 reuse_report，三种方式任选其一。小鼻浅颏形检用 --style stylized，下唇下方用 --smooth below-lip。曲面折痕用 surface-scan，报告复诊用 report-diagnose。遵循授权，优先副本。返回码 2 表示拦截。', {
    ...headRequest,
    argv: array('CLI 参数，首项为英文命令，如 ["loft","knob.json","--validate","--next"]。不含 shell 或 cli 前缀。'),
    reuse_report: string('复用当前任务已登记的冷开回执，传 full_result 或原 output 路径，附 item、items 或 bind_spec。'),
    bind_spec: flag('按本任务 from_spec 登记的完整路径与摘要一次关联全部项。配合 inspect --delivery --spec 或 reuse_report，核对 binding_summary。与 item、items 互斥。'),
    items: {...array('关联多项结构化检查，填写不同的待查项 ID。与 item 二选一。'), minItems:1, maxItems:32, uniqueItems:true},
    summary: flag('头模默认摘要，保留 model_id、预览与工程路径。失败时查看 resume_sculpt_id 和 edit_committed。'),
    task, item, stdin: string('仅在参数使用 - 时提供的标准输入文本。'),
    output: string('将 stdout 原样保存在工作区内的新文件，如 knob.json。已有文件拒写。'),
  }],
  diagnose: ['report-diagnose 只诊断已有报告。检查曲面请改用 execute，argv 例如 ["surface-scan","file.blend","--object","Head","--maps","scan-01"]。', {
    reports: array('显式 JSON 报告路径，每个独立来源一项。'),
    measurements: string('formkit.measurements.v1 的 JSON 字符串。与 reports 二选一。'),
    sample: string('单份报告中的样本或任务名。'), verbose, task, item,
  }],
  review: ['记录一个待查项的复核结论。已复测需同项执行成功并提供证据，可用完整结果路径，不代表用户批准。', {
    task, item, state: {type: 'string', enum: ['待查', '已复测', '未通过', '未覆盖', '不适用']},
    note: string('写明发现、同机位对照、未覆盖姿态或不适用理由。'),
    evidence: array('引用本任务的实测回执。visual_comparison 请同时引用实际查看的全部对照图并在 note 记录观察。'),
  }, ['item', 'state', 'note']],
  status: ['恢复当前任务的基线、待查与证据，复核指纹并列出过期项。可查看本安装工具活动。', {
    task, recent: flag('列出本工作区最近 10 个任务 ID，便于换会话后找回。'),
    logs: flag('附加本工作区近两日工具使用汇总。'),
    page: {type:'integer',description:'清单页码，从 1 开始。'},
  }],
}

// Validate the same nested contract exported to Codex before invoking bash.
// Copy only JSON values that passed validation, including each array element.
function validate(value, spec, path) {
  const invalid = () => { throw Error('参数无效 ' + path) }
  if (spec.oneOf) {
    // All alternatives above have disjoint JSON types.
    const branch = spec.oneOf.find(option => option.type === typeof value)
    if (!branch) invalid()
    return validate(value, branch, path)
  }
  if (spec.type === 'object') {
    if (!value || typeof value !== 'object' || ![Object.prototype, null].includes(Object.getPrototypeOf(value))) invalid()
    if (spec.minProperties && Object.keys(value).length < spec.minProperties) invalid()
    for (const key of spec.required) if (!Object.hasOwn(value, key)) throw Error('缺少 ' + path + '.' + key)
    const out = Object.create(null)
    for (const key of Reflect.ownKeys(value)) {
      const field = Object.getOwnPropertyDescriptor(value, key)
      if (typeof key !== 'string' || !field?.enumerable || !Object.hasOwn(field, 'value') ||
          !spec.properties) invalid()
      const rule = Object.hasOwn(spec.properties, key) ? spec.properties[key]
        : Object.entries(spec.patternProperties ?? {}).find(([regex]) => new RegExp(regex).test(key))?.[1]
      if (!rule) invalid()
      out[key] = validate(field.value, rule, path + '.' + key)
    }
    return out
  }
  if (spec.type === 'array') {
    if (!Array.isArray(value) || value.length < spec.minItems || value.length > spec.maxItems ||
        Reflect.ownKeys(value).length !== value.length + 1) invalid()
    const out = []
    for (let i = 0; i < value.length; ++i) {
      const field = Object.getOwnPropertyDescriptor(value, i)
      if (!field?.enumerable || !Object.hasOwn(field, 'value')) invalid()
      out.push(validate(field.value, spec.items, path + '[' + i + ']'))
    }
    if (spec.uniqueItems && new Set(out).size !== out.length) invalid()
    return out
  }
  if (spec.type === 'integer') {
    if (!Number.isSafeInteger(value) || value < spec.minimum || value > spec.maximum) invalid()
  } else if (spec.type === 'number') {
    if (!Number.isFinite(value) || value < spec.minimum || value > spec.maximum) invalid()
  } else if (spec.type === 'string') {
    if (typeof value !== 'string' || value.includes('\0')) invalid()
    if (spec.maxLength && (value !== value.trim() || !value || [...value].length > spec.maxLength ||
        /[\p{C}\p{Z}]/u.test(value.replaceAll(' ', '')))) invalid()
  } else if (spec.type !== 'boolean' || typeof value !== 'boolean') invalid()
  if (spec.enum && !spec.enum.includes(value)) invalid()
  return value
}

function validateMode(action, args) {
  if (action === 'execute' && args.bind_spec && ('item' in args || 'items' in args)) {
    throw Error('bind_spec 与 item、items 互斥')
  }
  if (action === 'execute' && args.item !== undefined && args.items !== undefined) {
    throw Error('item 与 items 二选一')
  }
  if (action === 'execute') {
    const head = Object.keys(headRequest).some(key => Object.hasOwn(args,key))
    if (Number('argv' in args) + Number('reuse_report' in args) + Number(head) !== 1) {
      throw Error('请单独提供 argv、reuse_report 或结构化头模请求')
    }
    if (!head) return
    if ('stdin' in args || 'bind_spec' in args) throw Error('头模请求不接受 stdin 或 bind_spec')
    args.action ??= 'model_id' in args ? 'adjust' : 'generate'
    if (args.action === 'generate') {
      if ('model_id' in args || 'add_features' in args || 'adjust' in args) throw Error('生成用 params，续雕用 model_id 和 adjust')
    } else {
      if (!args.model_id?.trim() || args.model_id.startsWith('-')) throw Error('续雕需要 model_id 或配方路径')
      if (['fit','fit_view','fit_steps','fit_tolerance'].some(k=>k in args)) throw Error('标尺反求请用 generate')
      if ('params' in args || 'preset' in args || 'multiplier' in args) throw Error('续雕用 adjust，preset 和 multiplier 仅用于生成')
    }
    if ('export' in args && (args.export.startsWith('-') || !args.export.toLowerCase().endsWith('.blend'))) {
      throw Error('export 需要新的 .blend 路径')
    }
    return
  }
  if (action !== 'plan' || 'from_spec' in args) return
  const structured = Object.keys(intent).some(key => Object.hasOwn(args, key))
  if (args.intent && structured) throw Error('intent 与顶层意图字段二选一')
  if (!args.intent && !structured) {
    if (!args.query?.trim()) throw Error('需要 query、checks 或 intent')
    return
  }
  const plan = args.intent ?? args
  if (!plan.checks && !(args.preview && (plan.goal || plan.tool || plan.object_type || plan.symptoms?.length))) {
    throw Error('结构化建项需要 checks，单独查询目标、工具或症状请使用 preview')
  }
  if (plan.tool && (plan.checks?.length > 1 || plan.checks?.[0].tool)) {
    throw Error('多项检查请逐项指定工具，不要重复指定 tool')
  }
}

function quote(s) {
  if (s.includes('\0')) throw Error('参数不能包含 NUL')
  return "'" + s.replaceAll("'", "'\\''") + "'"
}

async function dispatch(ctx, action, args, exec) {
  if (!exec.agent) throw Error('需要本地 DSH 会话')
  const id = createHash('sha256').update(exec.agent.id).digest('hex').slice(0, 24)
  const input = JSON.stringify(args)
  if (Buffer.byteLength(input) > 48000) throw Error('参数过长，请用显式文件')
  const windows = process.platform === 'win32'
  if (windows && input.length > 26000) throw Error('Windows 命令过长，请改用文件')
  const command = [windows ? 'python' : 'python3', '-I', '-X', 'utf8', '-B',
    windows ? bridge.replaceAll('\\', '/') : bridge, action, 'session-' + id, input].map(quote).join(' ')
  const batch = await ctx.tools.execute({
    agent: exec.agent, signal: exec.signal, toolStep: exec.toolStep,
    calls: [{type:'tool-call', id:'morpheion-agentkit-' + randomUUID(), name:'bash',
      arguments: JSON.stringify({command, description:'morpheion-agentkit ' + action + ' · 造型台', timeoutMs:120000})}],
  })
  for (const context of batch.additionalContexts) exec.deferContext(context)
  if (batch.concluded) exec.concludeTurn()
  const result = batch.results[0]?.result
  if (!result || result.isError) throw Error(result?.error?.message || 'DSH 命令未执行')
  const v = result.value
  if (v.kind !== 'foreground') return JSON.stringify({model_status:'后台执行中，请用 job_output 回读', jobId:v.jobId})
  if (v.stdout?.truncated) throw Error('DSH 输出被截断，请按单项查阅')
  const raw = v.stdout?.text?.trim()
  if (!raw) throw Error(JSON.stringify({exit_code:1, error_code:'EMPTY_RECEIPT',
    process_exit_code:v.exitCode, error_message:v.stderr?.text?.slice(-500) || '无返回，请检查执行记录'}))
  if (v.exitCode !== 0) throw Error(raw)
  JSON.parse(raw)
  return raw
}

export function apply(ctx, config = {}) {
  const limits = config.imageBudget
  installBudget(ctx, limits)
  for (const [action, [description, properties, required = []]] of Object.entries(tools)) {
    const parameters = object(properties, required)
    ctx.tools.register({
      name: 'morpheion_agentkit_' + action, description,
      parameters:action === 'execute' ? headSchema(parameters) : parameters,
      output: {schema:{type:'string'}, render: (_, text) => [{type:'text', text}]},
      async execute(args, exec) {
        const validated = validate(args, parameters, action)
        validateMode(action, validated)
        const raw = await dispatch(ctx, action, validated, exec)
        if (action !== 'status' || !limits || !exec.agent.session?.deriveMessages) return raw
        return JSON.stringify({...JSON.parse(raw), image_context:imageContext(exec.agent.session.deriveMessages(),limits)})
      },
    })
  }
  ctx.logger.info('morpheion-agentkit preset ready · 6 local tools')
}
