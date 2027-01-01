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
  execute: ['在会话工作目录运行造型台 CLI，含 Blender 求值。小鼻浅颏形检用 --style stylized，下唇下方用 --smooth below-lip。曲面折痕用 surface-scan，报告复诊用 report-diagnose。遵循授权，优先副本。返回码 2 表示拦截。', {
    argv: array('CLI 参数，首项为英文命令，如 ["loft","knob.json","--validate","--next"]。不含 shell 或 cli 前缀。'),
    reuse_report: string('复用当前任务已登记的冷开回执，传 full_result 或原 output 路径，附 item、items 或 bind_spec。与 argv 二选一。'),
    bind_spec: flag('按本任务 from_spec 登记的完整路径与摘要一次关联全部项。配合 inspect --delivery --spec 或 reuse_report，核对 binding_summary。与 item、items 互斥。'),
    items: {...array('关联多项结构化检查，填写不同的待查项 ID。与 item 二选一。'), minItems:1, maxItems:32, uniqueItems:true},
    summary: flag('保留 sculpt_id、样件或工程路径和完整报告。形检失败时查看 resume_sculpt_id，不会生成新雕刻码。'),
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
  if (spec.type === 'object') {
    if (!value || typeof value !== 'object' || ![Object.prototype, null].includes(Object.getPrototypeOf(value))) invalid()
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
  if (action === 'execute' && ('argv' in args) === ('reuse_report' in args)) throw Error('提供 argv 或 reuse_report 其中一项')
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
      parameters,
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
