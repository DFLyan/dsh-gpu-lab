import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { runInNewContext } from 'node:vm'

// Smoke test the actual client factory without a browser or any network access.
const script = await readFile(new URL('../client.js', import.meta.url), 'utf8')
for (const lang of ['zh','en']) test(`demo: ${lang}, six sections and saved display preferences`, () => {
  let factory, page, cursor, saved, opened, selected
  const dict={}
  const values = []
  const react = {
    createElement: (type, props, ...children) => ({type,props,children}),
    useEffect(fn,deps) { if(!deps.length) fn() },
    useState(initial) {
      const i = cursor++
      if (!(i in values)) values[i] = initial
      return [values[i], value => { values[i] = value }]
    }
  }
  const loader = { load(spec) { factory = spec.factory } }
  runInNewContext(script, { window: { __ModuleLoader__: loader,localStorage:{getItem:()=>saved||null,setItem:(_,s)=>{saved=s}} } })
  factory(() => react).apply({
    locale: { register(_, all) { Object.assign(dict,all[lang]) }, bind: () => key => { assert.ok(dict[key]); return dict[key] } },
    layout:{selectPanel:id=>{selected=id}},
    sidebarRight:{mounted:{getSnapshot:()=> 'session'},openTab:k=>{opened=k}},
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
  for (const [idx,key] of ['overview','running','queue','submissions','chart','alerts'].entries()) {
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
    assert.equal(buttons(view).slice(-6)[idx].props['aria-pressed'],true)
  }
  const only=k=>buttons(render()).find(b=>b.props['aria-label']===dict.only+' '+dict[k]).props.onClick()
  only('submissions')
  assert.deepEqual(JSON.parse(saved).visible,['submissions'])
  assert.ok(JSON.stringify(render()).includes('Validation • demo'))
  assert.ok(!JSON.stringify(render()).includes('Vision • demo'))
  only('overview')
  assert.ok(JSON.stringify(render()).includes('demo-01'))
  assert.ok(!JSON.stringify(render()).includes('Vision • demo'))
  buttons(render()).find(b=>b.children[0]===dict.right).props.onClick()
  assert.equal(selected,null)
  assert.equal(opened,'dsh-gpu-lab')
  assert.equal(JSON.parse(saved).position,'right')
})
