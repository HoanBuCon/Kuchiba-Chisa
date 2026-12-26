// Swaps SVG fallbacks for game icons when the uncommitted asset folder is present; tinted by currentColor via CSS mask.
(function () {
  if (new URLSearchParams(location.search).has('reduced')) document.documentElement.classList.add('reduce-motion'); // review flag for reduced motion
  const BASE = '/frontend/public/game-assets/icons/';
  document.querySelectorAll('svg[data-icon]').forEach((svg) => {
    const src = `${BASE}${svg.dataset.icon}.png`, probe = new Image();
    // data-icon-art keeps a painted skill glyph as is (decorative, large); otherwise it becomes a currentColor mask.
    probe.onload = () => {
      const art = svg.hasAttribute('data-icon-art'), s = document.createElement(art ? 'img' : 'span');
      s.className = art ? 'gicon-art' : 'gicon'; s.setAttribute('aria-hidden', 'true');
      if (art) { s.src = src; s.alt = ''; } else s.style.setProperty('--src', `url("${src}")`);
      for (const k of ['width', 'height']) if (svg.getAttribute(k)) s.style[k === 'width' ? 'inlineSize' : 'blockSize'] = `${svg.getAttribute(k)}px`;
      svg.replaceWith(s);
    };
    probe.src = src;
  });
  const rail = document.querySelector('.rail');
  if (rail) {
    rail.addEventListener('keydown', (e) => { if (e.key === 'Escape') rail.dataset.dismissed = 'true'; });
    rail.addEventListener('focusout', (e) => { if (!rail.contains(e.relatedTarget)) delete rail.dataset.dismissed; });
  }
})();
