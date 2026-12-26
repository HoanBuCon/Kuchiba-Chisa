// Swaps SVG fallbacks for game icons when the uncommitted asset folder is present; tinted by currentColor via CSS mask.
(function () {
  const BASE = '/frontend/public/game-assets/icons/';
  document.querySelectorAll('svg[data-icon]').forEach((svg) => {
    const src = `${BASE}${svg.dataset.icon}.png`, probe = new Image();
    probe.onload = () => { const s = document.createElement('span'); s.className = 'gicon'; s.setAttribute('aria-hidden', 'true'); s.style.setProperty('--src', `url("${src}")`); svg.replaceWith(s); };
    probe.src = src;
  });
})();
