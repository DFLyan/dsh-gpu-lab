import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { runInNewContext } from 'node:vm'

// Smoke test the actual client factory without a browser or any network access.
const script = await readFile(new URL('../client.js', import.meta.url), 'utf8')
for (const lang of ['zh','en']) test(`demo: ${lang}, all five tabs`, () => {
  let factory, page, dict, cursor
  const values = []
  const react = {
    createElement: (type, props, ...children) => ({type,props,children}),
    useEffect() {},
    useState(initial) {
      const i = cursor++
      if (!(i in values)) values[i] = initial
      return [values[i], value => { values[i] = value }]
    }
  }
  const loader = { load(spec) { factory = spec.factory } }
  runInNewContext(script, { window: { __ModuleLoader__: loader } })
  factory(() => react).apply({
    locale: { register(_, all) { dict = all[lang] }, bind: () => key => { assert.ok(dict[key]); return dict[key] } },
    slots: { inject: (_, fn) => fn(), register(spec, component) { if (spec.name === 'main') page = component } },
    effect() {}
  })
  function render() { cursor = 0; return page() }
  function buttons(node) {
    if (!node?.children) return []
    return node.type === 'button' ? [node] : node.children.flatMap(buttons)
  }
  buttons(render())[0].props.onClick()
  for (const [idx,key] of ['overview','running','queue','chart','alerts'].entries()) {
    const btn = buttons(render()).find(b => b.children[0].startsWith(dict[key]))
    btn.props.onClick()
    const view = render()
    assert.ok(JSON.stringify(view).includes(dict.mock))
    assert.equal(buttons(view).slice(-5)[idx].props['aria-pressed'],true)
  }
})
