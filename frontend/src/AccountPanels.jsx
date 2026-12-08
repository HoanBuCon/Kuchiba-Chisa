import { useState } from 'react';
import { X } from 'lucide-react';
import { LAST_METHOD_HINT, loginMethods, UNVERIFIED_EMAIL_NOTICE } from './auth.js';
import { ProviderMark } from './ProviderIcons.jsx';

// Lists every way to sign in with its state; link/unlink live here and nowhere else.
export function LoginMethodsModal({ open, account, capabilities, onClose, onLink, onUnlink, onChangePassword }) {
  const [confirming, setConfirming] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  if (!open || !account) return null;
  const { providers, password } = loginMethods(account, capabilities);

  // Errors stay inside the dialog, where the person is looking.
  const startLink = async (id) => {
    setError('');
    try {
      await onLink(id);
    } catch (err) {
      setError(err?.message || 'Không thể bắt đầu liên kết.');
    }
  };

  const confirmUnlink = async (id) => {
    setBusy(true);
    setError('');
    try {
      await onUnlink(id);
    } catch (err) {
      setError(err?.message || 'Không thể huỷ liên kết.');
    } finally {
      setBusy(false);
      setConfirming(null);
    }
  };

  return (
    <div className="auth-backdrop" role="dialog" aria-modal="true" aria-label="Phương thức đăng nhập">
      <div className="auth-modal">
        <div className="auth-header">
          <span>Phương thức đăng nhập</span>
          <button type="button" className="drawer-close-btn" onClick={onClose} aria-label="Đóng">
            <X size={16} />
          </button>
        </div>
        {account.email_verified === false && <div className="auth-warning">{UNVERIFIED_EMAIL_NOTICE}</div>}
        {error && <div className="auth-error" role="alert">{error}</div>}
        <ul className="method-list">
          {providers.map((method) => {
            const asking = confirming === method.id;
            return (
              <li key={method.id} className="method-row">
                <span className="method-name"><ProviderMark id={method.id} size={16} />{method.label}</span>
                <span className="method-state">{method.linked ? 'Đã liên kết' : 'Chưa liên kết'}</span>
                {!method.linked && (
                  <button
                    type="button"
                    className="method-action"
                    disabled={!method.canLink}
                    title={method.canLink ? `Liên kết ${method.label}` : `${method.label} chưa được bật trên máy chủ`}
                    onClick={() => startLink(method.id)}
                  >
                    Liên kết
                  </button>
                )}
                {method.linked && !asking && (
                  <button
                    type="button"
                    className="method-action danger"
                    disabled={!method.canUnlink}
                    title={method.canUnlink ? `Huỷ liên kết ${method.label}` : LAST_METHOD_HINT}
                    onClick={() => setConfirming(method.id)}
                  >
                    Huỷ liên kết
                  </button>
                )}
                {asking && (
                  <div className="method-confirm" role="alertdialog" aria-label={`Huỷ liên kết ${method.label}`}>
                    <span>Huỷ liên kết {method.label}? Senpai sẽ không đăng nhập bằng {method.label} được nữa.</span>
                    <button type="button" className="method-action danger" disabled={busy} onClick={() => confirmUnlink(method.id)}>
                      {busy ? 'Đang xử lý…' : 'Huỷ liên kết'}
                    </button>
                    <button type="button" className="method-action" disabled={busy} onClick={() => setConfirming(null)} autoFocus>
                      Giữ lại
                    </button>
                  </div>
                )}
                {method.linked && !method.canUnlink && !asking && (
                  <span className="method-note">{LAST_METHOD_HINT}</span>
                )}
              </li>
            );
          })}
          <li className="method-row">
            <span className="method-name">Mật khẩu</span>
            <span className="method-state">{password.linked ? 'Đã đặt' : 'Chưa đặt'}</span>
            {password.linked && (
              <button type="button" className="method-action" onClick={onChangePassword}>
                Đổi mật khẩu
              </button>
            )}
          </li>
        </ul>
      </div>
    </div>
  );
}

// IAM-008: the default and the autofocused choice are "no"; nothing moves without a click on yes.
export function GuestTransferPrompt({ open, busy, onAccept, onDecline }) {
  if (!open) return null;
  return (
    <div className="auth-backdrop" role="dialog" aria-modal="true" aria-label="Chuyển cuộc trò chuyện vãng lai">
      <div className="auth-modal">
        <div className="auth-header"><span>Chuyển cuộc trò chuyện?</span></div>
        <div className="auth-info">
          Senpai đang có cuộc trò chuyện ở phiên vãng lai. Senpai có muốn chuyển nó vào tài khoản không?
          Nếu không, cuộc trò chuyện đó sẽ ở lại phiên vãng lai và tự bị xoá sau thời gian lưu giữ.
        </div>
        <button type="button" className="new-chat-btn auth-submit" onClick={onDecline} disabled={busy} autoFocus>
          Không, giữ nguyên
        </button>
        <button type="button" className="auth-switch" onClick={onAccept} disabled={busy}>
          {busy ? 'Đang chuyển…' : 'Chuyển vào tài khoản'}
        </button>
      </div>
    </div>
  );
}
