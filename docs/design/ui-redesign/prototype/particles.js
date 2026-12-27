// Particle showcase prototype (spec 10.8): one WebGL2 program morphs N points between sampled models on the GPU.
// Production uses OGL with the same shaders (tech.md 2.12); this file stays dependency-free for review.
(function () {
  const params = new URLSearchParams(location.search);
  const REDUCED = matchMedia('(prefers-reduced-motion: reduce)').matches || params.has('reduced');
  // Blade opening range and key step in radians; the same values as point-colour.js (this classic script cannot import it).
  const OPEN_MAX = (37 * Math.PI) / 180, OPEN_STEP = 0.17;
  // Round 9: three times the points, sampled from the GLB surface, so the cloud reads as a solid silhouette (owner 2026-12-26).
  const TIERS = { high: { n: 48000, dpr: 1.5, trails: true }, mid: { n: 24000, dpr: 1, trails: true }, low: { n: 8000, dpr: 1, trails: false } };
  const BASE_N = 16000;         // the count the gains and point size were tuned at in rounds 5-7
  const SWAP_MS = 1900;         // measured Endfield swap: ~0.45 s dissolve + ~1.3 s arrival, overlapping
  const LIFT = 1.3;             // new points fall from this height above their target, like Endfield's rain-in
  const IDLE_MS = 1200;         // after the last input, pitch settles back to level (yaw never returns: it stays where the user left it)
  const PITCH_SETTLE = 4;       // rate (1/s) at which pitch eases back to level after IDLE_MS
  const FOLLOW = 18;            // drag smoothing rate (1/s): the model trails the pointer slightly instead of jittering
  const IDLE_EASE_S = 1;        // a release turning the right way (CCW) coasts and eases into idle speed within about this long
  const INERTIA_DAMPING = 3 / IDLE_EASE_S;   // 1/s, exponential approach to idle speed: 95% of the way in IDLE_EASE_S
  const BRAKE_DAMPING = 18;     // 1/s while turning against IDLE_YAW_DIRECTION: a 6 rad/s clockwise flick stops in ~0.23 s
    const AUTO_YAW_SPEED = (6 * Math.PI) / 180;   // idle auto-turn about the vertical axis, rad/s (Endfield idle measured at <= 6 deg/s)
  // CCW from above, front moves left to right on screen (owner, 2026-12-26). A positive yaw sends the front (+z, nearer the
  // camera) toward +x, screen right; the swirl in the vertex shader uses the same sign (SWIRL_DIRECTION).
  const IDLE_YAW_DIRECTION = +1;
  const RAD_PER_PX = 0.008, MAX_PITCH = 0.35, KEY_STEP = 0.26;

  const VS = `#version 300 es
  precision highp float;
  in vec3 aStart; in vec3 aTarget; in float aSeed; in float aPart; in float aTail; in vec3 aNormal; in vec3 aColor;
  uniform float uProgress, uYaw, uPitch, uSize, uOpen, uWound, uLag, uIntro;
  uniform int uModel; uniform vec3 uPivot; uniform vec2 uAspect;
  out float vAlpha; out float vTint; out float vDepth; out float vRed; out vec3 vCol; out float vLight;

  // Curl of the potential (sin(a y + s), sin(b z + s), sin(c x + s)): divergence-free, so the cloud swirls without clumping.
  vec3 curl(vec3 p, float s) {
    vec3 c1 = -vec3(2.3 * cos(2.3 * p.z + s), 2.9 * cos(2.9 * p.x + s), 3.1 * cos(3.1 * p.y + s));
    vec3 c2 = -vec3(5.7 * cos(5.7 * p.z + 2.0 * s), 6.1 * cos(6.1 * p.x + 2.0 * s), 4.9 * cos(4.9 * p.y + 2.0 * s));
    return (c1 + 0.35 * c2) / 3.0;
  }
  float easeOutCubic(float t) { return 1.0 - pow(1.0 - t, 3.0); }

  vec3 shapeTarget(vec3 t) {
    // Kumokiri blades open around the pivot (part 0 main blade with its tassel, part 3; part 1 secondary); other models ignore uOpen.
    if (uModel == 1 && (aPart < 1.5 || aPart > 2.5)) {
      float a = (aPart < 0.5 || aPart > 2.5 ? 0.5 : -0.5) * uOpen; vec3 d = t - uPivot;
      t = uPivot + vec3(d.x * cos(a) - d.y * sin(a), d.x * sin(a) + d.y * cos(a), d.z);
    }
    return t;
  }

  vec3 placeAt(float progress, out float alpha, out float tint) {
    float h = clamp(aTarget.y * 0.5 + 0.5, 0.0, 1.0);
    float outT = clamp(progress / 0.28 - aSeed * 0.25, 0.0, 1.0);
    float inStart = 0.18 + 0.25 * h + 0.08 * aSeed;           // bottom first, like Endfield's build-up from the ground
    float inT = clamp((progress - inStart) / 0.49, 0.0, 1.0);   // the last particle lands exactly at progress 1
    vec3 target = shapeTarget(aTarget);
    if (inT <= 0.0) {
      // Old surface breaks into a drifting cloud and fades.
      vec3 p = aStart + curl(aStart * 1.6, aSeed * 6.283) * 0.45 * outT + vec3(0.0, -0.25 * outT * outT, 0.0);
      alpha = 1.0 - smoothstep(0.55, 1.0, outT); tint = outT; return p;
    }
    float e = easeOutCubic(inT);
    vec3 scatter = curl(aTarget * 1.3, aSeed * 6.283) * 0.9 * (1.0 - e);
    alpha = smoothstep(0.0, 0.15, inT); tint = 1.0 - e;
    return target + scatter + vec3(0.0, LIFT * pow(1.0 - e, 1.6), 0.0);
  }

  // Swap swirl (reference-analysis 16.6): the cloud spins about the vertical axis, ramping up while the old model
  // dissolves and easing out as the new one forms. Speed w(p) = W * (p/R)^2 then W * (1 - (p-R)/(1-R))^2, so the
  // total is W/3 = SWIRL_TURNS whole turns and the new model lands at its rest yaw.
  const float RAMP = 0.35; const float SWIRL_TURNS = 2.0;
  const float SWIRL_DIRECTION = 1.0;   // same sign as IDLE_YAW_DIRECTION: CCW from above, front moves left to right
  float swirlAngle(float p) {
    if (p <= 0.0 || p >= 1.0) return 0.0;
    float w = SWIRL_TURNS * 3.0 * 6.2831853;
    if (p < RAMP) { float u = p / RAMP; return w * RAMP * u * u * u / 3.0; }
    float v = (p - RAMP) / (1.0 - RAMP);
    return w * (RAMP + (1.0 - RAMP) * (1.0 - pow(1.0 - v, 3.0))) / 3.0;
  }

  void main() {
    float alpha, tint;
    float progress = uProgress - aTail * uLag;
    vec3 p = placeAt(progress, alpha, tint);
    // Per-particle phase and radius variation keep the vortex from turning like a rigid plate; both vanish on landing.
    float settle = 1.0 - smoothstep(0.7, 1.0, progress);
    float ang = SWIRL_DIRECTION * swirlAngle(progress) * (1.0 + 0.3 * (aSeed - 0.5) * settle);
    float spread = 1.0 + sin(3.1415927 * clamp(progress / 0.8, 0.0, 1.0)) * (0.1 + 0.35 * fract(aSeed * 13.0)) * settle;
    float ca = cos(ang), sa = sin(ang);
    p = vec3((p.x * ca + p.z * sa) * spread, p.y, (-p.x * sa + p.z * ca) * spread);
    // First-view assembly (spec 10.12): every point starts in a seeded dust volume around the stage and gathers onto its
    // sampled target, the core first and the tips last; in-flight points carry the red tint. uIntro 1 is the normal state.
    if (uIntro < 1.0) {
      float reach = clamp(length(aTarget) / 1.6, 0.0, 1.0);
      float iT = clamp((uIntro - 0.3 * fract(aSeed * 7.31) - 0.2 * reach) / 0.5, 0.0, 1.0);
      float ie = easeOutCubic(iT);
      vec3 dir = normalize(vec3(fract(aSeed * 12.9898), fract(aSeed * 78.233), fract(aSeed * 37.719)) * 2.0 - 1.0 + 1e-3);
      vec3 dust = dir * vec3(1.0, 0.75, 0.6) * (0.8 + 0.7 * fract(aSeed * 91.7)) + curl(aTarget * 0.9 + uIntro, aSeed * 6.283) * 0.3;
      p = mix(dust, p, ie);
      alpha *= mix(0.7, 1.0, smoothstep(0.0, 0.5, iT)) * smoothstep(0.0, 0.12, uIntro);
      tint = max(tint, 1.0 - ie);
    }
    vec3 n = vec3(aNormal.x * ca + aNormal.z * sa, aNormal.y, -aNormal.x * sa + aNormal.z * ca);
    if (uModel == 0 && aPart > 2.5 && aTarget.y > mix(-0.9, 0.9, uWound) && progress >= 1.0) alpha = 0.0;
    float cy = cos(uYaw), sy = sin(uYaw), cp = cos(0.32 + uPitch), sp = sin(0.32 + uPitch);
    vec3 q = vec3(p.x * cy + p.z * sy, p.y, -p.x * sy + p.z * cy);
    q = vec3(q.x, q.y * cp - q.z * sp, q.y * sp + q.z * cp);
    // Silhouette light: points whose surface turns away from the camera glow brighter, like a rim, so the cloud reads as
    // a volume instead of a flat scatter. Only sampled models carry normals; the rim fades in as points land.
    vec3 nq = vec3(n.x * cy + n.z * sy, n.y, -n.x * sy + n.z * cy);
    nq = vec3(nq.x, nq.y * cp - nq.z * sp, nq.y * sp + nq.z * cp);
    float hasNormal = step(0.5, dot(aNormal, aNormal));
    float rim = pow(1.0 - abs(nq.z), 1.5);
    vLight = mix(1.0, mix(1.0, mix(0.8, 1.8, rim), hasNormal), 1.0 - tint);
    vCol = aColor;
    float persp = 1.0 / (3.6 - q.z);
    gl_Position = vec4(q.x * persp * uAspect.x, q.y * persp * uAspect.y, 0.0, 1.0);
    vDepth = clamp(q.z * 0.5 + 0.5, 0.0, 1.0);
    gl_PointSize = uSize * persp * 3.6 * mix(0.75, 1.25, vDepth);
    // Only one particle in five draws a trail, which keeps the streaks thin and countable as in the reference.
    vAlpha = alpha * (1.0 - aTail) * (uLag > 0.0 && fract(aSeed * 31.0) > 0.2 ? 0.0 : 1.0);
    vTint = tint; vRed = aColor.r >= 0.0 ? 0.0 : (aPart > 2.5 || (uModel == 1 && aPart > 1.5 && aPart < 2.5) || fract(aSeed * 97.0) < 0.06) ? 1.0 : 0.0;
  }`.replace('LIFT', LIFT.toFixed(2));

  const FS = `#version 300 es
  precision mediump float;
  in float vAlpha; in float vTint; in float vDepth; in float vRed; in vec3 vCol; in float vLight;
  uniform vec3 uInk; uniform vec3 uRed; uniform float uLines; uniform float uGain; out vec4 o;
  void main() {
    float fall = 1.0;
    // Brighter core with the same soft round edge: points read as distinct dots at Endfield's 2-3 px (Q28, 2026-12-26).
    if (uLines < 0.5) { vec2 d = gl_PointCoord - 0.5; float r = length(d); fall = smoothstep(0.5, 0.18, r) + 0.25 * smoothstep(0.22, 0.0, r); }
    // Depth fade carries the volume; red marks the thread parts and every particle in flight.
    // Sampled points carry their material's tint (point-colour.js); baked and stand-in points (colour -1) use the stage ink.
    vec3 base = vCol.r >= 0.0 ? vCol : uInk;
    vec3 col = mix(base, uRed, max(vRed * 0.9, vTint * 0.55));
    float a = vAlpha * fall * mix(0.22, 0.95, vDepth) * vLight * (uLines > 0.5 ? 0.22 * vTint : 0.72) * uGain;
    o = vec4(col * a, a);
  }`;

  // Mean point diameter in CSS px; depth spreads it 0.75-1.25x, so 2.3 gives ~1.7-2.9 px at mid depth and up to ~3.5 px in front (Endfield measured 2-3 px).
  const POINT_SIZE_CSS = 2.3;

  // Per-model staging: scale, roll (CPU, once), rest yaw, and gain so thin objects do not burn out under additive blending.
  // Kumokiri (Norinde game mesh, 27/12) on a 29 deg diagonal, lifted so the blade that swings toward the camera during the
  // auto-turn stays inside the stage; sized with extent() to sweep at most 0.92 of the canvas at pitch 0.
  const STAGING = { spool: { scale: 1, roll: 0, rest: 0.5, gain: 1 }, kumokiri: { scale: 1.665, roll: 0.5, rest: -0.12, gain: 0.95, shift: [-0.18, 0.47] }, tacet_mark: { scale: 1.45, roll: 0.18, rest: -0.3, gain: 0.6 } };
  function stage(model, name) {
    const st = STAGING[name], c = Math.cos(st.roll), s2 = Math.sin(st.roll), p = model.pos;
    for (let i = 0; i < p.length; i += 3) { const x = p[i], y = p[i + 1]; p[i] = (x * c - y * s2) * st.scale; p[i + 1] = (x * s2 + y * c) * st.scale; p[i + 2] *= st.scale; }
    const [sx, sy] = st.shift || [0, 0];
    for (let i = 0; i < p.length; i += 3) { p[i] += sx; p[i + 1] += sy; }
    if (model.nrm) { const nn = model.nrm; for (let i = 0; i < nn.length; i += 3) { const x = nn[i], y = nn[i + 1]; nn[i] = x * c - y * s2; nn[i + 1] = x * s2 + y * c; } }
    const v = model.pivot; model.pivot = [(v[0] * c - v[1] * s2) * st.scale + sx, (v[0] * s2 + v[1] * c) * st.scale + sy, v[2] * st.scale];
    return model;
  }

  function makeRng(seed) { let s = seed; return () => (s = (s * 16807) % 2147483647) / 2147483647; }

  function spool(n) {
    const r = makeRng(3), pos = new Float32Array(n * 3), part = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      const a = r() * 6.283, kind = i % 9;
      let x, y, z, k;
      if (kind < 3) { const rr = 0.5; x = Math.cos(a) * rr; z = Math.sin(a) * rr; y = (r() * 2 - 1) * 0.92; k = 0; }
      else if (kind === 3) { const rr = 0.5 + Math.sqrt(r()) * 0.45; x = Math.cos(a) * rr; z = Math.sin(a) * rr; y = (r() > 0.5 ? 1 : -1) * (0.95 + r() * 0.04); k = 0; }
      else if (kind === 4) { const rim = r() > 0.5 ? 0.95 : 0.5; x = Math.cos(a) * rim; z = Math.sin(a) * rim; y = (r() > 0.5 ? 1 : -1) * (r() > 0.5 ? 0.95 : 0.99); k = 0; } // edge rings carry the silhouette
      else { const t = r(), b = t * 6.283 * 26; x = Math.cos(b) * 0.55; z = Math.sin(b) * 0.55; y = -0.9 + t * 1.8; k = 3; }
      pos.set([x * 0.9, y * 0.9, z * 0.9], i * 3); part[i] = k;
    }
    return { pos, part, pivot: [0, 0, 0] };
  }

  function kumokiriStandIn(n) {
    // Two long single-edged blades crossing at a pivot ring; replaced by the sampled kumokiri.glb when present.
    const r = makeRng(11), pos = new Float32Array(n * 3), part = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      const k = i % 9 === 0 ? 2 : (i % 2);
      let x, y, z;
      if (k === 2) { const a = r() * 6.283, rr = 0.06 + r() * 0.03; x = Math.cos(a) * rr; y = Math.sin(a) * rr; z = (r() - 0.5) * 0.05; }
      else { const t = r(), w = 0.12 * Math.sin(Math.PI * Math.min(1, t * 1.2)) * (1 - t * 0.6); x = -1 + t * 1.55; y = (r() * w - w / 2) + (k ? -0.04 : 0.04) + 0.06 * Math.sin(t * 3); z = (k ? -0.02 : 0.02) + (r() - 0.5) * 0.02; }
      pos.set([x, y, z], i * 3); part[i] = k;
    }
    return { pos, part, pivot: [0, 0, 0] };
  }

  function tacetStandIn(n) {
    // Ring with a vertical blade through it: a neutral emblem until tacet_mark.glb is sampled.
    const r = makeRng(5), pos = new Float32Array(n * 3), part = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      let x, y; const z = (r() - 0.5) * 0.04;
      if (i % 3) { const a = r() * 6.283, rr = 0.62 + r() * 0.08; x = Math.cos(a) * rr; y = Math.sin(a) * rr * 0.9; }
      else { const t = r() * 2 - 1, w = 0.09 * (1 - Math.abs(t)); x = (r() - 0.5) * 2 * w; y = t * 0.95; }
      pos.set([x, y, z], i * 3); part[i] = 0;
    }
    return { pos, part, pivot: [0, 0, 0] };
  }

  async function loadBaked(name, n) {
    // Points baked from the uncommitted GLB (tech.md 2.12); any failure keeps the procedural stand-in.
    try {
      const res = await fetch(`/frontend/public/game-assets/points/${name}.bin`);
      if (!res.ok) return null;
      const buf = await res.arrayBuffer(), head = new DataView(buf, 0, 12);
      if (String.fromCharCode(...new Uint8Array(buf, 0, 4)) !== 'CHPT') return null;
      const count = head.getUint32(8, true), src = new Float32Array(buf, 12, count * 4);
      const pos = new Float32Array(n * 3), part = new Float32Array(n), piv = [0, 0, 0]; let pc = 0;
      for (let i = 0; i < n; i++) {
        const j = Math.floor((i / n) * count) * 4;
        pos.set([src[j], src[j + 1], src[j + 2]], i * 3); part[i] = src[j + 3];
        if (src[j + 3] === 2) { piv[0] += src[j]; piv[1] += src[j + 1]; piv[2] += src[j + 2]; pc++; }
      }
      return { pos, part, pivot: pc ? piv.map((v) => v / pc) : [0, 0, 0], baked: true };
    } catch { return null; }
  }

  function shuffleInto(model, rng) {
    // Random pairing between models makes the swap read as one cloud reforming, not points sliding in lanes.
    const n = model.part.length, idx = Array.from({ length: n }, (_, i) => i);
    for (let i = n - 1; i > 0; i--) { const j = Math.floor(rng() * (i + 1)); [idx[i], idx[j]] = [idx[j], idx[i]]; }
    const pos = new Float32Array(n * 3), part = new Float32Array(n), nrm = new Float32Array(n * 3), col = new Float32Array(n * 3).fill(-1);
    idx.forEach((s, d) => {
      pos.set(model.pos.subarray(s * 3, s * 3 + 3), d * 3); part[d] = model.part[s];
      if (model.nrm) nrm.set(model.nrm.subarray(s * 3, s * 3 + 3), d * 3);
      if (model.col) col.set(model.col.subarray(s * 3, s * 3 + 3), d * 3);
    });
    return { ...model, pos, part, nrm, col };
  }

  window.ParticleShowcase = async function create(canvas, opts) {
    const gl = canvas.getContext('webgl2', { antialias: false, alpha: true, premultipliedAlpha: true });
    if (!gl) return null;
    const smallOrTouch = matchMedia('(max-width: 767px), (pointer: coarse)').matches; // phones get the mid tier even with many cores (thermal budget)
    const tierName = params.get('tier') || ((navigator.hardwareConcurrency || 8) <= 4 || smallOrTouch ? 'mid' : 'high');
    const tier = TIERS[tierName] || TIERS.high, N = tier.n;
    // Fewer points read fainter; growing each point by the fourth root of the count ratio keeps the shape legible (low: 1.41x).
    const sparseBoost = Math.pow(BASE_N / N, 0.25);
    // Additive light grows with the count; a 0.3 power keeps the total close to the 16k tuning without dimming each point.
    const densityGain = Math.pow(BASE_N / N, 0.3);
    const sh = (t, s) => { const x = gl.createShader(t); gl.shaderSource(x, s); gl.compileShader(x); if (!gl.getShaderParameter(x, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(x)); return x; };
    const pr = gl.createProgram(); gl.attachShader(pr, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, FS)); gl.linkProgram(pr);
    if (!gl.getProgramParameter(pr, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(pr));
    gl.useProgram(pr);
    const U = {}; ['uIntro', 'uProgress', 'uYaw', 'uPitch', 'uSize', 'uOpen', 'uWound', 'uLag', 'uModel', 'uPivot', 'uAspect', 'uInk', 'uRed', 'uLines', 'uGain'].forEach((k) => { U[k] = gl.getUniformLocation(pr, k); });
    const A = {}; ['aStart', 'aTarget', 'aSeed', 'aPart', 'aTail', 'aNormal', 'aColor'].forEach((k) => { A[k] = gl.getAttribLocation(pr, k); });

    const rng = makeRng(42);
    const stand = { spool: spool(N), kumokiri: kumokiriStandIn(N), tacet_mark: tacetStandIn(N) };
    const models = {};
    // Live surface sampling (point-sampler.js) when the page provides it, else the 16k bake, else the stand-in.
    const sampleLive = async (name) => { try { return opts.sample ? await opts.sample(name, N) : null; } catch { return null; } };
    for (const name of opts.models) models[name] = shuffleInto(stage((await sampleLive(name)) || (await loadBaked(name, N)) || stand[name], name), rng);
    const MODEL_ID = { spool: 0, kumokiri: 1, tacet_mark: 2 };

    const seeds = new Float32Array(N).map(() => rng());
    // Two vertex sets share one program: N points, and 2N vertices (head + tail) for the in-flight trails.
    function makeSet(dup) {
      const vao = gl.createVertexArray(); gl.bindVertexArray(vao);
      const mk = (loc, size, data) => { const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, data, gl.DYNAMIC_DRAW); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, size, gl.FLOAT, false, 0, 0); return b; };
      const double = (arr, size) => { if (!dup) return arr; const o = new Float32Array(arr.length * 2); for (let i = 0; i < arr.length / size; i++) { o.set(arr.subarray(i * size, i * size + size), i * 2 * size); o.set(arr.subarray(i * size, i * size + size), (i * 2 + 1) * size); } return o; };
      const set = { vao, dup, double };
      set.start = mk(A.aStart, 3, double(new Float32Array(N * 3), 3));
      set.target = mk(A.aTarget, 3, double(new Float32Array(N * 3), 3));
      set.part = mk(A.aPart, 1, double(new Float32Array(N), 1));
      set.normal = mk(A.aNormal, 3, double(new Float32Array(N * 3), 3));
      set.color = mk(A.aColor, 3, double(new Float32Array(N * 3).fill(-1), 3));
      mk(A.aSeed, 1, double(seeds, 1));
      if (dup) mk(A.aTail, 1, new Float32Array(N * 2).map((_, i) => i % 2)); else { gl.disableVertexAttribArray(A.aTail); gl.vertexAttrib1f(A.aTail, 0); }
      return set;
    }
    const points = makeSet(false), trails = tier.trails ? makeSet(true) : null;
    function upload(set, buf, data, size) { gl.bindVertexArray(set.vao); gl.bindBuffer(gl.ARRAY_BUFFER, buf); gl.bufferSubData(gl.ARRAY_BUFFER, 0, set.double(data, size)); }

    let current = opts.models[0], previous = null, progress = 1, swapStart = 0, queued = null;
    let wound = opts.wound ?? 0.66, open = 0, openTarget = 0;
    function setModels(from, to) {
      for (const set of [points, trails].filter(Boolean)) {
        upload(set, set.start, models[from].pos, 3); upload(set, set.target, models[to].pos, 3); upload(set, set.part, models[to].part, 1);
        upload(set, set.normal, models[to].nrm, 3); upload(set, set.color, models[to].col, 3);
      }
    }
    setModels(current, current);

    // Rotation is one continuous state, angle plus angular velocity, kept across swaps. Dragging sets both; on release the
    // velocity decays exponentially toward the idle auto-turn velocity in the turning direction, so the model stays where
    // it was left and keeps turning from there with no jump, no zero-velocity frame and no return to a rest pose.
    let inputYaw = STAGING[opts.models[0]].rest, yaw = inputYaw, pitch = 0, omega = REDUCED ? 0 : IDLE_YAW_DIRECTION * AUTO_YAW_SPEED, dragging = false, lastX = 0, lastY = 0, lastMove = 0, lastInput = -1e9, frame = 0, lastT = 0;
    let slow = 0, frozen = false, onScreen = true, enabled = true;
    // View zoom on top of the staging scale (spec 10.11a); the page binds the gestures (view-controls.js bindZoomGestures).
    let zoom = 1;
    const touching = new Set();   // pointers down on the grab surface: a second one is a pinch, never a drag
    // First-view assembly: held at 0 (an empty stage) until the page calls playIntro; 1 is the normal state.
    const INTRO_S = tierName === 'low' ? 1.2 : 2.2;
    let intro = opts.intro ? 0 : 1, introRun = false, introDone = null;
    const hexRgb = (h) => { h = h.trim().replace('#', ''); return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) / 255); };

    function draw() {
      const dpr = Math.min(devicePixelRatio, tier.dpr), w = canvas.clientWidth, h = canvas.clientHeight;
      if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr); }
      gl.viewport(0, 0, canvas.width, canvas.height); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
      gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE); // additive: overlapping points add light, no bloom pass
      const cs = getComputedStyle(canvas), m = Math.min(w, h) * (opts.scale || 1.9) * zoom;
      gl.uniform3fv(U.uInk, hexRgb(cs.getPropertyValue('--stage-ink'))); gl.uniform3fv(U.uRed, hexRgb(cs.getPropertyValue('--stage-thread')));
      gl.uniform2f(U.uAspect, m / w, m / h); gl.uniform1f(U.uSize, POINT_SIZE_CSS * sparseBoost * dpr);
      gl.uniform1f(U.uIntro, intro); gl.uniform1f(U.uYaw, yaw); gl.uniform1f(U.uPitch, pitch); gl.uniform1f(U.uProgress, progress);
      gl.uniform1f(U.uOpen, open); gl.uniform1f(U.uWound, wound); gl.uniform1i(U.uModel, MODEL_ID[current] ?? 0);
      gl.uniform3fv(U.uPivot, models[current].pivot); gl.uniform1f(U.uGain, densityGain * (previous && progress < 1 ? STAGING[previous].gain + (STAGING[current].gain - STAGING[previous].gain) * progress : STAGING[current].gain));
      gl.uniform1f(U.uLines, 0); gl.uniform1f(U.uLag, 0);
      gl.bindVertexArray(points.vao); gl.drawArrays(gl.POINTS, 0, N);
      if (trails && progress < 1 && !REDUCED) {
        gl.uniform1f(U.uLines, 1); gl.uniform1f(U.uLag, 0.04);
        gl.bindVertexArray(trails.vao); gl.drawArrays(gl.LINES, 0, N * 2);
      }
    }

    function step(now) {
      frame = 0; const dt = Math.min(0.05, lastT ? (now - lastT) / 1000 : 1 / 60); lastT = now;
      if (dt > 0.033) { if (++slow > 30 && tierName !== 'low') console.info('tier would drop'); } else slow = 0;
      if (progress < 1 && !frozen) progress = REDUCED ? 1 : Math.min(1, (now - swapStart) / SWAP_MS);
      if (progress >= 1 && swapStart) { swapStart = 0; setModels(current, current); }
      if (introRun && !frozen) { intro = Math.min(1, intro + dt / INTRO_S); if (intro >= 1) { introRun = false; introDone?.(); } }
      open += REDUCED ? openTarget - open : (openTarget - open) * (1 - Math.exp(-dt * 8));
      if (!dragging) {
        const idle = REDUCED ? 0 : IDLE_YAW_DIRECTION * AUTO_YAW_SPEED;   // a clockwise flick decelerates through zero into this
        // Heavy damping while the turn opposes the idle direction, normal damping once it agrees: the rate switches, the velocity stays continuous.
        const rate = Math.sign(omega) === -IDLE_YAW_DIRECTION ? BRAKE_DAMPING : INERTIA_DAMPING;
        omega = REDUCED ? 0 : idle + (omega - idle) * Math.exp(-dt * rate);
        inputYaw += omega * dt;
        if (now - lastInput > IDLE_MS) pitch += (0 - pitch) * (1 - Math.exp(-dt * PITCH_SETTLE));
      }
      yaw = REDUCED ? inputYaw : yaw + (inputYaw - yaw) * (1 - Math.exp(-dt * FOLLOW));
      draw();
      const autoTurning = !REDUCED && !dragging;
      if (!onScreen || !enabled || document.hidden) return;   // paused off-screen, behind the material view or in a hidden tab
      const moving = autoTurning || introRun || progress < 1 || dragging || Math.abs(inputYaw - yaw) > 1e-3 || Math.abs(pitch) > 1e-3 || Math.abs(openTarget - open) > 1e-3 || now - lastInput < IDLE_MS + 50;
      if (moving) schedule();
    }
    function schedule() { if (!frame) frame = requestAnimationFrame(step); }

    function swapTo(name) {
      if (name === current && progress >= 1) return;
      if (progress < 1) { queued = { to: name }; return; }
      setModels(current, name); previous = current; current = name; progress = 0; swapStart = performance.now();
      schedule();   // the new model inherits the current yaw and angular velocity; the swirl only adds on top and ends at zero extra speed
      const wait = () => { if (progress < 1) return setTimeout(wait, 50); if (queued) { const q = queued; queued = null; swapTo(q.to); } };
      setTimeout(wait, SWAP_MS + 30);
    }

    const grab = opts.grab;
    grab.addEventListener('pointerdown', (e) => { touching.add(e.pointerId); if (touching.size > 1) { dragging = false; omega = 0; grab.classList.remove('dragging'); return; } dragging = true; omega = 0; lastMove = performance.now(); lastX = e.clientX; lastY = e.clientY; lastInput = performance.now(); try { grab.setPointerCapture(e.pointerId); } catch { /* synthetic pointers have no capture target */ } grab.classList.add('dragging'); schedule(); });
    grab.addEventListener('pointermove', (e) => { if (!dragging || touching.size > 1) return; const dx = e.clientX - lastX, dy = e.clientY - lastY; lastX = e.clientX; lastY = e.clientY;
      const t = performance.now(), dts = Math.max(0.008, (t - lastMove) / 1000); lastMove = t;
      inputYaw += dx * RAD_PER_PX; omega += (dx * RAD_PER_PX / dts - omega) * 0.5; if (e.pointerType !== 'touch') pitch = Math.max(-MAX_PITCH, Math.min(MAX_PITCH, pitch + dy * RAD_PER_PX * 0.5)); lastInput = performance.now(); schedule(); });
    const end = (e) => { touching.delete(e.pointerId); if (!dragging) return; dragging = false;
      if (performance.now() - lastMove > 80) omega = 0;   // held still before letting go: no fling
      if (REDUCED) omega = 0; grab.classList.remove('dragging'); lastInput = performance.now(); schedule(); };
    grab.addEventListener('pointerup', end); grab.addEventListener('pointercancel', end);
    grab.addEventListener('keydown', (e) => {
      const d = { ArrowLeft: -KEY_STEP, ArrowRight: KEY_STEP }[e.key];
      if (d !== undefined) { e.preventDefault(); inputYaw += d; lastInput = performance.now(); schedule(); return; }
      if (current === 'kumokiri' && (e.key === 'ArrowUp' || e.key === 'ArrowDown')) { e.preventDefault(); openTarget = Math.max(0, Math.min(OPEN_MAX, openTarget + (e.key === 'ArrowUp' ? OPEN_STEP : -OPEN_STEP))); lastInput = performance.now(); schedule(); }
    });
    new IntersectionObserver(([e]) => { onScreen = e.isIntersecting; lastT = 0; if (onScreen) schedule(); }).observe(canvas);
    document.addEventListener('visibilitychange', () => { lastT = 0; if (!document.hidden) schedule(); });
    new MutationObserver(draw).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
    addEventListener('resize', draw);
    draw();
    return {
      has: (name) => name in models,
      swapTo, tier: tierName, count: N,
      setWound(v) { wound = v; schedule(); },
      // Runs the first-view assembly once; reduced motion lands at once. Resolves when the model has formed.
      playIntro({ reduced = REDUCED } = {}) {
        if (intro >= 1 || reduced) { intro = 1; draw(); return Promise.resolve(); }
        return new Promise((done) => { introDone = done; introRun = true; lastT = 0; schedule(); });
      },
      freezeIntro(v) { intro = v; frozen = v < 1; draw(); },   // review hook for screenshots
      // Review hook for screenshots: hold a swap at a fixed progress (not part of the product API).
      freezeAt(p) { frozen = p < 1; progress = p; draw(); },
      setOpen(v) { openTarget = v; schedule(); },
      // The material view hands its pose back on the way out, so the cloud resumes where the metal was, no ease.
      setPose({ yaw: y, open: o, zoom: z = zoom }) { inputYaw = yaw = y; open = openTarget = o; zoom = z; schedule(); },
      // The material view takes over the stage: stop drawing, and hand the facing over in both directions.
      setEnabled(v) { enabled = v; lastT = 0; if (v) schedule(); },
      setYaw(v) { inputYaw = yaw = v; schedule(); },
      get zoom() { return zoom; },
      setZoom(v) { zoom = v; schedule(); },
      // Reset view: the model's rest facing, level pitch and no zoom; the idle turn carries on from there.
      resetView() { zoom = 1; inputYaw = yaw = STAGING[current].rest; pitch = 0; schedule(); },
      // Pose for the material view: roll, camera elevation, and the on-screen half-length as a fraction of min(width, height)
      // at z = 0 (persp 1 / 3.6, NDC to px / 2); shift and the eye distance (3.6 staged units) in model half-lengths, so
      // the metal view's perspective foreshortens the near tip exactly as the cloud does.
      // Review hook: the NDC box a model sweeps over a full auto-turn (same projection as the shader, closed blades).
      extent(name = current, pitch = 0, k = 1, dy = 0, dr = 0) {   // k, dy, dr: try a staging scale factor, lift and extra roll
        const pos = models[name].pos, w = canvas.clientWidth, h = canvas.clientHeight, m = Math.min(w, h) * (opts.scale || 1.9);
        const box = [Infinity, Infinity, -Infinity, -Infinity], cp = Math.cos(0.32 + pitch), sp = Math.sin(0.32 + pitch);
        for (let step = 0; step < 72; step += 1) {
          const cy = Math.cos((step / 72) * 6.2831853), sy = Math.sin((step / 72) * 6.2831853);
          for (let i = 0; i < pos.length; i += 3) {
            const rx = pos[i] * Math.cos(dr) - pos[i + 1] * Math.sin(dr), ry = pos[i] * Math.sin(dr) + pos[i + 1] * Math.cos(dr);
            const px = rx * k, py = ry * k + dy, pz = pos[i + 2] * k;
            const x = px * cy + pz * sy, z0 = -px * sy + pz * cy, y = py * cp - z0 * sp, z = py * sp + z0 * cp;
            const f = 1 / (3.6 - z), nx = x * f * (m / w), ny = y * f * (m / h);
            box[0] = Math.min(box[0], nx); box[1] = Math.min(box[1], ny); box[2] = Math.max(box[2], nx); box[3] = Math.max(box[3], ny);
          }
        }
        return box.map((v) => +v.toFixed(3));
      },
      poseOf: (name) => ({ roll: STAGING[name].roll, elevation: 0.32, fill: (STAGING[name].scale * (opts.scale || 1.9)) / 7.2,
        shift: (STAGING[name].shift || [0, 0]).map((v) => v / STAGING[name].scale), distance: 3.6 / STAGING[name].scale }),
      get current() { return current; },
      baked: Object.fromEntries(opts.models.map((m) => [m, !!models[m].baked])),
      state: () => ({ omega: +omega.toFixed(4), onScreen, intro: +intro.toFixed(3), model: current, progress: +progress.toFixed(3), yaw: +yaw.toFixed(3), inputYaw: +inputYaw.toFixed(6), open: +open.toFixed(3), zoom: +zoom.toFixed(3), dragging }),
    };
  };
})();
