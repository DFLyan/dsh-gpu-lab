import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtemp, writeFile } from 'node:fs/promises'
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
  let api, tool, unload
  apply({
    effect(fn) { unload = fn() },
    connection: { fetch: { register(route) { api = route } } },
    tools: { register(spec) { tool = spec } }
  })
  t.after(unload)
  assert.equal(tool.name, 'gpu_lab')
  assert.equal(api.path, '/api/dsh-gpu-lab')
  assert.deepEqual(api.methods, ['GET'])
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
  assert.equal(data.hosts[0].cards[0].name,'Demo')
  assert.equal(data.tasks.length,1)
  await call('a','update',{id:a.id,status:'queued'})
  assert.equal((await call('a','check',{id:a.id})).clear,true)
  assert.ok((await call('a','reserve',{id:a.id})).until > Date.now()/1000)
  assert.equal((await call('b','reserve',{id:a.id})).reserved,false)
  await assert.rejects(call('b','cancel',{id:a.id}))
  assert.equal((await call('a','complete',{id:a.id})).status,'done')
})
