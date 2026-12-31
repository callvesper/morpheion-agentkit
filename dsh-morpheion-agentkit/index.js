/** Local morpheion-agentkit calls use the current agent's registered bash tool and its policies. */
import { randomUUID, createHash } from 'node:crypto'
import { fileURLToPath } from 'node:url'

export const name = 'morpheion-agentkit-tools'
export const inject = ['tools']

const bridge = fileURLToPath(new URL('./bridge.py', import.meta.url))
const string = description => ({ type: 'string', description })
const flag = description => ({ type: 'boolean', description })
const array = description => ({ type: 'array', items: { type: 'string' }, description })
const task = string('本工作区任务 ID。默认按会话隔离，跨会话可传回原 ID。')
const item = string('待查项 ID，如 F1。提供时绑定到已有任务。')
const verbose = flag('展开配方或证据。长结果会返回完整文件路径。')
const tools = {
  plan: ['按一个或多个造型问题生成待查清单。相同任务追加去重，不会重置旧结论。', {
    query: string('用逗号分开的部位、姿态、症状或主题。'),
    task, baseline: string('可选，工作区内显式基线文件。变更基线请另起任务。'),
    preview: flag('只看方案，不写清单。'),
  }, ['query']],
  search: ['查询造型台命令、输入模板、侧栏或验证方法。留空取短目录。', {
    query: string('中文症状、英文命令、工作台或子模式。'),
    help: flag('对单个命令取详细用法，例 mesh、preview、plan。'), verbose,
  }],
  execute: ['在会话工作目录运行造型台 CLI，含 Blender 求值。遵循授权，优先副本。返回码 2 表示拦截。', {
    argv: array('CLI 参数，首项为英文命令，如 ["loft","knob.json","--validate","--next"]。不含 shell 或 cli 前缀。'),
    task, item, stdin: string('仅在参数使用 - 时提供的标准输入文本。'),
    output: string('将 stdout 原样保存在工作区内的新文件，如 knob.json。已有文件拒写。'),
  }, ['argv']],
  diagnose: ['只读指定测量文件或通用结构读数，用 plan 诊断并保留所有阻塞项。', {
    reports: array('显式 JSON 报告路径，每个独立来源一项。'),
    measurements: string('formkit.measurements.v1 的 JSON 字符串。与 reports 二选一。'),
    sample: string('单份报告中的样本或任务名。'), verbose, task, item,
  }],
  review: ['记录一个待查项的复核结论。已复测需同项执行成功并提供证据，可用完整结果路径，不代表用户批准。', {
    task, item, state: {type: 'string', enum: ['待查', '已复测', '未通过', '未覆盖', '不适用']},
    note: string('写明发现、同机位对照、未覆盖姿态或不适用理由。'),
    evidence: array('当前工作区内证据文件路径。已复测时必须提供。'),
  }, ['item', 'state', 'note']],
  status: ['恢复当前任务的基线、待查与证据，复核指纹并列出过期项。可查看本安装工具活动。', {
    task, recent: flag('列出本工作区最近 10 个任务 ID，便于换会话后找回。'),
    logs: flag('附加本工作区近两日工具使用汇总。'),
    page: {type:'integer',description:'清单页码，从 1 开始。'},
  }],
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
  if (v.exitCode !== 0) throw Error((v.stdout?.text || v.stderr?.text || '命令未完成').slice(-1000))
  const raw = v.stdout.text.trim()
  JSON.parse(raw)
  return raw
}

export function apply(ctx) {
  for (const [action, [description, properties, required = []]] of Object.entries(tools)) {
    ctx.tools.register({
      name: 'morpheion_agentkit_' + action, description,
      parameters: {type:'object', properties, required, additionalProperties:false},
      output: {schema:{type:'string'}, render: (_, text) => [{type:'text', text}]},
      async execute(args, exec) {
        if (!args || Array.isArray(args) || typeof args !== 'object') throw Error('需要参数对象')
        for (const key of required) if (!Object.hasOwn(args, key)) throw Error('缺少 ' + key)
        for (const [k,v] of Object.entries(args)) {
          const s = Object.hasOwn(properties,k) && properties[k]
          if (!s || !(s.type === 'array' ? Array.isArray(v) && v.every(x=>typeof x==='string') :
            s.type === 'integer' ? Number.isSafeInteger(v) : typeof v === s.type)
            || (s.enum && !s.enum.includes(v))) throw Error('参数无效 ' + k)
        }
        return dispatch(ctx, action, args, exec)
      },
    })
  }
  ctx.logger.info('morpheion-agentkit preset ready · 6 local tools')
}
