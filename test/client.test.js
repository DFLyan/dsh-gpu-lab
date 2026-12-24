import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { runInNewContext } from 'node:vm'

// Smoke test the actual client factory without a browser or any network access.
const script = await readFile(new URL('../client.js', import.meta.url), 'utf8')
const legacy=['overview','running','queue','submissions','chart','alerts']
for (const lang of ['zh','en']) test(`client: ${lang}, eight sections, preferences, research and agent refresh`, async t => {
  let factory, page, cursor, saved, opened, selected
  saved=JSON.stringify({visible:lang==='zh'?legacy:[...legacy,'agents'],sectionsVersion:lang==='zh'?undefined:2,active:'chart',seconds:15})
  const dict={}
  const catalog={hiddenId:{title:'First title'}}
  const values = []
  const effects=[],requests=[]
  t.after(()=>{for(const effect of effects)effect?.cleanup?.()})
  const fetch=(url,{signal,...options})=>new Promise(resolve=>requests.push({url,signal,...options,respond:(data,status=200)=>resolve({status,ok:!!data&&status<400,json:async()=>data})}))
  const react = {
    useSyncExternalStore:(_,get)=>get(),
    createElement: (type, props, ...children) => ({type,props,children}),
    useEffect(fn,deps) {
      const idx=cursor++,previous=effects[idx]
      if(previous&&deps.every((x,i)=>Object.is(previous.deps[i],x)))return
      previous?.cleanup?.()
      effects[idx]={deps,cleanup:fn()}
    },
    useState(initial) {
      const i = cursor++
      if (!(i in values)) values[i] = initial
      return [values[i], value => { values[i] = typeof value==='function'?value(values[i]):value }]
    }
  }
  const loader = { load(spec) { factory = spec.factory } }
  const connection={}
  runInNewContext(script, { fetch,AbortController,URLSearchParams,setTimeout,clearTimeout,window: { __ModuleLoader__: loader,localStorage:{getItem:()=>saved||null,setItem:(_,s)=>{saved=s}} } })
  factory(() => react).apply({
    connection,
    sessions:{list:{getSnapshot:()=>({byId:catalog})}},
    locale: { register(_, all) { Object.assign(dict,all[lang]) }, bind: () => key => { assert.ok(dict[key]); return dict[key] } },
    layout:{selectPanel:id=>{selected=id}},
    sidebarRight:{mounted:{getSnapshot:()=> 'session'},openTab:k=>{opened=k}},
    sidebarRightTabs:{register:()=>()=>{}},
    slots: { inject: (_, fn) => fn(), register(spec, component) { if (spec.name === 'main') page = component } },
    effect() {}
  })
  function render() { cursor = 0; return page() }
  function buttons(node) {
    if (!node?.children) return []
    return node.type === 'button' ? [node] : node.children.flatMap(buttons)
  }
  function interval(node) {
    if(node?.props?.type==='number') return node.props
    return node?.children?.map(interval).find(Boolean)
  }
  assert.equal(interval(render()).value,15)
  assert.ok(buttons(render()).find(b=>b.children[0]===dict.chart).props['aria-pressed'])
  assert.ok(buttons(render()).some(b=>b.children[0]===dict.agents))
  assert.ok(buttons(render()).some(b=>b.children[0]===dict.research))
  function find(node,predicate) {
    if(predicate(node))return node
    return node?.children?.map(c=>find(c,predicate)).find(Boolean)
  }
  find(render(),n=>n?.type==='label'&&n.children.includes(dict.research)).children[0].props.onChange({target:{checked:false}})
  assert.ok(!buttons(render()).some(b=>b.children[0]===dict.research))
  find(render(),n=>n?.type==='label'&&n.children.includes(dict.agents)).children[0].props.onChange({target:{checked:false}})
  assert.deepEqual(JSON.parse(saved).visible,legacy)
  assert.ok(!buttons(render()).some(b=>b.children[0]===dict.agents))
  buttons(render()).find(b=>b.children[0]===dict.pause).props.onClick()
  for(const n of [5,3600,27,4,3601,7.5,'']) {
    interval(render()).onChange({target:{value:String(n)}})
    interval(render()).onBlur()
    assert.equal(JSON.parse(saved).seconds,[5,3600,27].includes(n)?n:27)
    assert.equal(JSON.parse(saved).auto,false)
  }
  buttons(render()).find(b=>b.children[0]===dict.reset).props.onClick()
  assert.equal(interval(render()).value,15)
  buttons(render())[0].props.onClick()
  for (const [idx,key] of [...legacy,'agents','research'].entries()) {
    const btn = buttons(render()).find(b => b.children[0].startsWith(dict[key]))
    btn.props.onClick()
    const view = render()
    assert.ok(JSON.stringify(view).includes(dict.mock))
    if(key==='queue'||key==='chart') {
      assert.ok(!JSON.stringify(view).includes('Training • demo'))
      assert.ok(JSON.stringify(view).includes('Validation • demo'))
    }
    if(key==='submissions')assert.ok(JSON.stringify(view).includes('Training • demo'))
    if(key==='running') {
      assert.ok(JSON.stringify(view).includes(dict.started))
      assert.ok(JSON.stringify(view).includes(`${dict.duration} 2${dict.hours} 30${dict.mins}`))
    }
    const nav=buttons(find(view,n=>n?.type==='nav'))
    assert.equal(nav.length,8)
    assert.equal(nav[idx].props['aria-pressed'],true)
    if(key==='research') {
      const component=find(view,n=>n?.type?.name==='Research')
      const draw=overrides=>{render();return component.type({...component.props,...overrides})}
      const metrics=tree=>find(tree,n=>n?.props?.className==='stats').children.map(x=>x.children[1].children[0])
      const first=draw(),text=JSON.stringify(first)
      assert.deepEqual(metrics(first),[1,2,1,1])
      for(const s of [dict.exampleQuestion,dict.exampleFinding,dict.exampleResult,dict.exampleNext,dict.noResult,'demo/pilot.md',
        '3600 / 6000','3500','0.318','GPU 0, 1','ETA','/demo/vision.log','Training • demo','Validation • demo'])assert.ok(text.includes(s),s)
      assert.ok(!text.includes('Ablation • demo'))
      const staleSchema=draw({demo:false,research:{...component.props.research,sync:{revision:'old',requiresScan:true,historyRemovedCount:6}}})
      assert.ok(JSON.stringify(staleSchema).includes(dict.rescan))
      assert.ok(JSON.stringify(staleSchema).includes('6 '+dict.removedHistory))
      assert.ok(buttons(staleSchema).find(n=>n.children[0]===dict.syncAuto).props.disabled)
      assert.equal(text.split('/demo/vision.log').length,2,'telemetry once across several stages')
      const research={projects:[{name:'P',lines:[{name:'L',runs:[{id:'demo-0',activity:{text:'<a>latest',source:'note.md'}},
        {id:'demo-0'},{id:'demo-01'},{name:'Historical only',result:'Recorded'}]}]}]}
      const custom=draw({research,stale:true,jobs:[{plan_id:'demo-0',vm:'local',gpus:[0],log:'log',loss:0,step:0,saved:0},{plan_id:'demo',summary:'Unrelated'}, {summary:'No ID'}]})
      assert.deepEqual(metrics(custom),[1,2,1,0])
      const log=JSON.stringify(custom)
      for(const s of [dict.oldSample,dict.latestRecord,'<a>latest','note.md',dict.notRegistered,'Loss 0','Recorded'])assert.ok(log.includes(s),s)
      assert.ok(!log.includes('Unrelated')&&!log.includes('No ID')&&!log.includes(dict.researchLog+' · log'))
      assert.ok(JSON.stringify(draw({research:{error:true}})).includes(dict.researchError))
      assert.ok(JSON.stringify(draw({research:undefined})).includes(dict.researchEmpty))
      find(first,n=>n?.type==='select').props.onChange({target:{value:dict.exampleAudio}})
      const second=draw()
      assert.deepEqual(metrics(second),[1,0,0,0])
      assert.ok(JSON.stringify(second).includes(dict.exampleNoise))
      assert.ok(!JSON.stringify(second).includes('Training • demo'))
      const command=(tree,key)=>buttons(tree).find(b=>b.children[0]===dict[key]).props
      const mutate=(tree,key,value)=>find(tree,n=>n?.props?.['aria-label']===dict[key]).props.onChange({target:{value}})
      const previous=requests.length
      assert.equal(command(first,'syncNow').disabled,true)
      await command(first,'syncNow').onClick()
      assert.equal(command(first,'syncAuto').disabled,true)
      await command(first,'syncAuto').onClick()
      assert.equal(requests.length,previous,'demo cannot touch real records')
      let stored={research:{projects:[]},tasks:[]}
      const redraw=()=>draw({...stored,demo:false,onSynced:patch=>{stored=patch}})
      assert.ok(JSON.stringify(redraw()).includes(dict.syncNoCandidates))
      assert.equal(command(redraw(),'syncAuto').disabled,true)
      assert.equal(requests.length,previous)
      const update=command(redraw(),'syncNow').onClick()
      const req=requests.at(-1)
      assert.equal(req.url,'/api/dsh-gpu-lab/research-sync')
      assert.equal(req.method,'POST');assert.equal(req.headers['x-gpu-lab'],'research')
      assert.equal(req.headers['Content-Type'],'application/json');assert.equal(req.body,'{}')
      assert.ok(command(redraw(),'syncBusy').disabled)
      const evidence=[{text:'<data>literal',source:'example.md:5',date:'2026-01-01',kind:'log'}]
      const pending=[{id:'000000000001',name:'New trial',evidence}]
      const sync={at:12345,scanned:3,reused:2,skipped:1,linked:0,revision:'r1'}
      req.respond({research:{projects:[],pending,sync},tasks:[]});await update
      const review=redraw()
      for(const s of [dict.syncOk,dict.syncPending,dict.syncScanned+' 3','New trial','<data>literal','example.md:5'])assert.ok(JSON.stringify(review).includes(s),s)
      command(review,'syncReview').onClick()
      assert.ok(command(redraw(),'syncConfirm').disabled)
      mutate(redraw(),'syncNewProject',' Project ');mutate(redraw(),'syncNewLine',' Alpha ')
      const submit=command(redraw(),'syncConfirm').onClick()
      assert.deepEqual(JSON.parse(requests.at(-1).body),{id:pending[0].id,revision:'r1',project:'Project',line:'Alpha'})
      const projects=[{name:'Project',lines:[{name:'Alpha',autoNext:['Check signals'],runs:[pending[0]]}]}]
      requests.at(-1).respond({research:{projects,pending:[],sync:{...sync,revision:'r2'}},tasks:[{id:pending[0].id,name:'Active trial',sessionTitle:'Trial chat'}]});await submit
      const assigned=JSON.stringify(redraw())
      for(const s of [dict.syncAssigned,dict.syncNext,'Check signals','Trial chat','<data>literal'])assert.ok(assigned.includes(s),s)
      assert.ok(!assigned.includes(dict.syncPending))
      const trial={...stored.tasks[0],sourceAction:'update',sourceSession:'hiddenId',status:'queued'}
      for(const jobs of [[],[{plan_id:trial.id,vm:'local',gpus:[1]}]]) {
        const link=find(draw({...stored,tasks:[trial],jobs,demo:false}),x=>x?.type?.name==='OriginLink')
        assert.equal(buttons(link.type(link.props))[0].children[0],catalog.hiddenId.title)
        catalog.hiddenId.title='New title'
        const renamed=link.type(link.props)
        assert.equal(buttons(renamed)[0].children[0],'New title')
        assert.ok(!JSON.stringify(renamed).includes('hiddenId'))
      }
      stored.research.pending=[{id:'000000000002',name:'Review me'}]
      command(redraw(),'syncReview').onClick()
      mutate(redraw(),'syncLine','existing:Alpha')
      const conflict=command(redraw(),'syncConfirm').onClick()
      assert.deepEqual(JSON.parse(requests.at(-1).body),{id:'000000000002',revision:'r2',project:'Project',line:'Alpha'})
      requests.at(-1).respond({error:'PRIVATE'},409);await conflict
      assert.ok(JSON.stringify(redraw()).includes(dict.syncChanged)&&!JSON.stringify(redraw()).includes('PRIVATE'))
      stored.research.sync.revision='r3'
      assert.ok(command(redraw(),'syncConfirm').disabled,'draft cannot use a revised catalog without review')
      command(redraw(),'syncClose').onClick()
      const historyKey='a'.repeat(64)
      const history=[{topic:'R',name:'Earlier',source:'study.md:4',kind:'plan',text:'Protocol',date:'2026-01-01'},
        {topic:'R',name:'Updated',source:'notes.md:7',kind:'correction',text:'Revised baseline',date:'2026-01-12'}]
      const group={historyKey,name:'Old study',evidence:history}
      stored={research:{projects:[],pending:[group,{historyKey:'b'.repeat(64),name:'Another study',evidence:[]}],sync:{...sync,revision:'r4',historyCount:0,historyScanned:6,historyReused:7,historySkipped:8}},tasks:[]}
      const unlinked=JSON.stringify(redraw())
      for(const part of [dict.historyFiles,dict.historyUnlinked,dict.syncScanned+' 6',dict.syncReused+' 7',dict.syncSkipped+' 8'])assert.ok(unlinked.includes(part))
      assert.ok(!unlinked.includes('ID undefined'))
      command(redraw(),'syncReview').onClick()
      assert.equal(buttons(redraw()).filter(b=>b.children[0]===dict.syncConfirm).length,1)
      mutate(redraw(),'syncNewProject','Legacy');mutate(redraw(),'syncNewLine','Studies')
      const confirm=command(redraw(),'syncConfirm').onClick()
      assert.deepEqual(JSON.parse(requests.at(-1).body),{historyKey,revision:'r4',project:'Legacy',line:'Studies'})
      const archived={name:'Legacy',lines:[{name:'Studies',status:'historical',history}]}
      requests.at(-1).respond({research:{projects:[...projects,archived],pending:[],sync:{...sync,revision:'r5',historyCount:2}},tasks:[]});await confirm
      const past=redraw(),record=JSON.stringify(past)
      assert.deepEqual(metrics(past),[1,0,0,0,2])
      for(const s of [dict.historyLabel,dict.historyNote,dict.historyCount+' · 2',dict.historyCorrection,dict.historyEvidence+' · 2',dict.historyLatest+' · 2026-01-12','Revised baseline','study.md:4','notes.md:7'])assert.ok(record.includes(s),s)
      assert.ok(!record.includes(dict.noRuns)&&!record.includes(historyKey)&&!record.includes(dict.records+' · '))
      assert.ok(record.indexOf('Updated')<record.indexOf('Earlier'))
      stored.research.pending=[group,pending[0],{id:'000000000099',name:'Unmatched'}]
      const auto=command(redraw(),'syncAuto').onClick()
      assert.ok(command(redraw(),'autoBusy').disabled)
      assert.deepEqual(JSON.parse(requests.at(-1).body),{auto:true,revision:'r5'})
      const trialRow={...pending[0],project:'Project',line:'Alpha',method:'title',match:'trial',count:1}
      const historyRow={...group,project:'Legacy',line:'Studies',method:'history',match:'R',count:2}
      const classified={...stored.research,pending:[{id:'000000000099',name:'Unmatched'}],sync:{...sync,revision:'r6'},
        assignments:[trialRow,historyRow,{...trialRow,id:'000000000003',method:'similar'},{...trialRow,id:'000000000004',method:'topic'}]}
      requests.at(-1).respond({research:classified,tasks:[]});await auto
      for(const s of [dict.autoAdded+' 2',dict.syncPending+' 3 → 1',dict.autoReview])assert.ok(JSON.stringify(redraw()).includes(s),s)
      const again=command(redraw(),'syncAuto').onClick()
      requests.at(-1).respond({research:classified,tasks:[]});await again
      assert.ok(JSON.stringify(redraw()).includes(dict.autoNone))
      const managed=()=>find(redraw(),n=>n?.props?.className==='rs-manage')
      const managedText=JSON.stringify(managed())
      for(const part of [dict.syncManage+' · 4',dict.syncPolicy,dict.syncByTitle+' · trial',dict.syncByHistory+' · R',dict.syncBySimilar,dict.syncByTopic,dict.syncGroup+' × 2','Project / Alpha','Legacy / Studies'])assert.ok(managedText.includes(part),part)
      assert.ok(!managedText.includes('Unmatched')&&JSON.stringify(redraw()).includes('Unmatched'))
      const selected=key=>find(managed(),n=>n?.props?.['aria-label']===dict[key]).props.value
      command(managed(),'syncAdjust').onClick()
      assert.equal(selected('syncProject'),'existing:Project')
      assert.equal(selected('syncLine'),'existing:Alpha')
      mutate(managed(),'syncProject','existing:Legacy');mutate(managed(),'syncLine','existing:Studies')
      const move=command(managed(),'syncConfirm').onClick()
      assert.deepEqual(JSON.parse(requests.at(-1).body),{id:trialRow.id,project:'Legacy',line:'Studies',revision:'r6'})
      const manual={...trialRow,project:'Legacy',line:'Studies',method:'manual',match:''}
      requests.at(-1).respond({research:{...classified,assignments:[manual,historyRow],sync:{...sync,revision:'r7'}},tasks:[]});await move
      assert.ok(JSON.stringify(managed()).includes(dict.syncManual))
      buttons(managed()).filter(b=>b.children[0]===dict.syncAdjust)[1].props.onClick()
      assert.equal(selected('syncProject'),'existing:Legacy')
      assert.equal(selected('syncLine'),'existing:Studies')
      mutate(managed(),'syncProject','existing:Project');mutate(managed(),'syncLine','existing:Alpha')
      const moveGroup=command(managed(),'syncConfirm').onClick()
      assert.deepEqual(JSON.parse(requests.at(-1).body),{historyKey,project:'Project',line:'Alpha',revision:'r7'})
      requests.at(-1).respond({research:{...classified,assignments:[manual],sync:{...sync,revision:'r8'}},tasks:[]});await moveGroup
      const devices=draw({research:{projects:[{name:'Test',lines:[{name:'A',runs:['a','a','b','c','d'].map(id=>({id}))}]}]},
        nodeLabel:vm=>'Node '+vm,jobs:[{plan_id:'c',vm:'1',gpus:[7]}],tasks:['a','b','c','d'].map((id,i)=>({id,name:'Job '+id,vm:i?'2':'1',gpus:[i,i+4],status:i===3?'pending':'queued'}))})
      const queueText=JSON.stringify(find(devices,n=>n?.props?.className==='rs-devices'))
      assert.ok(JSON.stringify(devices).includes(dict.planPending))
      for(const value of ['Node 1 · GPU 0, 4','Node 2 · GPU 1, 5','Job a','Job b'])assert.equal(queueText.split(value).length,2)
      assert.ok(!queueText.includes('Job c')&&!queueText.includes('Job d'))
      const mixed=()=>draw({research:{projects:[{name:'Legacy',lines:[...archived.lines,
        {name:'Scheduled',runs:[{id:'next'}]},{name:'Training',runs:[{id:'now'}]}]}]},
        tasks:[{id:'next',status:'queued',name:'Next'}],jobs:[{plan_id:'now',vm:'local',gpus:[0],step:7,saved:3,total:10},{plan_id:'now',vm:'local',gpus:[1],step:6,saved:3,total:10}]})
      const cards=()=>find(mixed(),n=>n?.props?.className==='rs-cards').children
      assert.deepEqual(Array.from(cards(),card=>find(card,n=>n?.type==='h3').children[0].children[0].children[0]),['Training','Scheduled','Studies'])
      assert.equal(find(cards()[0],n=>n?.type==='progress').props.value,6)
      assert.ok(JSON.stringify(cards()[0]).includes(dict.researchSaved+' 3'))
      const openStates=()=>Array.from(cards(),x=>x.props['data-open'])
      assert.deepEqual(openStates(),[false,false,false])
      buttons(cards()[0])[0].props.onClick()
      assert.deepEqual(openStates(),[true,false,false])
      command(mixed(),'collapseLines').onClick()
      assert.deepEqual(openStates(),[false,false,false])
      command(mixed(),'expandLines').onClick()
      assert.deepEqual(openStates(),[true,true,true])
      for(const [filter,name] of [['past','Studies'],['plans','Scheduled'],['live','Training']]){
        buttons(mixed()).find(b=>b.props.key===filter).props.onClick()
        assert.equal(cards().length,1)
        assert.equal(find(cards()[0],n=>n?.type==='h3').children[0].children[0].children[0],name)
      }
    }
    if(key==='agents') {
      const tree=find(view,n=>n?.props?.className==='gpu-agents')
      const text=JSON.stringify(tree)
      for(const s of [dict.agentInfo,dict.agentDemoReview,'train/eval',dict.agentIdle,'GPU 0, 1',dict.modelUsed,'Example-Model',dict.modelUnknown])assert.ok(text.includes(s))
      assert.ok(!text.includes('Ablation • demo'))
      const child=find(tree,n=>n?.props?.['data-state']==='running')
      assert.ok(JSON.stringify(child).includes('Validation • demo'))
      assert.ok(!JSON.stringify(child).includes('Training • demo'))
      assert.ok(text.includes('prepare'))
      find(tree,n=>n?.type==='input'&&n.props.type==='checkbox').props.onChange({target:{checked:true}})
      const filtered=JSON.stringify(render())
      assert.ok(filtered.includes('Training • demo')&&filtered.includes('Validation • demo'))
      assert.ok(!filtered.includes('prepare'))
      find(view,n=>n?.type==='select').props.onChange({target:{value:'demo-other'}})
      const other=JSON.stringify(render())
      assert.ok(other.includes('Ablation • demo')&&other.includes(dict.agentNoChildren))
      assert.ok(!other.includes('train/eval'))
    }
  }
  const goto=k=>buttons(find(render(),n=>n?.type==='nav')).find(b=>b.children[0].startsWith(dict[k])).props.onClick()
  goto('running')
  buttons(render()).find(b=>b.children[0]===dict.inspectPlan).props.onClick()
  assert.ok(JSON.stringify(render()).includes('Training • demo')&&!JSON.stringify(render()).includes('Validation • demo'))
  buttons(render()).find(b=>b.children[0]===dict.clearFilter).props.onClick()
  const search=()=>find(render(),n=>n?.props?.type==='search')
  search().props.onChange({target:{value:'demo-1'}})
  assert.ok(JSON.stringify(render()).includes('Validation • demo')&&!JSON.stringify(render()).includes('Ablation • demo'))
  goto('queue')
  assert.equal(search().props.value,'')
  const only=k=>buttons(render()).find(b=>b.props['aria-label']===dict.only+' '+dict[k]).props.onClick()
  only('submissions')
  assert.deepEqual(JSON.parse(saved).visible,['submissions'])
  assert.ok(JSON.stringify(render()).includes('Validation • demo'))
  assert.ok(!JSON.stringify(render()).includes('Vision • demo'))
  only('overview')
  assert.ok(JSON.stringify(render()).includes('demo-01'))
  assert.ok(!buttons(render()).some(b=>b.children[0]===dict.gpuPolicy))
  assert.ok(!JSON.stringify(render()).includes('Vision • demo'))
  const agentCalls=()=>requests.filter(r=>r.url.includes('/agents'))
  assert.equal(agentCalls().length,0,'demo and other pages never request session trees')
  buttons(render()).find(b=>b.children[0]===dict.live).props.onClick()
  buttons(render()).find(b=>b.children[0]===dict.pause).props.onClick()
  only('agents')
  render()
  assert.equal(agentCalls().length,1)
  const first=agentCalls()[0]
  assert.equal(first.url,'/api/dsh-gpu-lab/agents')
  const roots=[{id:'one',name:'GPU review'},{id:'two/other',name:'GPU review'}]
  first.respond({roots,rootId:'one',rows:[{id:'one',name:'lead',depth:0,status:'running'},
    {id:'nested',name:'nested name',depth:1,parentId:'one',status:'running'}],at:1234})
  await new Promise(resolve=>setImmediate(resolve))
  const tree=render()
  assert.deepEqual(find(tree,n=>n?.type==='select').children.map(n=>n.children[0]),['GPU review (1)','GPU review (2)'])
  assert.ok(!JSON.stringify(tree).includes('ID nested'))
  assert.ok(JSON.stringify(tree).includes('nested name'),'agent tree renders before telemetry loads')
  find(tree,n=>n?.type==='select').props.onChange({target:{value:roots[1].id}})
  assert.ok(!JSON.stringify(render()).includes('nested name'))
  const second=agentCalls().at(-1)
  assert.equal(second.url,'/api/dsh-gpu-lab/agents?root=two%2Fother')
  find(render(),n=>n?.type==='select').props.onChange({target:{value:'one'}})
  render()
  assert.ok(second.signal.aborted)
  second.respond({roots,rootId:roots[1].id,rows:[{id:'x',name:'expired name',status:'running'}],at:1235})
  agentCalls().at(-1).respond(null)
  await new Promise(resolve=>setImmediate(resolve))
  assert.ok(!JSON.stringify(render()).includes('expired name'))
  assert.ok(JSON.stringify(render()).includes(dict.agentError))
  buttons(render()).find(b=>b.children[0]===dict.agentReset).props.onClick()
  render()
  assert.equal(agentCalls().at(-1).url,first.url)
  agentCalls().at(-1).respond({roots,rootId:'one',rows:[],at:1236})
  await new Promise(resolve=>setImmediate(resolve))
  find(render(),n=>n?.type==='select').props.onChange({target:{value:'one'}})
  render();agentCalls().at(-1).respond(null,404)
  await new Promise(resolve=>setImmediate(resolve))
  assert.ok(JSON.stringify(render()).includes(dict.rootGone))
  buttons(render()).find(b=>b.children[0]===dict.agentReset).props.onClick()
  render()
  only('overview');render()
  assert.ok(agentCalls().at(-1).signal.aborted)
  agentCalls().at(-1).respond(null)
  await new Promise(resolve=>setImmediate(resolve))
  const snapshots=()=>requests.filter(r=>r.url==='/api/dsh-gpu-lab')
  const current=()=>snapshots().at(-1)
  const record={id:'plan',name:'Active plan',status:'queued',vm:'one',gpus:[0,1],until:200,sessionTitle:'A title'}
  const policy={revision:'0',excluded:{removed:[31],offline:[4]}}
  const fixture={at:100,policy,hosts:[{vm:'one',at:98,cards:[{i:0,pids:[41]},{i:1,pids:[42]},{i:12,pids:[43,44],external:1,unknown:1}],jobs:[0,1].map(i=>({ownAccount:true,plan_id:'plan',name:'Fit',gpus:[i],pids:[String(41+i)],parent:41+i,step:8,saved:5,total:10})).concat([{ownAccount:false,plan_id:'plan',name:'External',gpus:[0]},{plan_id:'plan',name:'Unverified',gpus:[1]}])},
    {vm:'late',at:30,cards:[{i:0,pids:[49]}],jobs:[{ownAccount:true,plan_id:'late',name:'Expired process',gpus:[0],pids:[49]}]},
    {vm:'offline',cards:[],jobs:[],warnings:['Offline']}],tasks:[record,{...record,id:'unverified',vm:'offline',name:'Unverified plan'},{...record,id:'late',vm:'late',name:'Late plan',gpus:[0]}],research:{projects:[]}}
  current().respond(fixture)
  await new Promise(resolve=>setImmediate(resolve))
  const overview=JSON.stringify(render())
  assert.ok(overview.includes(dict.partial)&&!overview.includes(dict.conflict))
  assert.ok(overview.includes(dict.lateNode))
  for(const s of [dict.externalGpu+' 1',dict.unknownGpu+' 1','v1.1.0'])assert.ok(overview.includes(s),s)
  const action=key=>buttons(render()).find(b=>b.children[0]===dict[key]).props
  const check=label=>find(render(),n=>n?.props?.['aria-label']===label)?.props
  action('gpuPolicy').onClick()
  assert.ok(check('removed · GPU 31').checked&&check('offline · GPU 4').checked)
  assert.equal(check('one · GPU 2'),undefined)
  check('one · GPU 12').onChange()
  action('policyCancel').onClick();action('gpuPolicy').onClick()
  assert.equal(check('one · GPU 12').checked,false)
  check('one · GPU 12').onChange()
  const save=action('policySave').onClick(),post=requests.at(-1)
  assert.equal(post.url,'/api/dsh-gpu-lab/policy');assert.equal(post.method,'POST');assert.equal(post.headers['x-gpu-lab'],'policy')
  assert.deepEqual(JSON.parse(post.body),{revision:'0',excluded:{...policy.excluded,one:[12]}})
  post.respond({},409);await save
  assert.ok(JSON.stringify(render()).includes(dict.policyConflict))
  action('policyReload').onClick();render();current().respond(fixture);await new Promise(resolve=>setImmediate(resolve))
  action('gpuPolicy').onClick();action('policyReset').onClick()
  const clear=action('policySave').onClick()
  assert.deepEqual(JSON.parse(requests.at(-1).body),{revision:'0',excluded:{}})
  const empty={revision:'v2',excluded:{}}
  requests.at(-1).respond(empty);await clear;render()
  current().respond({...fixture,policy:empty});await new Promise(resolve=>setImmediate(resolve))
  assert.ok(JSON.stringify(render()).includes(dict.policySaved))
  only('queue')
  assert.ok(JSON.stringify(render()).includes(dict.uncertain)&&!JSON.stringify(render()).includes('Active plan'))
  only('research')
  const researchProps=()=>find(render(),n=>n?.type?.name==='Research').props
  assert.deepEqual(Array.from(researchProps().tasks,x=>x.status),['running','uncertain','uncertain'])
  assert.equal(researchProps().jobs.length,2)
  assert.equal(record.status,'queued')
  researchProps().onSynced({tasks:[{...record,sessionTitle:undefined}],research:{projects:[],sync:{revision:'new'}}})
  assert.equal(researchProps().tasks[0].status,'running')
  assert.equal(researchProps().research.sync.revision,'new')
  for(const gpus of [[0],[0,1,2,3]]) {
    researchProps().onSynced({tasks:[{...record,gpus}],research:{projects:[]}})
    assert.equal(researchProps().tasks[0].status,'uncertain')
    assert.ok(researchProps().jobs.every(j=>!j.plan_id))
  }
  current().respond(fixture)
  await new Promise(resolve=>setImmediate(resolve))
  buttons(render()).find(b=>b.children[0]===dict.resume).props.onClick();render()
  current().respond(fixture);await new Promise(resolve=>setImmediate(resolve))
  assert.equal(researchProps().stale,false,'a failed node does not invalidate healthy nodes')
  const beforePause=snapshots().length
  buttons(render()).find(b=>b.children[0]===dict.pause).props.onClick();render()
  assert.equal(snapshots().length,beforePause)
  assert.ok(researchProps().stale)
  buttons(render()).find(b=>b.children[0]===dict.refresh).props.onClick();render()
  assert.equal(snapshots().length,beforePause+1)
  current().respond({hosts:[{}]});await new Promise(resolve=>setImmediate(resolve))
  assert.ok(JSON.stringify(render()).includes(dict.sampleFailed))
  assert.equal(researchProps().jobs.length,2)
  const originalRequests=requests.length, calls=[]
  connection.rpc={async call(channel,op,arg,signal){
    calls.push([channel,op,arg,signal.aborted])
    if(calls.length===2)throw Error('transport failure: HTTP 401')
    return {ok:true,value:calls.length===1?{status:403,data:null}:{status:200,data:fixture}}
  }}
  for(const key of ['ownerOnly','signIn',null]) {
    buttons(render()).find(b=>b.children[0]===dict.refresh).props.onClick();render()
    await new Promise(resolve=>setImmediate(resolve))
    const alert=find(render(),n=>n?.props?.role==='alert')
    if(key)assert.ok(JSON.stringify(alert).includes(dict[key]));else assert.equal(alert,undefined)
    assert.equal(researchProps().jobs.length,2)
  }
  assert.equal(requests.length,originalRequests,'never replay denied requests via fetch')
  assert.deepEqual(calls,Array(3).fill(['/dsh-gpu-lab','snapshot',null,false]))
  action('gpuPolicy').onClick();check('removed · GPU 31').onChange()
  connection.rpc.call=async(channel,op,arg)=>{
    assert.equal(channel,'/dsh-gpu-lab');assert.equal(op,'savePolicy')
    assert.deepEqual(JSON.parse(arg),{revision:'0',excluded:{offline:[4]}})
    return {ok:true,value:{status:409,data:{}}}
  }
  await action('policySave').onClick();assert.ok(JSON.stringify(render()).includes(dict.policyConflict))
  connection.rpc.call=async()=>({ok:true,value:{status:200,data:{...fixture,policy:{revision:'v3',excluded:{one:[12]}},
    hosts:[{...fixture.hosts[0],jobs:[{ownAccount:false,plan_id:'plan',name:'Other account',gpus:[12]}]}],tasks:[{...record,gpus:[12],until:0}]}}})
  action('policyReload').onClick();render();await new Promise(resolve=>setImmediate(resolve))
  assert.equal(researchProps().tasks[0].status,'queued');assert.equal(researchProps().jobs.length,0)
  for(const key of ['queue','submissions','chart']){
    only(key);assert.ok(JSON.stringify(render()).includes(dict.policyBlocked+' 12'),key)
  }
  buttons(render()).find(b=>b.children[0]===dict.right).props.onClick()
  assert.equal(selected,null)
  assert.equal(opened,'dsh-gpu-lab')
  assert.equal(JSON.parse(saved).position,'right')
})
