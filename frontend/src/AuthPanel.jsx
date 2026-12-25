import { useState } from 'react';
import { KeyRound, LogIn, LogOut, User, X, ShieldCheck, Brain, TriangleAlert } from 'lucide-react';
import {
  accountDisplayName,
  canResendVerification,
  loginProviders,
  needsEmailVerification,
  UNVERIFIED_EMAIL_NOTICE,
} from './auth.js';
import { ProviderMark } from './ProviderIcons.jsx';
import { TurnstileWidget } from './TurnstileWidget.jsx';

const HUMAN_CHECK_MODES = ['login', 'register', 'forgot', 'resend'];

// Minimal account UI: sidebar status + one modal for every account flow.
export function AccountStatus({ session, capabilities, onOpen, onLogout, onMethods, onChangePassword, onMemory, onResendVerification }) {
  const account = session?.kind === 'account' ? session.account : null;
  if (!account) {
    return (
      <>
        <button className="sidebar-item" onClick={onOpen} title="Đăng nhập để giữ ký ức trên mọi thiết bị">
          <LogIn size={14} />
          Đăng nhập / Đăng ký
        </button>
        <span className="auth-hint">Đăng nhập để Chisa ghi nhớ lâu dài.</span>
      </>
    );
  }
  return (
    <div className="account-status">
      <div className="account-identity" title={account.email || ''}>
        <User size={14} />
        <span className="account-email">{accountDisplayName(account)}</span>
      </div>
      {needsEmailVerification(account) && (
        <div className="auth-warning" role="status">
          <TriangleAlert size={13} />
          <span>{UNVERIFIED_EMAIL_NOTICE}</span>
          {canResendVerification(account, capabilities) && (
            <button type="button" className="auth-switch" onClick={() => onResendVerification(account.email)}>
              Gửi lại email xác minh
            </button>
          )}
        </div>
      )}
      <button className="sidebar-item" onClick={onMethods}>
        <ShieldCheck size={14} />
        Phương thức đăng nhập
      </button>
      <button className="sidebar-item" onClick={onMemory}>
        <Brain size={14} />
        Trí nhớ dài hạn
      </button>
      {account.has_password && (
        <button className="sidebar-item" onClick={onChangePassword}>
          <KeyRound size={14} />
          Đổi mật khẩu
        </button>
      )}
      <button className="sidebar-item" onClick={onLogout}>
        <LogOut size={14} />
        Đăng xuất
      </button>
    </div>
  );
}

// Brand-compliant buttons: Google's neutral light style, Discord's blurple.
function ProviderButtons({ providers, onOAuth, disabled }) {
  return providers.map((provider) => {
    return (
      <button
        key={provider.id}
        type="button"
        className={`auth-provider auth-provider-${provider.id}`}
        onClick={() => onOAuth(provider.id)}
        disabled={disabled}
        aria-label={`Tiếp tục với ${provider.label}`}
      >
        <ProviderMark id={provider.id} size={18} />
        <span>Tiếp tục với {provider.label}</span>
      </button>
    );
  });
}

const TITLES = {
  login: 'Đăng nhập',
  register: 'Tạo tài khoản',
  forgot: 'Quên mật khẩu',
  resend: 'Gửi lại email xác minh',
  reset: 'Đặt mật khẩu mới',
  change: 'Đổi mật khẩu',
};

const SUBMIT_LABELS = {
  login: 'Đăng nhập',
  register: 'Đăng ký',
  forgot: 'Gửi liên kết',
  resend: 'Gửi lại',
  reset: 'Lưu mật khẩu',
  change: 'Đổi mật khẩu',
};

export function AuthModal({ open, mode, onModeChange, capabilities, onClose, handlers, onOAuth }) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [error, setError] = useState('');
  const [info, setInfo] = useState('');
  const [unverified, setUnverified] = useState(false);
  const [busy, setBusy] = useState(false);
  const [humanToken, setHumanToken] = useState('');
  const [humanResetKey, setHumanResetKey] = useState(0);

  if (!open) return null;

  const canRegister = capabilities?.password_registration;
  const needsEmail = ['login', 'register', 'forgot', 'resend'].includes(mode);
  const needsPassword = ['login', 'register', 'change'].includes(mode);
  const needsNewPassword = ['reset', 'change'].includes(mode);
  const siteKey = capabilities?.turnstile_site_key;
  const needsHumanCheck = Boolean(siteKey) && HUMAN_CHECK_MODES.includes(mode);
  const providers = ['login', 'register'].includes(mode) ? loginProviders(capabilities) : [];

  const switchMode = (next) => {
    setError('');
    setInfo('');
    setUnverified(false);
    setPassword('');
    setNewPassword('');
    onModeChange(next);
  };

  const submit = async (event) => {
    event.preventDefault();
    setError('');
    setInfo('');
    setUnverified(false);
    setBusy(true);
    try {
      let message = null;
      if (mode === 'login') message = await handlers.login(email, password, humanToken);
      else if (mode === 'register') message = await handlers.register(email, password, humanToken);
      else if (mode === 'forgot') message = await handlers.forgot(email, humanToken);
      else if (mode === 'resend') message = await handlers.resend(email, humanToken);
      else if (mode === 'reset') message = await handlers.reset(newPassword);
      else if (mode === 'change') message = await handlers.change(password, newPassword);
      setPassword('');
      setNewPassword('');
      if (message) setInfo(message);
    } catch (err) {
      if (mode === 'login' && err?.status === 403 && !err.humanCheck) setUnverified(true);
      setError(err?.message || 'Không thể xử lý yêu cầu.');
    } finally {
      if (needsHumanCheck) setHumanResetKey((key) => key + 1);
      setBusy(false);
    }
  };

  return (
    <div className="auth-backdrop" role="dialog" aria-modal="true" aria-label="Tài khoản Chisa">
      <form className="auth-modal" onSubmit={submit}>
        <div className="auth-header">
          <span>{TITLES[mode]}</span>
          <button type="button" className="drawer-close-btn" onClick={onClose} aria-label="Đóng">
            <X size={16} />
          </button>
        </div>
        {providers.length > 0 && (
          <>
            <ProviderButtons providers={providers} onOAuth={onOAuth} disabled={busy} />
            <div className="auth-divider" role="separator"><span>hoặc</span></div>
          </>
        )}
        {needsEmail && (
          <label className="auth-label">
            Email
            <input
              className="auth-input"
              type="email"
              autoComplete="email"
              required
              maxLength={254}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </label>
        )}
        {needsPassword && (
          <label className="auth-label">
            {mode === 'change' ? 'Mật khẩu hiện tại' : 'Mật khẩu'}
            <input
              className="auth-input"
              type="password"
              autoComplete={mode === 'register' ? 'new-password' : 'current-password'}
              required
              minLength={mode === 'register' ? 10 : 1}
              maxLength={72}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
        )}
        {needsNewPassword && (
          <label className="auth-label">
            Mật khẩu mới
            <input
              className="auth-input"
              type="password"
              autoComplete="new-password"
              required
              minLength={10}
              maxLength={72}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
            />
          </label>
        )}
        {(mode === 'register' || needsNewPassword) && <div className="auth-hint">Tối thiểu 10 ký tự.</div>}
        {needsHumanCheck && (
          <TurnstileWidget siteKey={siteKey} resetKey={humanResetKey} onToken={setHumanToken} />
        )}
        {error && <div className="auth-error">{error}</div>}
        {info && <div className="auth-info">{info}</div>}
        {unverified && canRegister && (
          <button type="button" className="auth-switch" onClick={() => switchMode('resend')}>
            Gửi lại email xác minh
          </button>
        )}
        <button className="new-chat-btn auth-submit" type="submit" disabled={busy || (needsHumanCheck && !humanToken)}>
          {busy ? 'Đang xử lý…' : SUBMIT_LABELS[mode]}
        </button>
        {mode === 'login' && canRegister && (
          <>
            <button type="button" className="auth-switch" onClick={() => switchMode('register')}>
              Chưa có tài khoản? Đăng ký
            </button>
            <button type="button" className="auth-switch" onClick={() => switchMode('forgot')}>
              Quên mật khẩu?
            </button>
          </>
        )}
        {['register', 'forgot', 'resend', 'reset'].includes(mode) && (
          <button type="button" className="auth-switch" onClick={() => switchMode('login')}>
            Quay lại đăng nhập
          </button>
        )}
        {mode === 'login' && (
          <div className="auth-hint">
            Khi đăng nhập, Chisa dùng ký ức của tài khoản. Nếu Senpai đang có cuộc trò chuyện ở phiên
            vãng lai, Chisa sẽ hỏi trước khi chuyển nó sang tài khoản (mặc định là không chuyển).{' '}
            <a href="/privacy.html" target="_blank" rel="noopener noreferrer">
              Thông báo quyền riêng tư
            </a>
          </div>
        )}
      </form>
    </div>
  );
}
