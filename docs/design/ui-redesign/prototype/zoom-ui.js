// Page side of the cooperative zoom (spec 10.11a): the key name in the copy and the brief "hold Ctrl" toast. Every stage
// with zoom (Cảm xúc, Dấu ấn) uses these, next to view-controls.js bindZoomGestures for the input itself.

export const ZOOM_HINT_MS = 1200;

// Mac users zoom with Cmd, so the copy names the key they actually hold.
export function zoomKeyLabel(platform = '') {
  return /Mac|iPhone|iPad/.test(platform) ? '⌘' : 'Ctrl';
}

export function labelZoomKeys(root = document, platform = navigator.platform) {
  const label = zoomKeyLabel(platform);
  root.querySelectorAll('.zoom-key').forEach((k) => { k.textContent = label; });
}

// Returns show(): the toast appears for ZOOM_HINT_MS, a new call restarts the timer.
export function createZoomHint(toast, ms = ZOOM_HINT_MS) {
  let timer = 0;
  return () => {
    toast.classList.add('is-on'); clearTimeout(timer);
    timer = setTimeout(() => toast.classList.remove('is-on'), ms);
  };
}
