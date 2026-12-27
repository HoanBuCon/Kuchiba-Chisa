// Home hero background video with sound (spec 6.8, tech 2.14). Prototype only; production is a React hook.
// Review flags: ?autoplay=blocked forces the browser-blocked path, ?savedata simulates Save-Data, ?novideo the missing-asset path.
(function () {
  const ASSETS = '/frontend/public/game-assets/';
  const PREF_KEY = 'chisa-hero-sound';
  const FADE_MS = 400;
  const DEFAULT_STORY_VOLUME = 0.15; // owner decision 2026-12-26; iOS ignores it (volume is read-only there)
  const VISIBLE_RATIO = 0.25;
  const flags = new URLSearchParams(location.search);
  const hero = document.getElementById('hero'), video = document.getElementById('hero-video');
  const playBtn = document.getElementById('v-play'), soundBtn = document.getElementById('v-sound'), hint = document.getElementById('v-hint');
  const vol = document.getElementById('v-vol'), volOut = document.getElementById('v-vol-out'), volWrap = document.getElementById('v-vol-wrap');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches || flags.has('reduced');
  const saveData = (navigator.connection && navigator.connection.saveData) || flags.has('savedata');
  const narrow = matchMedia('(max-width: 767px)').matches;

  const pref = (() => { try { return JSON.parse(localStorage.getItem(PREF_KEY)) || {}; } catch { return {}; } })();
  const state = { volume: pref.volume ?? DEFAULT_STORY_VOLUME, explicitMute: pref.muted === true, userPaused: false, onScreen: true, blocked: false, fadeFrame: 0 };
  const save = () => localStorage.setItem(PREF_KEY, JSON.stringify({ muted: state.explicitMute, volume: state.volume }));

  function fadeTo(target, then) {
    // iOS ignores volume writes; muted is the only lever there, so fades collapse to an instant switch.
    cancelAnimationFrame(state.fadeFrame);
    const from = video.volume, t0 = performance.now();
    const step = (now) => {
      const k = Math.min(1, (now - t0) / FADE_MS);
      video.volume = from + (target - from) * k;
      if (k < 1) state.fadeFrame = requestAnimationFrame(step); else if (then) then();
    };
    state.fadeFrame = requestAnimationFrame(step);
  }

  function render() {
    const muted = video.muted;
    soundBtn.setAttribute('aria-pressed', String(muted));
    soundBtn.dataset.state = state.blocked && !state.explicitMute ? 'blocked' : muted ? 'muted' : 'on';
    hint.textContent = soundBtn.dataset.state === 'blocked' ? 'Chạm vào trang để bật tiếng' : '';
    const paused = video.paused;
    playBtn.setAttribute('aria-label', paused ? 'Phát video nền' : 'Tạm dừng video nền');
    playBtn.innerHTML = paused
      ? '<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M7 4l13 8-13 8z"/></svg>'
      : '<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M7 5h3v14H7zM14 5h3v14h-3z"/></svg>';
    vol.value = Math.round(state.volume * 100); volOut.textContent = vol.value;
  }

  async function start() {
    // Sound on is the intended default; browsers that refuse unmuted autoplay get a muted start and a "tap for sound" state.
    const wantSound = !state.explicitMute && !narrow;
    video.muted = !wantSound; video.volume = 0;
    try {
      if (flags.get('autoplay') === 'blocked' && wantSound) throw new DOMException('forced', 'NotAllowedError');
      await video.play();
      if (wantSound) fadeTo(state.volume);
      else state.blocked = narrow && !state.explicitMute;
    } catch {
      video.muted = true; state.blocked = !state.explicitMute;
      try { await video.play(); } catch { /* even muted autoplay refused: the poster frame stays */ }
    }
    render();
  }

  function unmute() {
    state.blocked = false; video.muted = false; video.volume = 0; fadeTo(state.volume); render();
  }

  function softPause() { if (video.paused) return; if (video.muted) { video.pause(); render(); return; } fadeTo(0, () => { video.pause(); render(); }); }
  function softResume() {
    if (state.userPaused || !state.onScreen || document.hidden || video.readyState === 0) return;
    video.play().then(() => { if (!video.muted) { video.volume = 0; fadeTo(state.volume); } render(); }).catch(() => {});
  }

  async function init() {
    let entry = null;
    try { entry = (await (await fetch(`${ASSETS}manifest.json`)).json()).video.story; } catch { /* missing manifest keeps the committed hero */ }
    if (!entry || flags.has('novideo')) return;
    const poster = ASSETS + (narrow ? entry.poster720 : entry.poster);
    hero.classList.add('is-video');
    for (const s of entry.sources) {
      const el = document.createElement('source'); el.src = ASSETS + s.src; el.type = s.type; if (s.media) el.media = s.media; video.append(el);
    }
    video.poster = poster;
    // Volume is read-only on iOS: a write that does not stick hides the slider and leaves only mute.
    video.volume = 0.5; if (video.volume !== 0.5) volWrap.hidden = true; video.volume = 0;
    render();
    if (reduced || saveData) { video.preload = 'none'; return; } // poster only until the user presses play
    video.preload = 'auto'; start();
  }

  playBtn.addEventListener('click', () => {
    if (video.paused) { state.userPaused = false; if (video.readyState === 0) { start(); return; } softResume(); }
    else { state.userPaused = true; softPause(); }
  });
  soundBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    if (video.muted) { state.explicitMute = false; save(); if (video.paused && !state.userPaused) start(); else unmute(); }
    else { state.explicitMute = true; save(); fadeTo(0, () => { video.muted = true; render(); }); }
  });
  vol.addEventListener('input', () => {
    state.volume = vol.value / 100; volOut.textContent = vol.value;
    if (state.volume > 0 && video.muted) state.explicitMute = false;
    if (state.volume > 0 && video.muted && !video.paused) unmute(); else { cancelAnimationFrame(state.fadeFrame); video.volume = state.volume; }
    save(); render();
  });
  // The first real gesture anywhere lifts an autoplay block, unless the user chose mute.
  const firstGesture = (e) => {
    if (!state.blocked || state.explicitMute || e.target.closest('.media-ctl')) return;
    removeEventListener('pointerdown', firstGesture, true); removeEventListener('keydown', firstGesture, true);
    if (!video.paused) unmute();
  };
  addEventListener('pointerdown', firstGesture, true); addEventListener('keydown', firstGesture, true);

  new IntersectionObserver(([e]) => { state.onScreen = e.intersectionRatio >= VISIBLE_RATIO; state.onScreen ? softResume() : softPause(); },
    { threshold: [0, VISIBLE_RATIO, 1] }).observe(hero);
  document.addEventListener('visibilitychange', () => (document.hidden ? softPause() : softResume()));
  // Another media element starting takes priority; leaving the page stops the hero outright.
  document.addEventListener('play', (e) => { if (e.target !== video) { state.userPaused = true; softPause(); } }, true);
  addEventListener('pagehide', () => video.pause());

  window.__hero = { video, state, fadeTo };
  init();
})();
