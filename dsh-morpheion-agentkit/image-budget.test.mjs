/** Offline DSH projection tests. No service, conversations, credentials or image data. */
import assert from 'node:assert/strict'
import { dirname, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { readFile } from 'node:fs/promises'
import { test } from 'node:test'
import { apply } from './index.js'
import { imageContext, preflight } from './image-budget.js'

const host = process.env.DSH_INSTALL || resolve(dirname(process.execPath),'../lib/node_modules/@deepseek-ai/dsh')
const load = name => import(pathToFileURL(resolve(host,'node_modules/@deepseek-ai',name)))
const { foldSurface } = await load('dsh-session-store/lib/index.js')
const { deriveEventMessage } = await load('dsh-session/lib/index.js')
const { imageOffloadProjection } = await load('dsh-compaction-image-offload/lib/types/projection.js')
const { requiredImageOffload } = await load('dsh-llm/lib/types/request-images.js')
const limits = {maxImages:50,maxBytes:20*1024*1024}
const sig = new AbortController().signal
const image = bytes => ({type:'image',attachment:{attachmentId:'same-id',bytes}})
const text = {type:'text',text:'inspection note'}

class Memory {
  events = []
  inherited = 0
  get seq() { return this.events.length }
  get surface() { return foldSurface(this.events,[imageOffloadProjection]) }
  readEvents() { return Promise.resolve(this.events.slice()) }
  deriveEventMessage(e) { return deriveEventMessage(e,this.surface.projectedMessages) }
  deriveMessages() {
    const {nodes,projectedMessages} = this.surface
    return nodes.map(i=>deriveEventMessage(this.events[i],projectedMessages)).filter(Boolean)
  }
  isOwnSeq(n) { return n>=this.inherited }
  append(type,data,visible=false) {
    this.events.push({type,data,seq:this.seq,time:1,...visible && {surfaceOp:'append'}})
    if(type==='image/offload') this.surface // validate with the host projection
  }
  read(bytes=100,name='read_image',extra=[]) {
    const callId='img-'+this.seq
    this.append('tool/call',{callId,name})
    this.append('tool/result',{message:{role:'tool',toolCallId:callId,content:[text,...extra,image(bytes)],isError:false}},true)
  }
  reply() { this.append('assistant/message',{message:{role:'assistant',content:[text]}},true) }
  user() { this.append('user/message',{role:'user',content:[image(100)]},true) }
  decisions() { return this.events.filter(e=>e.type==='image/offload') }
}

test('count occurrences across batches and avoid a second cache break',async()=>{
  const x=new Memory()
  // Optional fixture contains only byte counts grouped by step. No paths or model content.
  const batches=process.env.IMAGE_BATCHES
    ? JSON.parse(await readFile(process.env.IMAGE_BATCHES,'utf8'))
    : [7,3,7,3,2,3,7,5,5,3,1,4,5,3,3,3].map(n=>Array(n).fill(100))
  const state=[]
  for(const batch of batches) {
    x.reply()
    const firstNew=x.seq
    for(const n of batch)x.read(n)
    await preflight(x,[],limits,sig)
    const messages=x.deriveMessages()
    const excess=requiredImageOffload(messages,{representation:'base64',...limits,countQuantum:10},b=>b.attachment.bytes)
    assert.equal(excess,0)
    for(const e of x.events.slice(firstNew).filter(e=>e.type==='tool/result')) {
      assert.equal(x.deriveEventMessage(e).content.at(-1).offloaded,undefined)
    }
    state.push(imageContext(messages,limits).retained_images)
  }
  assert.equal(batches.flat().length,64)
  assert.equal(x.decisions().length,1)
  assert.equal(x.events.filter(e=>e.type==='tool/result'&&e.data.message.content[1].offloaded).length,0)
  console.log('retained per step',state.join(','),'offload batches',x.decisions().length)
})

test('protect user, inherited, non-image-tool and fresh images, including prior projections',async()=>{
  const x=new Memory()
  x.read()
  x.inherited=x.seq
  x.user()
  x.read(100,'reference')
  x.read(100,'read_image',[image(100),image(100)])
  x.append('image/offload',{targets:[{seq:6,imageIndexes:[0]}]})
  x.reply()
  x.read()
  const policy={...limits,maxImages:5}
  await preflight(x,[],policy,sig)
  assert.deepEqual(x.decisions()[1].data.targets,[{seq:6,imageIndexes:[1,2]}])
  assert.equal(x.deriveEventMessage(x.events[6]).content[0].text,text.text)
  assert.equal(imageContext(x.deriveMessages(),policy).retained_images,4)
  await preflight(x,[],policy,sig)
  assert.equal(x.decisions().length,2)
})

test('estimated base64 budget, pending user batch and cancellation',async()=>{
  const x=new Memory()
  x.read(96)
  x.reply()
  const incoming=[{role:'user',content:[image(6)]}]
  const policy={...limits,maxBytes:128}
  await preflight(x,[],policy,sig)
  await preflight(x,incoming,policy,AbortSignal.abort())
  assert.equal(x.decisions().length,0)
  await preflight(x,incoming,policy,sig)
  assert.equal(x.decisions().length,1)
  x.read(200)
  await preflight(x,incoming,policy,sig)
  assert.equal(x.decisions().length,1)
})

test('preset hook is isolated and can be disabled, missing projection falls back to host',async()=>{
  const x=new Memory()
  x.read(); x.reply(); x.read()
  let hook,enabled=false
  const scope={tools:{get:()=>enabled,register(){}},inject:(_,fn)=>fn(scope),logger:{info(){}},
    sessions:{messageProjections:[]},on:(event,fn)=>{assert.equal(event,'agent/pre-step');hook=fn}}
  apply(scope,{imageBudget:false})
  assert.equal(hook,undefined)
  apply(scope,{imageBudget:{...limits,maxImages:1}})
  const run=()=>hook({agent:{session:x},signal:sig},async()=>({kind:'enter',messages:[]}))
  await run()
  enabled=true
  await run()
  assert.equal(x.decisions().length,0)
  scope.sessions.messageProjections.push(imageOffloadProjection)
  enabled=false
  await run()
  assert.equal(x.decisions().length,0)
  enabled=true
  await run()
  assert.equal(x.decisions().length,1)
})
