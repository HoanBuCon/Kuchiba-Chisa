// Space-cut scene (spec 10.9): taut threads, golden spiral, zoom through a pentagon tunnel, Kumokiri slash, shards.
// Prototype: raw WebGL2, one program and one draw per frame; geometry is rebuilt on the CPU from a single progress value,
// so any scroll position maps to exactly one frame and scrolling back reverses it. Production moves it to OGL (tech 2.13).
(function () {
  const PHI = (1 + Math.sqrt(5)) / 2;
  const TAU = Math.PI * 2;
  const MAX_DPR = 1.5;
  const EASE_RATE = 12;              // per second: displayed progress chases the scroll target
  const TIERS = { high: { layers: 12, splits: 3 }, mid: { layers: 8, splits: 2 }, low: { layers: 6, splits: -1 } };   // splits -1: no shards
  const LAYER_SCALE = 0.8;           // each tunnel layer is 0.8 of the previous one
  const LAYER_TWIST = (9 * Math.PI) / 180;
  const ZOOM_STEPS = 5;              // camera zooms by PHI^5 over the zoom beat
  // Beats as progress windows; reduced motion snaps to one composed frame per beat.
  const BEAT = { tighten: [0, 0.16], spiral: [0.12, 0.34], tunnel: [0.28, 0.42], zoom: [0.32, 0.7], slash: [0.7, 0.79], shatter: [0.76, 0.92], reveal: [0.9, 1] };
  const REDUCED_FRAMES = [[0.16, 0.16], [0.34, 0.34], [0.7, 0.6], [0.79, 0.76], [0.92, 0.86], [1, 1]];

  const clamp01 = (x) => Math.min(1, Math.max(0, x));
  const win = (p, [a, b]) => clamp01((p - a) / (b - a));
  const easeInOut = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
  const easeOut = (t) => 1 - Math.pow(1 - t, 3);
  function rng(seed) { let s = seed >>> 0; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }

  // Golden rectangle subdivision: squares spiral inward; each holds one quarter arc of the golden spiral.
  function goldenSquares(n) {
    let x = -PHI / 2, y = -0.5, w = PHI, h = 1; const out = [];
    for (let i = 0; i < n; i += 1) {
      const d = i % 4;
      if (d === 0) { out.push({ x, y, s: h, cx: x + h, cy: y, a0: Math.PI, a1: Math.PI / 2 }); x += h; w -= h; }
      else if (d === 1) { out.push({ x, y: y + h - w, s: w, cx: x, cy: y + h - w, a0: Math.PI / 2, a1: 0 }); h -= w; }
      else if (d === 2) { out.push({ x: x + w - h, y, s: h, cx: x + w - h, cy: y + h, a0: 0, a1: -Math.PI / 2 }); w -= h; }
      else { out.push({ x, y, s: w, cx: x + w, cy: y + w, a0: -Math.PI / 2, a1: -Math.PI }); y += w; h -= w; }
    }
    return { squares: out, eye: [x + w / 2, y + h / 2] };
  }

  function makeShards(seed, splits) {
    const r = rng(seed), pent = [];
    for (let k = 0; k < 5; k += 1) { const a = Math.PI / 2 + (k * TAU) / 5; pent.push([Math.cos(a), Math.sin(a)]); }
    let tris = pent.map((v, k) => [[0, 0], v, pent[(k + 1) % 5]]);
    for (let s = 0; s < splits; s += 1) {
      tris = tris.flatMap(([a, b, c]) => {
        const e = [[a, b, c], [b, c, a], [c, a, b]].sort((u, v) => Math.hypot(v[0][0] - v[1][0], v[0][1] - v[1][1]) - Math.hypot(u[0][0] - u[1][0], u[0][1] - u[1][1]))[0];
        const t = 0.35 + 0.3 * r(), m = [e[0][0] + (e[1][0] - e[0][0]) * t, e[0][1] + (e[1][1] - e[0][1]) * t];
        return [[e[0], m, e[2]], [m, e[1], e[2]]];
      });
    }
    return tris.map((t) => ({ t, c: [(t[0][0] + t[1][0] + t[2][0]) / 3, (t[0][1] + t[1][1] + t[2][1]) / 3], spin: (r() - 0.5) * 5, kick: 0.6 + 0.8 * r(), delay: 0.25 * r() }));
  }

  function makeThreads(seed, count) {
    const r = rng(seed), out = [];
    for (let i = 0; i < count; i += 1) {
      const ang = (-62 + 22 * r() + (i % 2) * 118) * Math.PI / 180, off = (r() - 0.5) * 1.6;
      out.push({ ang, off, depth: 0.35 + 0.65 * r(), sag: 0.12 + 0.2 * r(), phase: r() * TAU });
    }
    return out;
  }

  // OKLab mixing keeps the red-to-violet ramp clean: an sRGB mix would pass through a muddy brown-grey midpoint.
  const toLin = (c) => (c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4)), toSrgb = (c) => (c <= 0.0031308 ? 12.92 * c : 1.055 * Math.pow(c, 1 / 2.4) - 0.055);
  function rgbToOklab([r, g, b]) {
    const R = toLin(r), G = toLin(g), B = toLin(b);
    const l = Math.cbrt(0.4122214708 * R + 0.5363325363 * G + 0.0514459929 * B), m = Math.cbrt(0.2119034982 * R + 0.6806995451 * G + 0.1073969566 * B), s = Math.cbrt(0.0883024619 * R + 0.2817188376 * G + 0.6299787005 * B);
    return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s, 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s];
  }
  function oklabToRgb([L, a, b]) {
    const l = Math.pow(L + 0.3963377774 * a + 0.2158037573 * b, 3), m = Math.pow(L - 0.1055613458 * a - 0.0638541728 * b, 3), s = Math.pow(L - 0.0894841775 * a - 1.291485548 * b, 3);
    return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s, -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s].map((c) => Math.min(1, Math.max(0, toSrgb(c))));
  }
  const mixLab = (p, q, t) => p.map((v, i) => v + (q[i] - v) * t);
  const DEPTH_SHIFT = [0.45, 0.8];   // depth fraction where red starts turning violet, and where it reaches the inner colour (measured midpoint)
  function hexToRgb(hex) { const v = parseInt(hex.trim().replace('#', ''), 16); return [(v >> 16 & 255) / 255, (v >> 8 & 255) / 255, (v & 255) / 255]; }

  const VS = `#version 300 es
  in vec2 aPos; in vec4 aCol; uniform vec2 uRes; out vec4 vCol;
  void main() { vCol = aCol; gl_Position = vec4(aPos / uRes * 2.0 - 1.0, 0.0, 1.0); gl_Position.y *= -1.0; }`;
  const FS = `#version 300 es
  precision mediump float; in vec4 vCol; out vec4 o; void main() { o = vCol; }`;

  window.SpaceCut = function (canvas, opts = {}) {
    const params = new URLSearchParams(location.search);
    const reduced = params.has('reduced') || matchMedia('(prefers-reduced-motion: reduce)').matches;
    const small = matchMedia('(max-width: 767px), (pointer: coarse)').matches;
    const tierName = params.get('tier') || ((navigator.hardwareConcurrency || 8) <= 4 ? 'low' : small ? 'mid' : 'high'), tier = TIERS[tierName] || TIERS.high;
    // transparent: the stage's own light shows through; additive strokes then add onto it (spec 3.5.2).
    const see = !!opts.transparent;
    const gl = canvas.getContext('webgl2', { antialias: true, premultipliedAlpha: true, alpha: see });
    if (!gl) return null;
    const prog = gl.createProgram();
    [[gl.VERTEX_SHADER, VS], [gl.FRAGMENT_SHADER, FS]].forEach(([type, src]) => { const sh = gl.createShader(type); gl.shaderSource(sh, src); gl.compileShader(sh); gl.attachShader(prog, sh); });
    gl.linkProgram(prog); gl.useProgram(prog);
    const buf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    const aPos = gl.getAttribLocation(prog, 'aPos'), aCol = gl.getAttribLocation(prog, 'aCol'), uRes = gl.getUniformLocation(prog, 'uRes');
    gl.enableVertexAttribArray(aPos); gl.vertexAttribPointer(aPos, 2, gl.FLOAT, false, 24, 0);
    gl.enableVertexAttribArray(aCol); gl.vertexAttribPointer(aCol, 4, gl.FLOAT, false, 24, 8);
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);

    const layers = tier.layers;
    const { squares, eye } = goldenSquares(26);
    const shards = tier.splits < 0 ? [] : makeShards(7, tier.splits);   // 5 fan triangles, each split `splits` times
    const threads = makeThreads(11, opts.threads || 9);
    let col = {}, W = 1, H = 1, dpr = 1, data = new Float32Array(1 << 16), n = 0;

    function readColours() {
      const cs = getComputedStyle(canvas);
      col = { bg: hexToRgb(cs.getPropertyValue('--stage-0') || '#000'), ink: hexToRgb(cs.getPropertyValue('--stage-ink') || '#F5F1F1'), red: hexToRgb(cs.getPropertyValue('--stage-thread') || '#FF3B53'), line: hexToRgb(cs.getPropertyValue('--stage-line') || '#3A2A2D'),
        ramp: ['--cut-layer-outer', '--cut-layer-mid', '--cut-layer-inner'].map((t, i) => rgbToOklab(hexToRgb(cs.getPropertyValue(t) || ['#FF3B53', '#A23C8C', '#5A5FD0'][i]))),
        core: hexToRgb(cs.getPropertyValue('--cut-core') || '#E4DCFF') };
    }
    function resize() {
      dpr = Math.min(MAX_DPR, devicePixelRatio || 1); W = canvas.clientWidth; H = canvas.clientHeight;
      canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr); gl.viewport(0, 0, canvas.width, canvas.height);
    }
    function push(x, y, c, a) {
      if (n + 6 > data.length) { const d = new Float32Array(data.length * 2); d.set(data); data = d; }
      data[n++] = x; data[n++] = y; data[n++] = c[0] * a; data[n++] = c[1] * a; data[n++] = c[2] * a; data[n++] = a;
    }
    function tri(p, q, r, c, a) { push(p[0], p[1], c, a); push(q[0], q[1], c, a); push(r[0], r[1], c, a); }
    // Thick polyline as quads; widths in CSS px, alpha per vertex so tails can fade.
    function line(pts, width, c, alphaAt) {
      for (let i = 0; i < pts.length - 1; i += 1) {
        const [x0, y0] = pts[i], [x1, y1] = pts[i + 1], dx = x1 - x0, dy = y1 - y0, len = Math.hypot(dx, dy) || 1;
        const w0 = (typeof width === 'function' ? width(i / (pts.length - 1)) : width) / 2, w1 = (typeof width === 'function' ? width((i + 1) / (pts.length - 1)) : width) / 2;
        const nx = -dy / len, ny = dx / len, a0 = alphaAt(i / (pts.length - 1)), a1 = alphaAt((i + 1) / (pts.length - 1));
        push(x0 + nx * w0, y0 + ny * w0, c, a0); push(x0 - nx * w0, y0 - ny * w0, c, a0); push(x1 + nx * w1, y1 + ny * w1, c, a1);
        push(x1 + nx * w1, y1 + ny * w1, c, a1); push(x0 - nx * w0, y0 - ny * w0, c, a0); push(x1 - nx * w1, y1 - ny * w1, c, a1);
      }
    }
    const flat = (a) => () => a;
    // Colour of a tunnel layer by depth (0 outermost, 1 innermost): outer red holds to mid-depth, then shifts through the mid stop to blue-violet.
    function depthColour(d) {
      const [o, m, i] = col.ramp, t = clamp01((d - DEPTH_SHIFT[0]) / (DEPTH_SHIFT[1] - DEPTH_SHIFT[0]));
      return oklabToRgb(t < 0.5 ? mixLab(o, m, t * 2) : mixLab(m, i, t * 2 - 1));
    }
    const mixRgb = (p, q, t) => p.map((v, k) => v + (q[k] - v) * t);

    // Camera: the spiral's eye sits at the stage centre; zoom scales about it and turns a quarter per PHI so the spiral stays self-similar.
    function camera(p) {
      const z = easeInOut(win(p, BEAT.zoom)) * ZOOM_STEPS, lock = easeOut(win(p, BEAT.spiral));
      const scale = Math.min(W, H) * 0.42 * Math.pow(PHI, z) * (0.82 + 0.18 * lock);
      const rot = (1 - lock) * 0.7 - z * (Math.PI / 2) * 0.12;
      const cx = W * (opts.centerX ?? 0.5), cy = H * (opts.centerY ?? 0.52);
      return { z, scale, rot, cx, cy, map: ([x, y]) => { const u = x - eye[0], v = y - eye[1], c = Math.cos(rot), s = Math.sin(rot); return [cx + (u * c - v * s) * scale, cy - (u * s + v * c) * scale]; } };
    }

    function drawThreads(p, cam, slashT) {
      const tight = easeOut(win(p, BEAT.tighten)), snap = opts.mode === 'clear' ? clamp01((slashT - 0.35) / 0.65) : win(p, [0.74, 0.88]);
      const diag = Math.hypot(W, H);
      threads.forEach((t, i) => {
        const par = (1 - t.depth) * 40 * (cam.z / ZOOM_STEPS), dirX = Math.cos(t.ang), dirY = Math.sin(t.ang);
        const ox = cam.cx + (-dirY) * t.off * H * 0.45 + par * Math.cos(t.phase), oy = cam.cy + dirX * t.off * H * 0.45 + par * Math.sin(t.phase);
        const sag = (1 - tight) * t.sag * H, a = (0.35 + 0.55 * t.depth) * (1 - snap), w = 0.8 + 1.4 * t.depth;
        const half = (s) => { const pts = []; for (let k = 0; k <= 24; k += 1) { const u = k / 24, along = (u - 0.5) * diag; const bow = sag * 4 * u * (1 - u); pts.push([ox + dirX * along - dirY * bow, oy + dirY * along + dirX * bow]); } return s ? pts.slice(0, 13) : pts.slice(12); };
        if (snap <= 0) {
          // First view (spec 10.12): the threads string across one after another, alternating sides, before they tighten.
          const reveal = clamp01((intro - i * 0.04) / 0.6);
          if (reveal <= 0) return;
          const all = half(true).concat(half(false).slice(1));
          if (i % 2) all.reverse();
          line(reveal < 1 ? all.slice(0, Math.max(2, Math.ceil(reveal * (all.length - 1)) + 1)) : all, w, col.red, flat(a * (0.4 + 0.6 * reveal)));
          return;
        }
        // Cut at the middle: each half recoils toward its anchor and curls slightly as tension is released.
        [true, false].forEach((left) => {
          const pts = half(left), sign = left ? -1 : 1, rec = easeOut(snap) * diag * 0.22;
          const moved = pts.map(([x, y], k) => { const u = left ? 1 - k / 12 : k / 12, pull = rec * (1 - u * 0.7); return [x + sign * dirX * pull + Math.sin(u * 6 + i) * 8 * snap, y + sign * dirY * pull + Math.cos(u * 6 + i) * 8 * snap]; });
          line(moved, w, col.red, (u) => a * (left ? 0.3 + 0.7 * (1 - u) : 0.3 + 0.7 * u));
        });
      });
    }

    function drawTunnel(p, cam, fadeOut) {
      const show = easeOut(win(p, BEAT.tunnel)) * (1 - fadeOut);
      if (show <= 0) return;
      const poly = (k) => { const R = Math.pow(LAYER_SCALE, k) * 1.9, tw = k * LAYER_TWIST + cam.rot * 0.5, out = []; for (let v = 0; v < 5; v += 1) { const a = Math.PI / 2 + tw + (v * TAU) / 5; out.push([cam.cx + Math.cos(a) * R * cam.scale * 0.55, cam.cy - Math.sin(a) * R * cam.scale * 0.55]); } return out; };
      for (let k = 0; k < layers; k += 1) {
        const outer = poly(k), inner = poly(k + 1), size = Math.pow(LAYER_SCALE, k) * cam.scale;
        const fade = show * clamp01(1.6 - size / (Math.max(W, H) * 1.1)) * clamp01(size / 30);
        if (fade <= 0.01) continue;
        const hue = depthColour(k / Math.max(1, layers - 1)), faceCol = mixRgb(col.line, hue, 0.35), edgeCol = mixRgb(col.ink, hue, 0.55);
        for (let v = 0; v < 5; v += 1) {
          const o0 = outer[v], o1 = outer[(v + 1) % 5], i0 = inner[v], i1 = inner[(v + 1) % 5];
          const face = k % 2 ? 0.1 : 0.16;
          tri(o0, o1, i1, faceCol, face * fade); tri(o0, i1, i0, faceCol, face * fade);
          if (k % 2 === 0) for (let g = 1; g < 4; g += 1) { const t = g / 4; line([[o0[0] + (o1[0] - o0[0]) * t, o0[1] + (o1[1] - o0[1]) * t], [i0[0] + (i1[0] - i0[0]) * t, i0[1] + (i1[1] - i0[1]) * t]], 0.75, edgeCol, flat(0.07 * fade)); }
        }
        const red = k % 3 === 1;
        line(outer.concat([outer[0]]), red ? 1.5 : 1, red ? hue : edgeCol, flat((red ? 0.75 : 0.26) * fade));
        if (red) { const m = outer[(k * 2) % 5], q = outer[(k * 2 + 1) % 5], dx = q[0] - m[0], dy = q[1] - m[1], L = Math.hypot(dx, dy) || 1, s = 7; const b = [m[0] + dx * 0.3, m[1] + dy * 0.3]; tri(b, [b[0] + dx / L * s, b[1] + dy / L * s], [b[0] + dx / L * s / 2 + dy / L * s, b[1] + dy / L * s / 2 - dx / L * s], hue, 0.8 * fade); }
      }
    }

    function drawSpiral(p, cam, fadeOut) {
      const draw = easeInOut(win(p, BEAT.spiral)), alpha = (0.85 - 0.45 * fadeOut);
      if (draw <= 0) return;
      const visible = draw * squares.length;
      squares.forEach((sq, i) => {
        if (i > visible) return;
        const sz = sq.s * cam.scale; if (sz < 1.2 || sz > Math.max(W, H) * 6) return;
        const part = Math.min(1, visible - i), pts = [], steps = 18;
        for (let k = 0; k <= steps * part; k += 1) { const a = sq.a0 + (sq.a1 - sq.a0) * (k / steps); pts.push(cam.map([sq.cx + Math.cos(a) * sq.s, sq.cy + Math.sin(a) * sq.s])); }
        if (pts.length > 1) line(pts, 1.6, col.core, flat(alpha));
        const c = [[sq.x, sq.y], [sq.x + sq.s, sq.y], [sq.x + sq.s, sq.y + sq.s], [sq.x, sq.y + sq.s], [sq.x, sq.y]].map(cam.map);
        line(c, 0.75, col.core, flat(0.16 * part * (1 - fadeOut)));
      });
      // Lock mark: a red cross-line and a small core at the eye; the owner dropped the thin reticle circle (2026-12-26).
      const lock = win(p, [0.26, 0.34]); if (lock <= 0) return;
      const R = Math.min(W, H) * 0.16;
      line([[cam.cx - R * 1.6, cam.cy], [cam.cx + R * 1.6, cam.cy]], 1, col.red, (u) => 0.7 * lock * (1 - Math.abs(u - 0.5) * 2) * (1 - fadeOut * 0.5));
      const s = 5 * lock; tri([cam.cx, cam.cy - s], [cam.cx + s, cam.cy], [cam.cx, cam.cy + s], col.core, 0.9); tri([cam.cx, cam.cy - s], [cam.cx - s, cam.cy], [cam.cx, cam.cy + s], col.core, 0.9);
    }

    // Crescent slash: a tapered band along a circle centred off the lower left, head near-white, body red, tail fading.
    function drawSlash(t, cam) {
      if (t <= 0 || t >= 1.6) return;
      // The arc passes through the scene centre; its circle sits far to the lower left so the cut reads as a long crescent.
      const R = Math.max(W, H) * 1.1, mid = -0.3 * Math.PI, C = [cam.cx - Math.cos(mid) * R, cam.cy - Math.sin(mid) * R], a0 = mid - 0.6, a1 = mid + 0.6;   // sweeps from upper left to lower right, as in the reference
      const head = a0 + (a1 - a0) * easeOut(Math.min(1, t)), tail = a0 + (a1 - a0) * easeInOut(clamp01((t - 0.5) / 0.9)), fade = 1 - clamp01(t - 0.8) / 0.8;
      const pts = []; for (let k = 0; k <= 48; k += 1) { const a = tail + (head - tail) * (k / 48); pts.push([C[0] + Math.cos(a) * R, C[1] + Math.sin(a) * R]); }
      const width = (u) => 2 + 22 * Math.sin(Math.PI * Math.pow(u, 0.7)) * (0.4 + 0.6 * fade);
      line(pts, width, col.red, (u) => (0.2 + 0.7 * u) * fade);
      line(pts, (u) => 1 + 3 * Math.sin(Math.PI * u), col.ink, (u) => 0.8 * Math.pow(u, 3) * fade);
      return { C, R, head };
    }

    function drawPane(p, cam, shatterT) {
      if (opts.mode === 'clear') return;
      const R = Math.min(W, H) * 0.36;   // the front pane: the next layer, arriving at a fixed screen size before the cut
      const appear = win(p, [0.62, 0.7]); if (appear <= 0) return;
      const paneCol = depthColour(cam.z / ZOOM_STEPS);   // the pane is the layer the camera reached, so shards keep that layer's colour
      const rot = cam.rot * 0.5 + 0.2, toScreen = ([x, y]) => [cam.cx + (x * Math.cos(rot) - y * Math.sin(rot)) * R, cam.cy - (x * Math.sin(rot) + y * Math.cos(rot)) * R];
      if (shatterT <= 0 || !shards.length) {
        const k = shards.length ? 1 : 1 - win(p, BEAT.shatter);
        const pent = []; for (let v = 0; v <= 5; v += 1) { const a = Math.PI / 2 + (v * TAU) / 5; pent.push(toScreen([Math.cos(a), Math.sin(a)])); }
        for (let v = 0; v < 5; v += 1) tri([cam.cx, cam.cy], pent[v], pent[v + 1], paneCol, 0.08 * appear * k);
        line(pent, 1.5, paneCol, flat(0.8 * appear * k));
        return;
      }
      shards.forEach((s) => {
        const t = clamp01((shatterT - s.delay) / (1 - s.delay)); if (t >= 1) return;
        const dir = Math.hypot(s.c[0], s.c[1]) || 1, vx = s.c[0] / dir * s.kick * 1.4, vy = s.c[1] / dir * s.kick * 1.4 + 0.6;
        const off = [vx * t, vy * t - 2.4 * t * t], ang = s.spin * t, grow = 1 + 0.5 * t;
        const pts = s.t.map(([x, y]) => { const u = (x - s.c[0]) * grow, v = (y - s.c[1]) * grow; return toScreen([s.c[0] + off[0] + u * Math.cos(ang) - v * Math.sin(ang), s.c[1] + off[1] + u * Math.sin(ang) + v * Math.cos(ang)]); });
        const a = (1 - Math.pow(t, 1.5));
        tri(pts[0], pts[1], pts[2], paneCol, 0.22 * a); line(pts.concat([pts[0]]), 1, paneCol, flat(0.75 * a));
      });
    }

    function frame(p, clearT) {
      n = 0;
      if (see) gl.clearColor(0, 0, 0, 0); else gl.clearColor(col.bg[0], col.bg[1], col.bg[2], 1);
      gl.clear(gl.COLOR_BUFFER_BIT);
      if (opts.mode === 'clear') {
        const cam = { cx: W / 2, cy: H / 2, z: 0, rot: 0, scale: 1 };
        drawThreads(1, cam, clearT); drawSlash(clearT * 1.6, cam);
      } else {
        const cam = camera(p), shatterT = win(p, BEAT.shatter), fadeOut = win(p, BEAT.reveal);
        drawTunnel(p, cam, Math.max(fadeOut, shatterT * 0.6));
        drawThreads(p, cam, 0);
        drawSpiral(p, cam, Math.max(fadeOut, shatterT * 0.5));
        drawPane(p, cam, shatterT);
        drawSlash(win(p, BEAT.slash) * 1.2 + win(p, [0.79, 0.95]) * 0.4, cam);
        if (fadeOut > 0) { const seam = []; for (let k = 0; k <= 24; k += 1) { const u = k / 24; seam.push([W * (0.04 + 0.9 * u), H * (0.66 - 0.32 * u)]); } line(seam, 1.5, col.red, (u) => 0.85 * fadeOut * Math.sin(Math.PI * u)); }
      }
      gl.uniform2f(uRes, W * dpr, H * dpr);
      for (let i = 0; i < n; i += 6) { data[i] *= dpr; data[i + 1] *= dpr; }
      gl.bufferData(gl.ARRAY_BUFFER, data.subarray(0, n), gl.DYNAMIC_DRAW);
      gl.drawArrays(gl.TRIANGLES, 0, n / 6);
    }

    let target = 0, shown = 0, last = 0, raf = 0, frozen = null, clearStart = -1;
    // First-view intro: threads start unstrung (intro 0) until the page calls playIntro; 1 is the normal state.
    const INTRO_S = 1.1;
    let intro = opts.intro && !reduced ? 0 : 1, introRun = false, introDone = null, introPromise = null;
    const quantise = (p) => { for (const [end, at] of REDUCED_FRAMES) if (p <= end) return at; return 1; };
    function tick(now) {
      raf = 0; const dt = Math.min(0.05, (now - (last || now)) / 1000); last = now;
      if (opts.mode === 'clear') {
        const t = clearStart < 0 ? 0 : reduced ? 1 : clamp01((now - clearStart) / 1000);
        frame(0, t); if (t < 1 && clearStart >= 0) raf = requestAnimationFrame(tick); return;
      }
      if (introRun && !opts.paused?.()) { intro = Math.min(1, intro + dt / INTRO_S); if (intro >= 1) { introRun = false; introDone?.(); } }
      const goal = frozen ?? (reduced ? quantise(target) : target);
      shown = reduced || frozen != null ? goal : shown + (goal - shown) * (1 - Math.exp(-EASE_RATE * dt));
      if (Math.abs(goal - shown) < 1e-4) shown = goal;
      frame(shown, 0);
      if (shown !== goal || (introRun && !opts.paused?.())) raf = requestAnimationFrame(tick);   // paused: the next scroll kicks it again
    }
    const kick = () => { if (!raf) { last = 0; raf = requestAnimationFrame(tick); } };
    readColours(); resize(); kick();
    new ResizeObserver(() => { resize(); kick(); }).observe(canvas);
    new MutationObserver(() => { readColours(); kick(); }).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
    return {
      tier: tierName, layers, shards: shards.length, reduced,
      setProgress(p) { target = clamp01(p); kick(); },
      play() { clearStart = performance.now(); kick(); },
      // Strings the threads once; reduced motion shows them at once. Resolves when the last thread is across.
      playIntro({ reduced: snap = reduced } = {}) {
        if (intro >= 1 || snap) { intro = 1; kick(); return Promise.resolve(); }
        if (!introPromise) introPromise = new Promise((done) => { introDone = done; introRun = true; });
        kick(); return introPromise;   // a resume after a pause only restarts the loop
      },
      freezeIntro(v) { intro = clamp01(v); introRun = false; kick(); },   // review hook for screenshots
      freezeAt(p) { frozen = p == null ? null : clamp01(p); kick(); },   // review hook for screenshots, not in the product
      freezeClear(t) { clearStart = performance.now() - t * 1000; frame(0, t); },
      state: () => ({ target, shown }),
    };
  };
})();
