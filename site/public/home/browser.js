// Browser bindings for home/browser.blood. Handles and borrowed byte views never cross mounts.
const encoder = new TextEncoder(), decoder = new TextDecoder();

export async function mount(root, signal) {
  const nodes = [root], timers = new Map();
  const keep = el => el ? nodes.push(el) - 1 : 0;
  const ctx = id => nodes[id].getContext('2d');
  const listen = (el, type, f) => el.addEventListener(type, f, { signal });
  const now = () => performance.now() / 1000;
  let app, handle, frame = 0;
  const bytes = (p, n) => new Uint8Array(app.memory.buffer, p, n);
  const text = (p, n) => decoder.decode(bytes(p, n));
  function lend(value, call) {
    const data = encoder.encode(value), p = app.blood_alloc(data.length, 16);
    if (!p && data.length) throw Error('Could not allocate browser input');
    try { bytes(p, data.length).set(data); return call(p, data.length); }
    finally { app.blood_free(p, data.length); }
  }
  const send = (id, name, x = 0, y = 0) => !signal.aborted &&
    lend(name, (p, n) => app.event(handle, id, p, n, x, y, now()));
  function request() {
    if (frame || signal.aborted) return;
    frame = requestAnimationFrame(t => {
      frame = 0;
      if (app.tick(handle, t / 1000)) request();
    });
  }
  // The layout, shader sources, texture units, uniforms and vertex data come from Blood.
  let gl, globals, vertices, array;
  const floats = (p, n) => new Float32Array(app.memory.buffer, p, n);
  const location = (id, p, n) => gl.getUniformLocation(nodes[id], text(p, n));
  const graphics = {
    web_gl(id) {
      gl = nodes[id].getContext('webgl2', { antialias: false });
      if (!gl) return false;
      globals = gl.createBuffer();
      vertices = gl.createBuffer();
      array = gl.createVertexArray();
      gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      return true;
    },
    web_program(p, n, q, m) {
      const program = gl.createProgram();
      for (const [type, source] of [[gl.VERTEX_SHADER, text(p, n)], [gl.FRAGMENT_SHADER, text(q, m)]]) {
        const shader = gl.createShader(type);
        gl.shaderSource(shader, source);
        gl.compileShader(shader);
        gl.attachShader(program, shader);
        gl.deleteShader(shader);
      }
      gl.linkProgram(program);
      if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
        console.error(gl.getProgramInfoLog(program));
        return 0;
      }
      return keep(program);
    },
    web_texture(id, unit, p, n, linear) {
      gl.useProgram(nodes[id]);
      gl.uniform1i(location(id, p, n), unit);
      gl.activeTexture(gl.TEXTURE0 + unit);
      gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
      for (const k of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER])
        gl.texParameteri(gl.TEXTURE_2D, k, linear ? gl.LINEAR : gl.NEAREST);
      for (const k of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T])
        gl.texParameteri(gl.TEXTURE_2D, k, gl.CLAMP_TO_EDGE);
    },
    web_block: (id, p, n) => gl.uniformBlockBinding(nodes[id], gl.getUniformBlockIndex(nodes[id], text(p, n)), 0),
    web_attribute(i, components, stride, offset) {
      gl.bindVertexArray(array);
      gl.bindBuffer(gl.ARRAY_BUFFER, vertices);
      gl.enableVertexAttribArray(i);
      gl.vertexAttribPointer(i, components, gl.FLOAT, false, stride, offset);
      gl.vertexAttribDivisor(i, 1);
    },
    web_mono(unit, w, h, p, n) {
      gl.activeTexture(gl.TEXTURE0 + unit);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, w, h, 0, gl.RED, gl.UNSIGNED_BYTE, bytes(p, n));
    },
    web_mask(unit, canvas) {
      gl.activeTexture(gl.TEXTURE0 + unit);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, nodes[canvas]);
    },
    web_floats(unit, w, h, p, n) {
      gl.activeTexture(gl.TEXTURE0 + unit);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA32F, w, h, 0, gl.RGBA, gl.FLOAT, floats(p, n));
    },
    web_viewport(w, h) {
      gl.canvas.width = w; gl.canvas.height = h;
      gl.viewport(0, 0, w, h);
    },
    web_begin(id, p, n) {
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.bindBufferBase(gl.UNIFORM_BUFFER, 0, globals);
      gl.bufferData(gl.UNIFORM_BUFFER, floats(p, n), gl.DYNAMIC_DRAW);
      gl.useProgram(nodes[id]);
      gl.bindVertexArray(null);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    },
    web_use: id => gl.useProgram(nodes[id]),
    web_pair: (id, p, n, x, y) => gl.uniform2f(location(id, p, n), x, y),
    web_rgb: (id, p, n, r, g, b) => gl.uniform3f(location(id, p, n), r, g, b),
    web_instances(p, n, count) {
      gl.bindVertexArray(array);
      gl.bindBuffer(gl.ARRAY_BUFFER, vertices);
      gl.bufferData(gl.ARRAY_BUFFER, floats(p, n), gl.STREAM_DRAW);
      gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, count);
    },
  };

  const audio = new Audio();
  audio.preload = 'none';
  let play = 0, blob;
  const env = {
    ...graphics,
    web_sound(p, n) {
      audio.src = text(p, n);
      listen(audio, 'ended', () => send(0, 'ended'));
      listen(audio, 'timeupdate', () => send(0, 'timeupdate'));
      // A blob is seekable even on a dev server that ignores Range requests.
      fetch(audio.src, { signal }).then(r => r.ok && r.blob()).then(data => {
        if (!data || signal.aborted || !audio.paused) return;
        audio.src = blob = URL.createObjectURL(data);
      }).catch(() => {});
    },
    web_play(seconds) {
      const token = ++play;
      audio.currentTime = seconds;
      audio.play().catch(() => { if (play === token) send(0, 'audioerror'); });
    },
    web_time: () => audio.currentTime,
    web_pause() { ++play; audio.pause(); },
    web_find: (id, p, n, index) => keep(nodes[id].querySelectorAll(text(p, n))[index]),
    web_controls: id => keep(document.getElementById(nodes[id].getAttribute('aria-controls'))),
    web_matches: (id, p, n) => nodes[id].matches(text(p, n)),
    web_number: (id, p, n) => Number(nodes[id].getAttribute(text(p, n))),
    web_attr: (id, p, n, q, m) => nodes[id].setAttribute(text(p, n), text(q, m)),
    web_style: (id, p, n, q, m) => nodes[id].style.setProperty(text(p, n), text(q, m)),
    web_toggle: (id, p, n, on) => nodes[id].classList.toggle(text(p, n), !!on),
    web_hidden: (id, on) => { nodes[id].hidden = !!on; },
    web_text: (id, p, n) => { nodes[id].textContent = text(p, n); },
    web_focus: id => nodes[id].focus(),
    web_listen(id, p, n) {
      const el = nodes[id], type = text(p, n);
      listen(el, type, e => {
        if (type === 'pointermove') {
          if (e.pointerType === 'touch') return;
          const box = el.getBoundingClientRect();
          send(id, type, e.clientX - box.left, e.clientY - box.top);
        } else if (type === 'keydown') {
          if (send(id, e.key)) e.preventDefault();
        } else send(id, type);
      });
    },
    web_watch(id, threshold) {
      const observer = new IntersectionObserver(entries => send(id, 'visible', +entries.at(-1).isIntersecting), { threshold });
      observer.observe(nodes[id]);
      signal.addEventListener('abort', () => observer.disconnect());
    },
    web_observe(id) {
      const el = nodes[id];
      let w = el.clientWidth, h = el.clientHeight;
      const observer = new ResizeObserver(() => {
        if (!el.clientWidth || !el.clientHeight || w === el.clientWidth && h === el.clientHeight) return;
        w = el.clientWidth; h = el.clientHeight;
        send(id, 'resize');
      });
      observer.observe(el);
      signal.addEventListener('abort', () => observer.disconnect());
    },
    web_frame: request,
    async web_copy(id, source) {
      try { await navigator.clipboard.writeText(nodes[source].textContent); }
      catch { queueMicrotask(() => send(id, 'denied')); return; }
      send(id, 'copied');
    },
    web_select: id => getSelection().selectAllChildren(nodes[id]),
    web_after(id, ms) {
      clearTimeout(timers.get(id));
      timers.set(id, setTimeout(() => send(id, 'timeout'), ms));
    },
    web_light: () => document.documentElement.dataset.theme === 'light',
    web_image(p, n) {
      const img = new Image();
      img.onload = () => {
        if (signal.aborted) return;
        const id = env.web_canvas();
        env.web_size(id, img.width, img.height, 1);
        ctx(id).drawImage(img, 0, 0);
        try { send(id, 'image', img.width, img.height); }
        finally { nodes[id] = null; }
      };
      img.src = text(p, n);
    },
    web_width: id => nodes[id].clientWidth,
    web_height: id => nodes[id].clientHeight,
    web_padding: id => parseFloat(getComputedStyle(nodes[id]).paddingLeft),
    web_scale: () => devicePixelRatio || 1,
    web_canvas: () => keep(document.createElement('canvas')),
    web_size(id, width, height, scale) {
      const c = nodes[id];
      c.width = width; c.height = height;
      ctx(id).scale(scale, scale);
    },
    web_read(id, channel, p, n) {
      const { width, height } = nodes[id];
      const rgba = ctx(id).getImageData(0, 0, width, height).data, out = bytes(p, n);
      for (let i = 0; i < n; i++) out[i] = rgba[4 * i + channel];
    },
    web_write(id, p, n) {
      const data = new Uint8ClampedArray(app.memory.buffer, p, n);
      ctx(id).putImageData(new ImageData(data, nodes[id].width), 0, 0);
    },
    web_font: (id, p, n) => { ctx(id).font = text(p, n); },
    web_measure: (id, p, n) => ctx(id).measureText(text(p, n)).width,
    web_ink(id, source, p, n, alpha) {
      const c = ctx(id);
      c.fillStyle = getComputedStyle(nodes[source]).getPropertyValue(text(p, n)).trim();
      c.globalAlpha = alpha;
    },
    web_print: (id, p, n, x, y) => ctx(id).fillText(text(p, n), x, y),
    web_rect: (id, x, y, w, h) => ctx(id).fillRect(x, y, w, h),
    web_clear: id => ctx(id).clearRect(0, 0, nodes[id].width, nodes[id].height),
    web_blit(id, src, sx, sy, sw, sh, x, y, w, h, alpha) {
      const c = ctx(id);
      c.globalAlpha = alpha;
      c.drawImage(nodes[src], sx, sy, sw, sh, x, y, w, h);
    },
    web_transform(id, x, y, angle) {
      const c = ctx(id);
      c.save(); c.translate(x, y); c.rotate(angle);
    },
    web_restore: id => ctx(id).restore(),
    web_composite: (id, p, n) => { ctx(id).globalCompositeOperation = text(p, n); },
  };
  const { instance } = await WebAssembly.instantiateStreaming(fetch(root.dataset.wasm, { signal }), { env });
  if (signal.aborted) return;
  app = instance.exports;
  app.__wasm_call_ctors?.();
  handle = lend(navigator.platform, (p, n) => lend(navigator.userAgent, (q, m) =>
    app.mount(matchMedia('(prefers-reduced-motion: reduce)').matches, p, n, q, m)));
  const theme = new MutationObserver(() => send(0, 'theme'));
  theme.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
  signal.addEventListener('abort', () => {
    theme.disconnect();
    audio.pause();
    if (blob) URL.revokeObjectURL(blob);
    gl?.getExtension('WEBGL_lose_context')?.loseContext();
    cancelAnimationFrame(frame);
    timers.forEach(clearTimeout);
    app.unmount(handle);
  });
}
