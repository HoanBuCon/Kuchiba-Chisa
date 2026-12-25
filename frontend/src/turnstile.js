// Cloudflare Turnstile client. The script loads lazily, and only when the server
// reports a site key, so deployments without the check never contact Cloudflare.

export const TURNSTILE_HEADER = 'X-Turnstile-Token';
export const HUMAN_CHECK_ERROR_CODE = 'human_check_failed';
// Neutral text for forms (mirrors the API detail); the chat bubble speaks in Chisa's voice.
export const HUMAN_CHECK_MESSAGE = 'Không xác minh được bạn là người thật. Hãy thử lại.';
export const CHAT_HUMAN_CHECK_MESSAGE = 'Không xác minh được Senpai là người thật rồi... Senpai thử lại giúp em nhé.';

const SCRIPT_URL = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
const TOKEN_TIMEOUT_MS = 60_000;

export const turnstileHeaders = (token) => (token ? { [TURNSTILE_HEADER]: token } : {});

export const isHumanCheckFailure = (response) =>
  response.status === 403 && response.headers?.get('x-error-code') === HUMAN_CHECK_ERROR_CODE;

let scriptPromise = null;

// Resolves with window.turnstile; a failed load clears the cache so a retry can succeed.
export function loadTurnstile(doc = document, win = window) {
  if (win.turnstile) return Promise.resolve(win.turnstile);
  if (!scriptPromise) {
    scriptPromise = new Promise((resolve, reject) => {
      const script = doc.createElement('script');
      script.src = SCRIPT_URL;
      script.async = true;
      script.onload = () => (win.turnstile ? resolve(win.turnstile) : reject(new Error('turnstile')));
      script.onerror = () => reject(new Error('turnstile'));
      doc.head.appendChild(script);
    }).catch((error) => {
      scriptPromise = null;
      throw error;
    });
  }
  return scriptPromise;
}

// One-off token for actions without a form (a guest's first message, resending a
// verification mail). The widget stays invisible unless Cloudflare needs interaction.
export async function obtainTurnstileToken(siteKey, doc = document) {
  const turnstile = await loadTurnstile(doc);
  const host = doc.createElement('div');
  host.setAttribute('role', 'group');
  host.setAttribute('aria-label', 'Xác minh bạn là người thật');
  host.style.cssText = 'position:fixed;bottom:16px;left:50%;transform:translateX(-50%);z-index:2000';
  doc.body.appendChild(host);
  let widgetId = null;
  const cleanup = () => {
    if (widgetId !== null) turnstile.remove(widgetId);
    host.remove();
  };
  return new Promise((resolve, reject) => {
    // Every failure is a human-check failure so the UI shows that message, not a network error.
    const fail = (reason) => () => {
      clearTimeout(timer);
      const error = new Error(reason);
      error.humanCheck = true;
      reject(error);
    };
    const timer = setTimeout(fail('turnstile timeout'), TOKEN_TIMEOUT_MS);
    widgetId = turnstile.render(host, {
      sitekey: siteKey,
      appearance: 'interaction-only',
      callback: (token) => {
        clearTimeout(timer);
        resolve(token);
      },
      'error-callback': fail('turnstile error'),
      'expired-callback': fail('turnstile expired'),
      'timeout-callback': fail('turnstile timeout'),
    });
  }).finally(cleanup);
}
