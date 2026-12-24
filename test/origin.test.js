import assert from 'node:assert/strict'
import test from 'node:test'
import {resolveOrigin} from '../origin.js'

const task = {id:'0123456789ab', session:'first', created:1780000000.235, editor:'later', name:'Renamed'}
const expected = {sessionId:'first', eventId:1, seq:1, messageId:'m1', turn:8, callId:'c1'}
function fixture() {
  const events = []
  const add = (type, data, surfaceOp) => events.push({seq:events.length, type, data, surfaceOp})
  add('turn/start', {turn:8})
  add('user/message', {role:'user', id:'m1', source:{kind:'user'}, content:[{type:'text',text:'PRIVATE'}]}, 'append')
  add('user/message', {role:'user', id:'m2', source:{kind:'context'}}, 'append')
  add('tool/call', {turn:8, step:4, callId:'c1', name:'gpu_lab', arguments:'{"action":"register","name":"Original"}'})
  add('tool/result', {turn:8, step:4, message:{role:'tool', toolCallId:'c1', source:{kind:'tool',callId:'c1'},
    content:[{type:'text',text:JSON.stringify({...task,name:'Original',status:'pending'})}] }}, 'append')
  add('turn/end', {turn:8})
  let disposals = 0
  const lease = {header:{id:'first'}, inheritedEventCount:0, events, [Symbol.dispose]() {disposals++}}
  const ctx = {get(key) {
    assert.equal(key,'sessionQuery')
    return {async observeSession(id, options) {
      assert.equal(id,lease.header.id)
      assert.equal(options.projectionMode,'none')
      assert.ok(options.signal instanceof AbortSignal)
      return lease
    }}
  }}
  return {ctx,events,lease,disposals:()=>disposals}
}

test('legacy origin: original registration, exact IDs only, releases observation', async () => {
  const {ctx,disposals} = fixture()
  assert.deepEqual(await resolveOrigin(ctx,task), expected)
  assert.equal(disposals(),1)
})

test('origin without a runtime call ID requires an exact original registration result', async () => {
  const {ctx,events} = fixture()
  const origin={action:'register',session:task.session,callId:''}
  assert.deepEqual(await resolveOrigin(ctx,{...task,origin}),expected)
  for (const override of [{action:'update'},{action:'reserve'},{session:'other'},{callId:'stale'}])
    assert.equal(await resolveOrigin(ctx,{...task,origin:{...origin,...override}}),null)
  assert.equal(await resolveOrigin(ctx,{...task,origin,created:task.created+1}),null)
  events.length=4
  assert.equal(await resolveOrigin(ctx,{...task,origin}),null)
})

test('origin: reject query, snapshot, conflicting calls, mismatched result, copied or synthetic prompts', async () => {
  for (const mutate of [
    f=>{f.events[3].data.arguments='{"action":"query"}'},
    f=>{f.events[3].data.arguments='{"action":"snapshot"}'},
    f=>{f.events[3].data.arguments='{"action":"update"}'},
    f=>{f.events[3].data.name='another_tool'},
    f=>{f.events[4].data.message.toolCallId='wrong'},
    f=>{f.events[4].data.message.source.callId='wrong'},
    f=>{f.events[4].data.step++},
    f=>{f.events[4].data.turn++},
    f=>{f.events[4].data.message.isError=true},
    f=>{f.events[4].data.message.content[0].text=JSON.stringify({tasks:[task]})},
    f=>{f.events[4].data.message.content[0].text=JSON.stringify({...task,created:task.created+1})},
    f=>{f.events[4].data.message.content[0].text=JSON.stringify({...task,session:'other'})},
    f=>{f.events[4].data.message.content[0].text=JSON.stringify({...task,id:'abcdef123456'})},
    f=>{f.events[4].data.message.content[0].text='x'.repeat(66000)},
    f=>{f.events[1].data.source.kind='goal'},
    f=>{f.events[1].surfaceOp={op:'replace'}},
    f=>{f.lease.inheritedEventCount=5},
    f=>{f.events.push(...f.events.map(e=>({...e,seq:e.seq+6})))},
    f=>{f.events[2]={seq:2,type:'turn/start',data:{turn:8}}}
  ]) {
    const f=fixture()
    mutate(f)
    assert.equal(await resolveOrigin(f.ctx,task),null,String(mutate))
    assert.equal(f.disposals(),1)
  }
})

test('origin: stored update or reservation targets the executing session; never use editor or fallback', async () => {
  for (const action of ['register','update','reserve']) {
    const {ctx,events,lease}=fixture()
    const session=action==='register'?'first':'second'
    lease.header.id=session
    const origin={action,session,callId:'c1',at:task.created}
    events[3].data.arguments=JSON.stringify({action,id:task.id,status:'queued'})
    events.length=4 // Committed, but result is not yet in the event stream.
    assert.deepEqual(await resolveOrigin(ctx,{...task,origin}),{...expected,sessionId:session})
    assert.equal(await resolveOrigin(ctx,{...task,origin:{...origin,callId:'missing'}}),null)
    if (action!=='register') assert.equal(await resolveOrigin(ctx,{...task,origin,id:'abcd12345678'}),null)
  }
})

test('origin: cancellation, read failures, late lease disposal and bounded input', async () => {
  const ctl=new AbortController()
  let deliver
  const ctx={get:()=>({observeSession:()=>new Promise(resolve=>{deliver=resolve})})}
  const pending=resolveOrigin(ctx,task,ctl.signal)
  ctl.abort()
  assert.equal(await pending,null)
  const f=fixture()
  deliver(f.lease)
  await new Promise(resolve=>setImmediate(resolve))
  assert.equal(f.disposals(),1)
  assert.equal(await resolveOrigin(f.ctx,task,ctl.signal),null)
  assert.equal(await resolveOrigin(f.ctx,{...task,id:'bad'}),null)
  assert.equal(f.disposals(),1)
  assert.equal(await resolveOrigin({get:()=>({observeSession:async()=>{throw Error('private')}})},task),null)
  assert.equal(await resolveOrigin({get:()=>undefined},task),null)
  f.events.length=100001
  assert.equal(await resolveOrigin(f.ctx,task),null)
  assert.equal(f.disposals(),2)
})
