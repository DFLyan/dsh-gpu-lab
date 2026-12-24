import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdir, mkdtemp, readFile, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { apply } from '../index.js'

function treeEndpoint(t, agents, subagents, extra={}) {
  let route
  apply({
    get(key) { return {agents,subagents,...extra}[key] },
    effect(fn) { t.after(fn()) },
    connection:{fetch:{register(def) { if (def.path === '/api/dsh-gpu-lab/agents') route = def }}},
    tools:{register() {}}
  })
  assert.deepEqual(route.methods,['GET'])
  return (query='', signal) => route.fetch(new Request('http://localhost'+route.path+query,{signal}))
}

test('Agent trees: scoped service, active root, explicit selection, redaction and diagnostics', async t => {
  const calls = []
  const main = {id:'main',status:'running',prompt:'SECRET'}
  const child = {id:'review',status:'idle'}
  const other = {id:'other',status:'running'}
  const live = [main,child,other]
  const agents = {list:()=>live, get:id=>live.find(a=>a.id===id)}
  const service = {
    rootOf(agent) { return agent === child ? main : agent },
    async listDescendants(id, signal) {
      calls.push(id)
      assert.ok(signal instanceof AbortSignal)
      if (id === other.id) return []
      return [
        {id:'review',kind:'child',name:'reviewer',label:'Read\ncode',parentId:'main',activity:'running',prompt:'SECRET'},
        {id:'nested',kind:'child',path:'reviewer/helper',parentId:'review',label:'x'.repeat(9999),activity:'inactive'},
        ...['corrupt','unavailable','unsupported','SECRET'].map((reason,i)=>({id:'diag'+i,parentId:'main',kind:'diagnostic',reason,label:'SECRET'})),
        {id:'orphan',parentId:'different',label:'SECRET'}
      ]
    }
  }
  for (const agent of live) agent.ctx = {get:key=>key==='subagents' ? service : undefined}
  main.model={current:()=>({model:'selected',provider:'demo',private:'SECRET'})}
  child.model={current:()=>({model:'next',provider:'demo'})}
  const query = treeEndpoint(t,agents,undefined,{
    sessions:{get:id=>agents.get(id)},
    sessionTitle:{get:a=>a===main?{title:'Training comparison'}:undefined},
    sessionQuery:{readTitleSnapshots:async ids=>ids.map(sessionId=>({sessionId,status:'fulfilled',value:{title:{title:'Evaluation'}}}))},
    sessionPersistence:{stat:async id=>({header:{id}})},
    sessionProjections:{
      getProjections:a=>({values:{modelSelection:{lastUsed:a===child?{model:'live',provider:'route',key:'SECRET'}:null}}}),
      getProjectionsFromCache:h=>({values:{modelSelection:{lastUsed:{model:h.id,provider:'history'}}}})
    }
  })
  const response = await query()
  assert.equal(response.headers.get('cache-control'),'no-store')
  const data = await response.json()
  assert.equal(data.rootId,'main')
  assert.equal(data.truncated,false)
  assert.ok(Math.abs(Date.now()/1000-data.at)<5)
  assert.deepEqual(data.roots,[{id:'main',name:'Training comparison'},{id:'other',name:'Evaluation'}])
  assert.doesNotMatch(JSON.stringify(data),/SECRET/)
  assert.deepEqual(data.rows.map(r=>r.status),['running','inactive','inactive','corrupt','unavailable','unsupported','unknown'])
  assert.equal(data.rows[1].description,'Read code')
  assert.deepEqual(data.rows[0].llm,{model:'selected',provider:'demo',source:'selected'})
  assert.deepEqual(data.rows[1].llm,{model:'live',provider:'route',source:'lastUsed'})
  assert.deepEqual(data.rows[2].llm,{model:'nested',provider:'history',source:'lastUsed'})
  assert.equal(data.rows[3].llm,undefined)
  assert.equal(data.rows[2].depth,2)
  assert.equal(data.rows[2].name,'reviewer/helper')
  assert.equal(data.rows[2].description.length,160)
  assert.equal((await (await query('?root=other')).json()).rows.length,1)
  for (const id of ['review','unloaded','constructor']) assert.equal((await query('?root='+id)).status,404)
  for (const arg of ['','..%2Fx','main&root=other']) assert.equal((await query('?root='+arg)).status,400)
  assert.deepEqual(calls,['main','other'])
})

test('Agent trees: several idle children do not outrank an executing child', async t => {
  const first = {id:'active',status:'running'}, second = {id:'idle-tree',status:'running'}
  const live = [first,second,{id:'busy',status:'running',root:first},
    {id:'idle1',status:'idle',root:second},{id:'idle2',status:'idle',root:second}]
  const query = treeEndpoint(t,{list:()=>live,get:id=>live.find(a=>a.id===id)}, {
    rootOf:a=>a.root||a,
    listDescendants:async id=>live.filter(a=>a.root?.id===id).map(a=>({id:a.id,parentId:id}))
  })
  const data = await (await query()).json()
  assert.equal(data.rootId,'active')
  assert.equal(data.rows[1].status,'running')
})

test('Agent trees: absent services and failures stay isolated, bounded and cancellable', async t => {
  const absent = treeEndpoint(t)
  assert.equal((await absent()).status,503)
  const live = []
  const agents = {list:()=>live, get:id=>live.find(a=>a.id===id)}
  const unloaded = treeEndpoint(t,agents)
  assert.equal((await unloaded('?root=closed')).status,404)
  assert.equal((await unloaded()).status,503)
  const service = {rootOf:a=>a, listDescendants:async()=>{throw Error('SECRET')}}
  const query = treeEndpoint(t,agents,service)
  assert.equal((await (await query()).json()).rootId,null)
  live.push({id:'main',status:'idle'})
  const failed = await query()
  assert.equal(failed.status,503)
  assert.doesNotMatch(await failed.text(),/SECRET/)
  service.listDescendants = async()=>Array.from({length:300},(_,i)=>({id:'a'+i,parentId:'main'}))
  const tree = await (await query()).json()
  assert.equal(tree.rows.length,256)
  assert.equal(tree.truncated,true)
  const abort = new AbortController()
  let cancelled = 0
  service.listDescendants = (_,signal)=>new Promise(resolve=>signal.addEventListener('abort',()=>{cancelled++;resolve([])}))
  const first=query('',abort.signal), second=query('',abort.signal)
  assert.equal((await query()).status,429)
  abort.abort()
  assert.equal((await first).status,504)
  assert.equal((await second).status,504)
  assert.equal(cancelled,2)
})

test('GPU Lab Web RPC: Web may start after the tool or be replaced',async t=>{
  let mount,tool
  const routes=[]
  apply({
    get:()=>undefined,effect:fn=>t.after(fn()),tools:{register(spec){tool=spec}},
    inject(deps,run){assert.deepEqual(deps,['webServer']);mount=run},
    connection:{fetch:{register(route){routes.push(route)}},rpc:{handle(){assert.fail('RPC must belong to the Web scope')}}}
  })
  assert.equal(tool.name,'gpu_lab')
  const paths=routes.map(r=>r.path)
  assert.equal(new Set(paths).size,7)
  assert.equal(paths.length,7)
  assert.deepEqual(routes.find(r=>r.path==='/api/dsh-gpu-lab/policy').methods,['POST'])
  assert.equal(typeof mount,'function','must subscribe even when webServer is missing at apply time')
  for(let i=0;i<2;i++) {
    const channels=[]
    mount({connection:{rpc:{handle(path,handler){channels.push(path);assert.equal(typeof handler,'function')}}}})
    assert.deepEqual(channels,['/dsh-gpu-lab'])
    assert.deepEqual(routes.map(r=>r.path),paths,'must not re-register the fixed API routes')
  }
})

test('GPU Lab Web RPC: owner-only, fixed operations, cancellation and original validators',async t=>{
  let handle
  apply({get:()=>undefined,inject(_,run){run(this)},effect:fn=>t.after(fn()),tools:{register(){}},
    connection:{fetch:{register(){}},rpc:{handle(channel,handler){assert.equal(channel,'/dsh-gpu-lab');handle=handler}}}})
  const controller=new AbortController()
  const invoke=async (op,arg=null,kind='owner')=>(await handle(op,arg,controller.signal,{principal:{kind}})).value
  for(const op of ['snapshot','origin','agents','nodes','aliases','testSSH','saveNodes','sync']) {
    assert.deepEqual(await invoke(op,null,'share-viewer'),{status:403,data:null})
    assert.deepEqual(await invoke(op,'{}','api'),{status:403,data:null})
  }
  assert.equal((await invoke('register')).status,404)
  assert.equal((await invoke('../other')).status,404)
  assert.equal((await invoke('snapshot',{action:'cancel'})).status,400)
  assert.equal((await invoke('sync','{"action":"cancel"}')).status,400)
  assert.equal((await invoke('saveNodes','{}')).status,400)
  assert.equal((await invoke('testSSH','{"aliases":["-bad"]}')).status,400)
  assert.equal((await invoke('agents','x'.repeat(513))).status,400)
  controller.abort()
  assert.equal((await invoke('snapshot')).status,401)
})

test('Host plugin: real worker, isolated storage, two sessions and a simulated GPU', async t => {
  const home = await mkdtemp(join(tmpdir(), 'gpu-lab-test-'))
  const before = { ...process.env }
  t.after(() => { process.env = before })
  process.env.HOME = home
  process.env.PATH = `${home}:${before.PATH}`
  delete process.env.DSH_GPU_LAB_CONFIG
  await writeFile(join(home, 'nvidia-smi'), `#!/bin/sh
case "$1" in --query-gpu=*) echo x >> "$HOME/samples"; echo '0,FAKE,Demo,0,8192,0,25';; esac\n`, { mode: 0o700 })
  await writeFile(join(home, 'lslocks'), '#!/bin/sh\nexit 0\n', { mode: 0o700 })
  delete process.env.DSH_GPU_LAB_RECORDS
  let api, nodes, ssh, tool, unload, sync, origin, title='Original', targetId, pauseTitle, rpc
  apply({
    inject(_,run){run(this)},
    get(key) {return key==='sessionQuery'?{
      readTitleSnapshots:async ids=>{
        const results=ids.map(sessionId=>({sessionId,status:'fulfilled',value:{title:{title}}}))
        if(pauseTitle)await pauseTitle()
        return results
      },
      observeSession:async id=>({header:{id},events:[{seq:0,type:'turn/start',data:{turn:1}},
        {seq:1,type:'user/message',surfaceOp:'append',data:{id:'prompt',role:'user',source:{kind:'user'},text:'PRIVATE'}},
        {seq:2,type:'tool/call',data:{turn:1,step:1,name:'gpu_lab',callId:'call-b-update',arguments:JSON.stringify({action:'update',id:targetId})}}]})
    }:undefined},
    effect(fn) { unload = fn() },
    connection: { rpc:{handle(_,handler){rpc=handler}},fetch: { register(route) { if(route.path.endsWith('/origin'))origin=route; else if(route.path.endsWith('/research-sync')) sync=route; else if(route.path.endsWith('/nodes/ssh')) ssh=route; else if(route.path.endsWith('/nodes')) nodes=route; else if(route.path==='/api/dsh-gpu-lab') api = route } } },
    tools: { register(spec) { tool = spec } }
  })
  t.after(unload)
  assert.equal(tool.name, 'gpu_lab')
  assert.equal(api.path, '/api/dsh-gpu-lab')
  assert.deepEqual(api.methods, ['GET'])
  const url='http://localhost/api/dsh-gpu-lab/nodes'
  assert.equal(nodes.path,new URL(url).pathname)
  const readNodes=async()=> (await nodes.fetch(new Request(url))).json()
  const saveNodes=(body,headers={'content-type':'application/json','x-gpu-lab':'nodes'})=>nodes.fetch(new Request(url,{method:'POST',headers,body:JSON.stringify(body)}))
  const config=await readNodes()
  const readRPC=async op=>(await rpc(op,null,new AbortController().signal,{principal:{kind:'owner'}})).value
  assert.deepEqual((await readRPC('nodes')).data,config)
  // Replace SSH with a marker executable. No connection is attempted in this test.
  await mkdir(join(home,'.ssh'),{mode:0o700})
  await writeFile(join(home,'.ssh','config'),'Host node-a node-b\n  User private-user\nHost *\n  ForwardAgent no\n',{mode:0o600})
  await writeFile(join(home,'ssh'),'#!/bin/sh\necho "$@" >> "$HOME/invocations"\nexit 255\n',{mode:0o700})
  assert.equal(ssh.path,'/api/dsh-gpu-lab/nodes/ssh')
  const discover=await ssh.fetch(new Request(url+'/ssh'))
  assert.deepEqual(await discover.json(),{aliases:['node-a','node-b']})
  const testAliases=(aliases,headers={'content-type':'application/json','x-gpu-lab':'nodes'})=>ssh.fetch(new Request(url+'/ssh',{method:'POST',headers,body:JSON.stringify({aliases})}))
  assert.equal((await testAliases(['node-b'],{})).status,415)
  assert.equal((await testAliases(['-bad'])).status,400)
  assert.equal((await testAliases(['node-b','unknown'])).status,400)
  const calls=()=>readFile(join(home,'invocations'),'utf8')
  await assert.rejects(calls(),{code:'ENOENT'})
  const checked=await (await testAliases(['node-b'])).json()
  assert.equal(checked.results.length,1)
  assert.equal(checked.results[0].ok,false)
  assert.match(await calls(),/node-b/)
  assert.doesNotMatch(await calls(),/node-a/)
  await writeFile(join(home,'ssh'),`#!/bin/sh
printf '%s\\n' demo-host 'NVIDIA A100' 'NVIDIA A100' 'NVIDIA H100'
`,{mode:0o700})
  const success=await (await testAliases(['node-a'])).json()
  assert.equal(success.results[0].ok,true)
  assert.equal(success.results[0].host,'demo-host')
  assert.deepEqual(success.results[0].gpus,[{name:'NVIDIA A100',count:2},{name:'NVIDIA H100',count:1}])
  assert.deepEqual(await readNodes(),config)
  config.hosts[0].name='Local workstation'
  assert.equal((await saveNodes(config,{})).status,415)
  assert.equal((await saveNodes({...config,action:'cancel'})).status,200)
  assert.equal((await saveNodes(config)).status,400)
  assert.equal((await readNodes()).hosts[0].name,'Local workstation')
  await assert.rejects(tool.execute({action:'nodes_save'}, {agent:{id:'view'}}),/Unknown/)
  await assert.rejects(tool.execute({action:'query'}, {}), /identity/)
  const call = async (id, action, args={}) => JSON.parse(await tool.execute({action,...args}, {agent:{id},callId:`call-${id}-${action}`}))
  const a = await call('a','register',{name:'Demo',vm:'local',gpus:[0],_session:'b'})
  assert.equal(a.session, 'a')
  assert.equal(a.status,'pending')
  assert.equal((await call('b','query')).tasks[0].id, a.id)
  const [view,telemetry,web]=await Promise.all([api.fetch().then(r=>r.json()),call('a','snapshot'),readRPC('snapshot')])
  assert.deepEqual(web,{status:200,data:view})
  assert.deepEqual(telemetry,{hosts:view.hosts,at:view.at,excluded:{}})
  assert.equal(await readFile(join(home,'samples'),'utf8'),'x\n','UI and tool share only the in-flight probe')
  const journal=join(home,'.config','dsh-gpu-lab','research.json')
  assert.deepEqual(sync.methods,['POST'])
  const scan=(body={},headers={'content-type':'application/json','x-gpu-lab':'research'})=>sync.fetch(new Request('http://localhost'+sync.path,{method:'POST',headers,body:JSON.stringify(body)}))
  // Delay title metadata after a real snapshot, then commit changes before it returns.
  const overlap=async change=>{
    const started=Promise.withResolvers(), release=Promise.withResolvers()
    pauseTitle=()=>{pauseTitle=null; started.resolve(); return release.promise}
    const pending=api.fetch()
    await Promise.race([started.promise,pending.then(()=>assert.fail('snapshot did not read titles'))])
    try {await change()} finally {release.resolve()}
    const response=await pending
    assert.equal(response.status,200)
    return response.json()
  }
  assert.equal((await scan({},{})).status,415)
  assert.equal((await scan({root:'/tmp'})).status,400)
  assert.equal((await scan({action:'cancel',id:a.id})).status,400)
  await assert.rejects(call('a','research_sync'),/Unknown/)
  const records=join(home,'.config','dsh-gpu-lab','records')
  await mkdir(records)
  await writeFile(join(records,'WORKLOG.md'),`- 2026-01-02 12:00 计划 ${a.id} 评测结果：准确率 89%。\n`)
  const first=await (await scan()).json()
  assert.equal(first.research.pending[0].id,a.id)
  assert.equal(first.research.sync.scanned,1)
  assert.ok(first.research.pending[0].evidence[0].source.includes('WORKLOG.md'))
  const decision={id:a.id,project:'Lab',line:'Vision',revision:first.research.sync.revision}
  let accepted
  const reclassified=await overlap(async()=>{accepted=await (await scan(decision)).json()})
  assert.equal(reclassified.research.sync.revision,accepted.research.sync.revision)
  assert.equal(reclassified.research.pending.length,0)
  assert.equal(accepted.research.projects[0].lines[0].runs[0].id,a.id)
  assert.equal((await scan(decision)).status,409)
  const second=await (await scan()).json()
  assert.equal(second.research.sync.reused,1)
  assert.equal(second.research.pending.length,0)
  assert.equal(second.tasks[0].status,'pending')
  const auto={auto:true,revision:second.research.sync.revision}
  assert.equal((await scan({...auto,auto:1})).status,400)
  assert.equal((await scan({...auto,extra:'x'})).status,400)
  const classified=await (await scan(auto)).json()
  assert.equal(classified.research.assignments[0].method,'manual')
  assert.equal((await scan(auto)).status,409)
  await writeFile(join(records,'benchmark_results_log.md'),'## 2025-07-03 · Flow-GRPO 训练结果\n实验结果：有改善。\n## 2025-07-04 · BEV 备忘\n后续实验仍需验证。\n')
  const updated=await (await scan()).json()
  assert.equal(updated.research.sync.historyCount,1)
  const candidate=updated.research.pending.find(x=>x.historyKey)
  assert.ok(candidate&&!candidate.id)
  const pick={historyKey:candidate.historyKey,project:'Lab',line:'Vision',revision:updated.research.sync.revision}
  const reviewed=await (await scan(pick)).json()
  assert.equal(reviewed.research.sync.historyCount,2)
  assert.equal(reviewed.tasks.length,1)
  assert.equal((await scan(pick)).status,409)
  await writeFile(journal,JSON.stringify({projects:[{name:'Lab',lines:[{name:'Vision',status:'active',runs:[{id:a.id,result:'Not evaluated'}]}]}]}))
  const response = await api.fetch()
  assert.equal(response.status,200)
  assert.equal(response.headers.get('cache-control'),'no-store')
  const data = await response.json()
  assert.equal(data.hosts[0].name,'Local workstation')
  assert.equal(data.hosts[0].cards[0].name,'Demo')
  assert.equal(data.tasks.length,1)
  assert.equal(data.research.projects[0].lines[0].runs[0].id,data.tasks[0].id)
  assert.equal(data.research.projects[0].lines[0].runs.length,1)
  assert.equal(data.research.projects[0].lines[0].runs[0].result,'Not evaluated')
  assert.equal(data.research.projects[0].lines[0].runs[0].evidence.length,1)
  await writeFile(journal,'{')
  assert.equal((await scan()).status,503)
  const malformed=await (await api.fetch()).json()
  assert.equal(malformed.research.error,true)
  assert.equal(malformed.tasks.length,1)
  targetId=a.id
  assert.equal(data.tasks[0].sourceTitle,'Original')
  const renamed=await overlap(async()=>{
    title='Renamed'
    await call('b','update',{id:a.id,status:'queued',_callId:'forged'})
  })
  assert.equal(renamed.tasks[0].sourceSession,'b')
  assert.equal(renamed.tasks[0].status,'queued')
  const changed=await overlap(async()=>{
    const latest=await readNodes()
    latest.hosts[0].name='Edited during collection'
    assert.equal((await saveNodes(latest)).status,200)
  })
  assert.equal(changed.hosts[0].name,'Edited during collection')
  const current=(await (await api.fetch()).json()).tasks[0]
  assert.equal(current.sourceSession,'b')
  assert.equal(current.sourceTitle,'Renamed')
  const lookup=id=>origin.fetch(new Request('http://localhost'+origin.path+'?plan='+id))
  assert.equal((await lookup('bad')).status,400)
  assert.deepEqual(await (await lookup(a.id)).json(),{sessionId:'b',eventId:1,messageId:'prompt'})
  const savePolicy=async(body,kind='owner')=>(await rpc('savePolicy',JSON.stringify(body),new AbortController().signal,{principal:{kind}})).value
  const draft={revision:view.policy.revision,excluded:{local:[0]}}
  await assert.rejects(call('view','policy_save',draft),/Unknown/)
  assert.equal((await savePolicy(draft,'guest')).status,403)
  assert.equal((await savePolicy({...draft,action:'cancel'})).status,400)
  assert.equal((await savePolicy({...draft,excluded:{local:[true]}})).status,400)
  const updatedView=await overlap(async()=>assert.equal((await savePolicy(draft)).status,200))
  assert.equal(updatedView.hosts[0].cards[0].excluded,true)
  assert.equal((await savePolicy(draft)).status,409)
  assert.deepEqual((await call('a','query')).excluded,draft.excluded)
  assert.equal((await call('a','check',{id:a.id})).clear,false)
  assert.equal((await call('a','reserve',{id:a.id})).reserved,false)
  assert.equal((await savePolicy({revision:updatedView.policy.revision,excluded:{}})).status,200)
  assert.equal((await call('a','check',{id:a.id})).clear,true)
  assert.ok((await call('a','reserve',{id:a.id})).until > Date.now()/1000)
  assert.equal((await call('b','reserve',{id:a.id})).reserved,false)
  await assert.rejects(call('b','cancel',{id:a.id}))
  assert.equal((await call('a','complete',{id:a.id})).status,'done')
})
