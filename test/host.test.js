import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdir, mkdtemp, readFile, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { apply } from '../index.js'

test('Host plugin: real worker, isolated storage, two sessions and a simulated GPU', async t => {
  const home = await mkdtemp(join(tmpdir(), 'gpu-lab-test-'))
  const before = { ...process.env }
  t.after(() => { process.env = before })
  process.env.HOME = home
  process.env.PATH = `${home}:${before.PATH}`
  delete process.env.DSH_GPU_LAB_CONFIG
  await writeFile(join(home, 'nvidia-smi'), `#!/bin/sh
case "$1" in --query-gpu=*) echo '0,FAKE,Demo,0,8192,0,25';; esac\n`, { mode: 0o700 })
  await writeFile(join(home, 'lslocks'), '#!/bin/sh\nexit 0\n', { mode: 0o700 })
  let api, nodes, ssh, tool, unload
  apply({
    effect(fn) { unload = fn() },
    connection: { fetch: { register(route) { if(route.path.endsWith('/nodes/ssh')) ssh=route; else if(route.path.endsWith('/nodes')) nodes=route; else api = route } } },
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
  const call = async (id, action, args={}) => JSON.parse(await tool.execute({action,...args}, {agent:{id}}))
  const a = await call('a','register',{name:'Demo',vm:'local',gpus:[0],_session:'b'})
  assert.equal(a.session, 'a')
  assert.equal(a.status,'pending')
  assert.equal((await call('b','query')).tasks[0].id, a.id)
  const response = await api.fetch()
  assert.equal(response.status,200)
  assert.equal(response.headers.get('cache-control'),'no-store')
  const data = await response.json()
  assert.equal(data.hosts[0].name,'Local workstation')
  assert.equal(data.hosts[0].cards[0].name,'Demo')
  assert.equal(data.tasks.length,1)
  await call('a','update',{id:a.id,status:'queued'})
  assert.equal((await call('a','check',{id:a.id})).clear,true)
  assert.ok((await call('a','reserve',{id:a.id})).until > Date.now()/1000)
  assert.equal((await call('b','reserve',{id:a.id})).reserved,false)
  await assert.rejects(call('b','cancel',{id:a.id}))
  assert.equal((await call('a','complete',{id:a.id})).status,'done')
})
