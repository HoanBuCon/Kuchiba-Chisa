import { useEffect, useRef, useState } from 'react';
import { loadTurnstile } from './turnstile.js';

// Managed widget inside a form. `resetKey` changes after each submit because a token is
// single-use; `onToken` receives '' whenever the previous token stops being valid.
export function TurnstileWidget({ siteKey, resetKey, onToken }) {
  const hostRef = useRef(null);
  const widgetRef = useRef(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    loadTurnstile()
      .then((turnstile) => {
        if (cancelled || !hostRef.current) return;
        widgetRef.current = turnstile.render(hostRef.current, {
          sitekey: siteKey,
          callback: (token) => onToken(token),
          'expired-callback': () => onToken(''),
          'error-callback': () => {
            onToken('');
            setFailed(true);
          },
        });
      })
      .catch(() => setFailed(true));
    return () => {
      cancelled = true;
      if (widgetRef.current !== null) window.turnstile?.remove(widgetRef.current);
      widgetRef.current = null;
    };
  }, [siteKey, onToken]);

  useEffect(() => {
    if (resetKey === 0 || widgetRef.current === null) return;
    onToken('');
    window.turnstile?.reset(widgetRef.current);
  }, [resetKey, onToken]);

  return (
    <div role="group" aria-label="Xác minh bạn là người thật">
      <div ref={hostRef} />
      {failed && (
        <div className="auth-error" role="alert">
          Không tải được bước xác minh. Senpai kiểm tra kết nối rồi tải lại trang nhé.
        </div>
      )}
    </div>
  );
}
