// One scroll-state source for the rail gauge (spec 6.9); the space-cut scrubs read the same scroll position.
(function (root) {
  const PROBE = 0.4; // a section becomes current once its top passes 40% of the viewport height

  // tops: section tops relative to the viewport. The page ends pin the answer: at the top the first section wins even
  // when it is short, and at the foot the last one wins even when its top can never reach the probe line.
  function activeSection(tops, { scrollY, viewH, docH }) {
    if (!tops.length) return -1;
    if (scrollY + viewH >= docH - 1) return tops.length - 1;
    if (scrollY <= 1) return 0;
    let current = 0;
    tops.forEach((top, i) => { if (top <= viewH * PROBE) current = i; });
    return current;
  }

  // One continuous step rail (spec 6.9.6): the fill ends at the reading line, so it moves with every scroll pixel and never
  // jumps between steps. markers: the step markers' viewport y; a marker counts as reached once the fill passes it.
  const READING_LINE = 0.5;
  // coverTop: the viewport y where content stops being hidden (the foot of a pinned stage on phones, else 0), so the fill
  // end is always in the visible part of the column.
  function readingLine(viewH, coverTop = 0) {
    const top = Math.min(Math.max(0, coverTop), viewH);
    return top + (viewH - top) * READING_LINE;
  }
  function railProgress({ trackTop, trackHeight, line, markers }) {
    const fill = trackHeight > 0 ? Math.min(1, Math.max(0, (line - trackTop) / trackHeight)) : 0;
    const reached = markers.filter((y) => y <= line).length;
    return { fill, reached, current: Math.max(0, reached - 1) };
  }

  function bindGauge(ids, gauge, onChange) {
    const sections = ids.map((id) => document.getElementById(id)), items = [...gauge.querySelectorAll('li')], pos = gauge.querySelector('.u-num');
    let frame = 0, last = -2;
    const update = () => {
      frame = 0;
      const doc = document.documentElement;
      const i = activeSection(sections.map((s) => s.getBoundingClientRect().top), { scrollY, viewH: innerHeight, docH: doc.scrollHeight });
      if (i === last) return;
      last = i;
      items.forEach((li, j) => (j === i ? li.setAttribute('aria-current', 'true') : li.removeAttribute('aria-current')));
      pos.textContent = `${i + 1}/${ids.length}`;
      if (onChange) onChange(i);
    };
    const schedule = () => { if (!frame) frame = requestAnimationFrame(update); };
    addEventListener('scroll', schedule, { passive: true }); addEventListener('resize', schedule);
    // Smooth anchor scrolls can end between frames; a final check after scrollend keeps the counter exact.
    addEventListener('scrollend', update);
    update();
    return { update };
  }

  root.ScrollState = { activeSection, bindGauge, readingLine, railProgress, PROBE, READING_LINE };
})(globalThis);
