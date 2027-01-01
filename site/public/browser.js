// Bind the current document and the two ways to replace an address to links.route.
async function follow() {
  const { href, pathname, search, hash } = location;
  if (!search && !hash) return;
  const { instance } = await WebAssembly.instantiateStreaming(fetch('/links.wasm'));
  const app = instance.exports;
  if (location.href !== href) return;
  app.__wasm_call_ctors?.();
  const id = hash.slice(1);
  const input = new TextEncoder().encode([pathname, search.slice(1), id].join('\n'));
  const capacity = input.length + 64;
  const p = app.blood_alloc(input.length + capacity, 16), out = p + input.length;
  if (!p) return;
  new Uint8Array(app.memory.buffer, p, input.length).set(input);
  const n = app.route(p, input.length, !!(id && document.getElementById(id)), out, capacity);
  const target = new TextDecoder().decode(new Uint8Array(app.memory.buffer, out, Math.abs(n)));
  app.blood_free(p, input.length + capacity);
  if (n < 0) history.replaceState(history.state, '', target);
  if (n > 0) location.replace(target);
}
follow();
document.addEventListener('bd-page', follow);

// data-bd-load gives each interactive page its own document.
const root = document.querySelector('[data-wasm]');
if (root) {
  const controller = new AbortController();
  addEventListener('pagehide', e => { if (!e.persisted) controller.abort(); });
  const { mount } = await import(root.dataset.host);
  await mount(root, controller.signal);
}
