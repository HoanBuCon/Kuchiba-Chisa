import { useState, useRef, useEffect } from 'react';
import axios from 'axios';
import { Send, MessageSquare, Trash2, Zap, Heart, Smile, Frown, Shield, Plus, X, Sparkles, Search, Coffee } from 'lucide-react';
import ReactMarkdown from 'react-markdown';
import { AccountStatus, AuthModal } from './AuthPanel.jsx';
import { GuestTransferPrompt, LoginMethodsModal } from './AccountPanels.jsx';
import { MemorySettings } from './MemorySettings.jsx';
import { CHAT_HUMAN_CHECK_MESSAGE, obtainTurnstileToken } from './turnstile.js';
import { AnswerBody } from './chat/AnswerBody.jsx';
import { StepTimeline } from './chat/StepTimeline.jsx';
import { EMPTY_TIMELINE, timelineReducer } from './chat/steps.js';
import {
  entityImage,
  isChatV2Enabled,
  needsGuestHumanCheck,
  newTurnBody,
  streamTurn,
  threadApi,
  threadTitle,
  toConversations,
  turnNotice,
  turnsToMessages,
} from './chatV2.js';
import {
  bootstrapSession,
  changePassword,
  consumeAuthFragment,
  consumeOAuthRedirect,
  ensureFreshSession,
  fetchCapabilities,
  forgotPassword,
  forgetGuestToken,
  guestTransferMessage,
  login,
  logout,
  markGuestOffer,
  readGuestToken,
  register,
  resendVerification,
  resetPassword,
  startOAuth,
  takeGuestOffer,
  transferGuestThreads,
  unlinkIdentity,
  verifyEmail,
} from './auth.js';

// ── Persistent Device UUID ──────────────────────────────────────────
const getDeviceId = () => {
  let id = localStorage.getItem('chisa_device_uuid_v4');
  if (!id) {
    id = 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, c => {
      const r = Math.random() * 16 | 0;
      return (c === 'x' ? r : (r & 0x3 | 0x8)).toString(16);
    });
    localStorage.setItem('chisa_device_uuid_v4', id);
  }
  return id;
};

// ── Local Storage Conversation Threads Helper ────────────────────────────
const getStoredConversations = () => {
  try {
    const stored = localStorage.getItem('chisa_conversations');
    if (stored) {
      const parsed = JSON.parse(stored);
      if (Array.isArray(parsed) && parsed.length > 0) return parsed;
    }
  } catch (e) {
    console.error("Failed to read conversations from localStorage:", e);
  }
  const defaultId = getDeviceId();
  const initial = [{ id: defaultId, title: 'Cuộc trò chuyện 1', createdAt: Date.now() }];
  localStorage.setItem('chisa_conversations', JSON.stringify(initial));
  return initial;
};

const saveConversations = (convs) => {
  try {
    localStorage.setItem('chisa_conversations', JSON.stringify(convs));
  } catch (e) {
    console.error("Failed to save conversations to localStorage:", e);
  }
};

const BASE = import.meta.env.VITE_API_BASE_URL ?? '/api/v1';
const CHAT_V2 = isChatV2Enabled(import.meta.env.VITE_CHAT_V2);
const V2_BASE = import.meta.env.VITE_API_V2_BASE_URL ?? '/api/v2';
const UNTITLED_THREAD = 'Cuộc trò chuyện mới';
const GREETING = { role: 'chisa', content: 'Chào Senpai~ Em là Chisa đây ♡  Hôm nay Senpai có gì muốn tâm sự với em không?' };

// ── SSE Chat Streaming Handler ───────────────────────────────────────────
async function streamChatResponse(payload, accessToken, { onLoopThinkingStart, onToken } = {}) {
  const response = await fetch(`${BASE}/chat/stream`, {
    method: 'POST',
    headers: {
      'content-type': 'application/json',
      accept: 'text/event-stream',
      authorization: `Bearer ${accessToken}`,
    },
    body: JSON.stringify(payload),
  });

  if (!response.ok || !response.body) {
    const errorText = await response.text().catch(() => '');
    throw new Error(errorText || `HTTP ${response.status}`);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let finalPayload = null;

  const parseChunk = (chunk) => {
    const lines = chunk.split(/\r?\n/);
    let eventName = 'message';
    const dataLines = [];

    for (const line of lines) {
      if (line.startsWith('event:')) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).trimStart());
      }
    }

    const dataText = dataLines.join('\n');
    const data = dataText ? JSON.parse(dataText) : {};
    return { eventName, data };
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });

    let boundaryIndex = buffer.indexOf('\n\n');
    while (boundaryIndex !== -1) {
      const rawChunk = buffer.slice(0, boundaryIndex).trim();
      buffer = buffer.slice(boundaryIndex + 2);
      boundaryIndex = buffer.indexOf('\n\n');

      if (!rawChunk) continue;

      const { eventName, data } = parseChunk(rawChunk);
      if (eventName === 'loop_thinking_started' && typeof onLoopThinkingStart === 'function') {
        onLoopThinkingStart(data);
      }
      if (eventName === 'token' && typeof onToken === 'function') {
        onToken(data?.token || '');
      }
      if (eventName === 'done') {
        finalPayload = data;
      }
      if (eventName === 'error') {
        throw new Error(data?.message || 'Không thể tạo phản hồi');
      }
    }
  }

  if (!finalPayload) {
    throw new Error('Stream kết thúc mà không có phản hồi cuối cùng');
  }

  return finalPayload;
}

// ── Emotion Status Summary Helper (21 Plutchik Dyads & Nuances) ──────────
function getEmotionStatusSummary(emotions = {}) {
  const trust = Number(emotions.trust || 0);
  const attachment = Number(emotions.attachment || 0);
  const shyness = Number(emotions.shyness || 0);
  const curiosity = Number(emotions.curiosity !== undefined ? emotions.curiosity : 0.10);
  const comfort = Number(emotions.comfort !== undefined ? emotions.comfort : 0.50);
  const joy = Number(emotions.joy !== undefined ? emotions.joy : 0.15);
  const sadness = Number(emotions.sadness !== undefined ? emotions.sadness : 0.00);
  const irritation = Number(emotions.irritation !== undefined ? emotions.irritation : 0.00);

  // 1. Plutchik Emotional Dyads (Giao thoa cảm xúc phức hợp)
  if (shyness >= 0.80 && attachment >= 0.65 && irritation < 0.25 && sadness < 0.35) {
    return '💖 Chisa đang ngượng ngùng cực điểm, vỏ bọc Kuudere tan chảy hoàn toàn trước Senpai ~';
  }
  if (sadness >= 0.45 && trust >= 0.70 && irritation < 0.25) {
    return '🥺 Chisa đang xúc động, cảm thấy an toàn tuyệt đối để tựa vào vai Senpai tâm sự điều sâu kín.';
  }
  if (irritation >= 0.40 && irritation < 0.70 && trust >= 0.60 && attachment >= 0.20) {
    return '😤 Chisa đang phồng má dỗi yêu, giả vờ quay mặt đi nhưng vẫn ngầm đợi Senpai dỗ dành ~';
  }
  if (joy >= 0.55 && shyness >= 0.55 && irritation < 0.20 && sadness < 0.30 && trust >= 0.40) {
    return '😳 Chisa vừa ngập tràn hạnh phúc vừa ngượng chín mặt che má cười khúc khích ~';
  }
  if (comfort >= 0.70 && curiosity >= 0.60 && irritation < 0.20 && sadness < 0.30) {
    return '✨ Chisa đang say sưa cùng Senpai khám phá cấu trúc thế giới trong sự bình yên thanh thản.';
  }

  // 2. Quan Hệ Bền Vững Đỉnh Cao (Tier A5 / T5)
  if (attachment >= 0.88 && trust >= 0.90 && irritation < 0.25 && sadness < 0.35) {
    return '💍 Chisa xem Senpai là lý do tồn tại duy nhất, gắn kết trọn đời không thể tách rời.';
  }

  // 3. Trạng thái Tiêu cực & Cảnh báo phòng thủ (Chặn triệt để - Không để lọt nhãn chill khi nổi giận)
  if (irritation >= 0.70) {
    if (trust < 0.50) {
      return '💢 Chisa đang cực kỳ tức giận và lạnh lùng dựng rào chắn phòng thủ nghiêm ngặt.';
    }
    return '💢 Chisa đang rất khó chịu và bức xúc trước lời nói/hành vi của Senpai.';
  }
  if (irritation >= 0.40) {
    if (trust >= 0.50 && (attachment >= 0.05 || joy >= 0.30)) {
      return '😤 Chisa đang giận dỗi ra mặt, cảm thấy bực bội và chưa muốn nói chuyện.';
    }
    return '😾 Chisa cảm thấy rất khó chịu trước thái độ hoặc lời trêu chọc của đối phương.';
  }
  if (irritation >= 0.20) {
    if (trust >= 0.40) {
      return '😤 Chisa có chút phụng phịu dỗi nhẹ, đang muốn Senpai quan tâm nhiều hơn ~';
    }
    return '😾 Chisa cảm thấy hơi khó chịu và không hài lòng.';
  }
  if (trust < 0.35) {
    return '✋ Chisa đang giữ khoảng cách nghiêm nghị, đề phòng và chưa tin tưởng.';
  }
  if (sadness >= 0.70) {
    return '🌧️ Chisa đang cảm thấy đau lòng và chìm trong nỗi buồn sâu sắc.';
  }
  if (sadness >= 0.40) {
    return '🥺 Chisa đang bâng khuâng, có chút u buồn man mác trong lòng.';
  }
  if (comfort < 0.30) {
    return '⚡ Chisa đang cảm thấy căng thẳng và bất an trước bối cảnh xung quanh.';
  }

  // 4. Trạng thái Tích cực & Nâng cao
  if (joy >= 0.60 && shyness >= 0.25) {
    return '🥰 Chisa đang ngập tràn niềm vui, đôi má hơi ửng hồng hạnh phúc bên Senpai ~';
  }
  if (joy >= 0.50) {
    return '😊 Chisa đang có tâm trạng rất vui vẻ, thoải mái và dễ chịu.';
  }
  if (shyness >= 0.55) {
    return '🙈 Chisa đang bối rối, hai má ửng hồng thẹn thùng trước lời nói của Senpai ~';
  }
  if (curiosity >= 0.85) {
    return '💡 Chisa đang phấn khích tột độ, ánh mắt sáng lấp lánh say mê giải mã cùng Senpai!';
  }
  if (curiosity >= 0.60) {
    return '🔎 Chisa đang rất hào hứng và say mê muốn cùng Senpai tìm hiểu sâu hơn.';
  }
  if (comfort >= 0.85) {
    return '🕊️ Chisa cảm nhận sự bình yên tuyệt đối, coi Senpai là bến đỗ an toàn nhất thế gian.';
  }
  if (comfort >= 0.60) {
    return '🍵 Chisa đang cảm nhận được sự ấm áp, bình yên và thư thái trọn vẹn bên Senpai.';
  }

  // 5. Mặc định (Baseline Kuudere)
  return '🍃 Chisa ở trạng thái Kuudere điềm tĩnh, ấm áp ngầm và quan tâm Senpai tinh tế.';
}

// ── Message Component ───────────────────────────────────────────────────
// Fixed aspect-ratio box reserves the space, so a late-loading picture never shifts the chat.
function MessageImage({ image }) {
  const view = entityImage(image, V2_BASE);
  if (!view) return null;
  return (
    <figure className="chisa-msg-image">
      <a href={view.originalHref} target="_blank" rel="noopener noreferrer" title="Xem ảnh gốc">
        <img src={view.src} alt={image.alt || 'Ảnh minh hoạ trong câu trả lời của Chisa'} loading="lazy" decoding="async" />
      </a>
      <figcaption>
        {view.attribution}
        {view.sourceHref && (
          <>
            {' '}
            <a href={view.sourceHref} target="_blank" rel="noopener noreferrer">Trang nguồn</a>
          </>
        )}
      </figcaption>
    </figure>
  );
}

function Message({ msg }) {
  if (msg.role === 'system') {
    return (
      <div className="msg-row">
        <div className="msg-system" role="status">{msg.content}</div>
      </div>
    );
  }
  if (msg.role === 'user') {
    if (msg.content === '/clear') {
      return (
        <div className="msg-row">
          <div className="msg-command">
            <span className="msg-command-badge">/clear</span>
          </div>
        </div>
      );
    }
    return (
      <div className="msg-row">
        <div className="msg-user">
          <div className="msg-user-bubble">{msg.content}</div>
        </div>
      </div>
    );
  }
  return (
    <div className="msg-row">
      <div className="msg-chisa">
        <img src="/dance_chisa.gif" className="chisa-avatar-img" alt="Chisa" />
        <div className="chisa-bubble">
          <AnswerBody msg={msg} apiBase={V2_BASE}>
            {msg.caption && (
              <div className="chisa-msg-caption">
                <span>{msg.caption}</span>
              </div>
            )}
            <MessageImage image={msg.image} />
          </AnswerBody>
        </div>
      </div>
    </div>
  );
}

// ── Emotion Panel Component ──────────────────────────────────────────────
function EmotionPanel({ emotions, caption }) {
  const bars = [
    { label: 'Tin tưởng', key: 'trust', icon: <Shield size={12} />, color: '#ffeb3b' },
    { label: 'Gắn bó', key: 'attachment', icon: <Heart size={12} />, color: '#e91e63' },
    { label: 'Ngại ngùng', key: 'shyness', icon: <Sparkles size={12} />, color: '#ba68c8' },
    { label: 'Hiếu kỳ', key: 'curiosity', icon: <Search size={12} />, color: '#00bcd4' },
    { label: 'Bình yên', key: 'comfort', icon: <Coffee size={12} />, color: '#26a69a' },
    { label: 'Vui vẻ', key: 'joy', icon: <Smile size={12} />, color: '#4caf50' },
    { label: 'Buồn bã', key: 'sadness', icon: <Frown size={12} />, color: '#2196f3' },
    { label: 'Khó chịu', key: 'irritation', icon: <Zap size={12} />, color: '#f44336' },
  ];

  const currentCaption = caption || getEmotionStatusSummary(emotions);

  return (
    <div className="emotion-panel">
      {/* Dynamic Mood Card */}
      <div className="emotion-mood-card">
        <div className="emotion-mood-header">
          <Sparkles size={13} className="emotion-mood-icon" />
          <span>Tâm trạng hiện tại</span>
        </div>
        <div className="emotion-mood-desc">
          {currentCaption}
        </div>
      </div>

      <div className="sidebar-section-label" style={{ padding: '8px 0 0 0' }}>Chỉ số cảm xúc 8 chiều</div>
      <div className="emotion-list">
        {bars.map(b => {
          const val = emotions?.[b.key] || 0;
          return (
            <div className="emotion-item" key={b.key}>
              <div className="emotion-header">
                <span className="emotion-label" style={{ color: b.color }}>
                  {b.icon} {b.label}
                </span>
                <span className="emotion-value" style={{ color: b.color }}>
                  {Math.round(val * 100)}%
                </span>
              </div>
              <div className="emotion-bar-bg">
                <div 
                  className="emotion-bar-fg" 
                  style={{ 
                    width: `${val * 100}%`, 
                    background: b.color,
                    color: b.color 
                  }} 
                />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ── Sidebar Component (Conversation Management: Add & Delete Threads) ───
function Sidebar({ 
  conversations, 
  activeSessionId, 
  onSelectSession, 
  onCreateSession, 
  onDeleteSession, 
  onClearMemory,
  accountPanel,
}) {
  return (
    <aside className="sidebar">
      <div className="sidebar-logo">
        <div className="logo-icon">
          <img src="/dance_chisa.gif" alt="Chisa" style={{ width: '100%', height: '100%', objectFit: 'cover', borderRadius: '8px' }} />
        </div>
        <span className="logo-text">CHISA<span className="logo-dot">.</span>AI</span>
      </div>

      <button className="new-chat-btn" onClick={onCreateSession} title="Tạo cuộc trò chuyện mới">
        <Plus size={16} />
        <span>Cuộc trò chuyện mới</span>
      </button>

      <span className="sidebar-section-label">Đoạn hội thoại ({conversations.length})</span>

      <div className="conv-list">
        {conversations.map(conv => {
          const isActive = conv.id === activeSessionId;
          return (
            <div 
              key={conv.id} 
              className={`conv-item ${isActive ? 'active' : ''}`}
              onClick={() => onSelectSession(conv.id)}
            >
              <div className="conv-item-left">
                <MessageSquare size={14} className="conv-icon" />
                <span className="conv-title">{conv.title}</span>
              </div>
              <button 
                className="conv-delete-btn" 
                onClick={(e) => onDeleteSession(e, conv.id)}
                title="Xóa đoạn hội thoại"
              >
                <Trash2 size={13} />
              </button>
            </div>
          );
        })}
      </div>

      <div className="sidebar-spacer" />

      <div className="sidebar-footer">
        {accountPanel}
        <button
          className="sidebar-item"
          onClick={onClearMemory}
          title="Xóa toàn bộ ký ức của hội thoại hiện tại"
          style={{ color: '#c62828' }}
        >
          <Trash2 size={14} />
          Xóa ký ức hội thoại
        </button>
        <div className="status-badge">
          <div className="status-dot" />
          <span>Backend kết nối</span>
        </div>
      </div>
    </aside>
  );
}

// ── Main App ─────────────────────────────────────────────────────────────
export default function App() {
  const [conversations, setConversations]   = useState(CHAT_V2 ? [] : getStoredConversations);
  const [activeSessionId, setActiveSessionId] = useState(() => (CHAT_V2 ? null : conversations[0]?.id || getDeviceId()));
  const selectedThreadRef = useRef(null);
  const [messages, setMessages]             = useState([]);
  const [input, setInput]                   = useState('');
  const [isLoading, setIsLoading]           = useState(false);
  const [isThinkingMode, setIsThinkingMode] = useState(false);
  const [streamedText, setStreamedText]     = useState('');
  const [liveTimeline, setLiveTimeline]     = useState(EMPTY_TIMELINE);
  const timelineRef = useRef(EMPTY_TIMELINE);
  const turnStartedAtRef = useRef(0);

  // The ref keeps the final timeline readable after the stream ends, past stale closures.
  const dispatchTimeline = (action) => {
    timelineRef.current = timelineReducer(timelineRef.current, action);
    setLiveTimeline(timelineRef.current);
  };
  const [emotions, setEmotions]             = useState({ joy: 0.5, sadness: 0.0, trust: 0.5, irritation: 0.0, attachment: 0.0 });
  const [emotionCaption, setEmotionCaption] = useState('');
  const [isHistoryLoading, setIsHistoryLoading] = useState(true);
  const [isEmotionOpen, setIsEmotionOpen]   = useState(false);
  const [webSession, setWebSession]         = useState(null);
  const [authCapabilities, setAuthCapabilities] = useState({ password: true, password_registration: false, google: false, discord: false });
  const [isAuthOpen, setIsAuthOpen]         = useState(false);
  const [isMemoryOpen, setIsMemoryOpen]     = useState(false);
  const [authMode, setAuthMode]             = useState('login');
  const [resetToken, setResetToken]         = useState(null);
  const [authNotice, setAuthNotice]         = useState(null);
  const [isMethodsOpen, setIsMethodsOpen]   = useState(false);
  const [isGuestOfferOpen, setIsGuestOfferOpen] = useState(false);
  const [isGuestTransferring, setIsGuestTransferring] = useState(false);
  const sessionRef = useRef(null);
  const pendingGuestOfferRef = useRef(false);

  const messagesEndRef = useRef(null);
  const textareaRef    = useRef(null);

  const scrollToBottom = () =>
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });

  const applySession = (session) => {
    sessionRef.current = session;
    setWebSession(session);
  };

  // Always use a fresh, server-issued session for API calls. An expired account
  // session degrades to anonymous and tells the user to sign in again.
  const ensureSession = async () => {
    const current = sessionRef.current;
    const fresh = await ensureFreshSession(current);
    if (fresh !== current) {
      applySession(fresh);
      if (fresh.expired) {
        setAuthNotice({ type: 'error', text: 'Phiên đăng nhập đã hết hạn, vui lòng đăng nhập lại.' });
      }
    }
    return fresh;
  };

  useEffect(() => {
    let active = true;
    const notice = consumeOAuthRedirect();
    if (notice) setAuthNotice(notice);
    // The flag is always cleared; the question waits for the account session it needs.
    if (takeGuestOffer() && notice?.type === 'success') pendingGuestOfferRef.current = true;
    const fragment = consumeAuthFragment();
    if (fragment?.action === 'verify-email') {
      verifyEmail(fragment.token)
        .then(() => {
          if (!active) return;
          setAuthNotice({ type: 'success', text: 'Email đã được xác minh. Hãy đăng nhập.' });
          setAuthMode('login');
          setIsAuthOpen(true);
        })
        .catch(err => { if (active) setAuthNotice({ type: 'error', text: err?.message || 'Liên kết không hợp lệ hoặc đã hết hạn.' }); });
    } else if (fragment?.action === 'reset-password') {
      setResetToken(fragment.token);
      setAuthMode('reset');
      setIsAuthOpen(true);
    }
    fetchCapabilities().then(caps => { if (active) setAuthCapabilities(caps); });
    bootstrapSession()
      .then(session => {
        if (!active) return;
        applySession(session);
        if (pendingGuestOfferRef.current && session?.kind === 'account') setIsGuestOfferOpen(true);
        pendingGuestOfferRef.current = false;
      })
      .catch(console.error);
    return () => { active = false; };
  }, []);

  const openAuth = (mode = 'login') => {
    setAuthMode(mode);
    setIsAuthOpen(true);
  };

  // Each handler resolves to an inline message for the modal, or closes it.
  const authHandlers = {
    login: async (email, password, humanToken) => {
      const offerGuestThread = hasGuestThread();
      applySession(await login(email, password, humanToken));
      if (offerGuestThread) setIsGuestOfferOpen(true);
      setIsAuthOpen(false);
      setAuthNotice({ type: 'success', text: 'Đăng nhập thành công.' });
      return null;
    },
    register: async (email, password, humanToken) => {
      await register(email, password, humanToken);
      return 'Nếu email hợp lệ, Chisa đã gửi thư cho bạn. Hãy mở liên kết trong thư để tiếp tục.';
    },
    resend: async (email, humanToken) => {
      await resendVerification(email, humanToken);
      return 'Nếu tài khoản đang chờ xác minh, email mới đã được gửi (tối đa vài lần mỗi ngày).';
    },
    forgot: async (email, humanToken) => {
      await forgotPassword(email, humanToken);
      return 'Nếu email có tài khoản, Chisa đã gửi liên kết đặt lại mật khẩu (hiệu lực 30 phút).';
    },
    reset: async (newPassword) => {
      await resetPassword(resetToken, newPassword);
      setResetToken(null);
      applySession(await logout());
      setAuthMode('login');
      return 'Đã đặt mật khẩu mới và đăng xuất mọi thiết bị. Hãy đăng nhập lại.';
    },
    change: async (currentPassword, newPassword) => {
      const session = await ensureSession();
      applySession(await changePassword(session.access_token, currentPassword, newPassword));
      setIsAuthOpen(false);
      setAuthNotice({ type: 'success', text: 'Đã đổi mật khẩu. Các thiết bị khác đã bị đăng xuất.' });
      return null;
    },
  };

  // IAM-008: only an anonymous session with a v2 thread has something to hand over.
  const hasGuestThread = () =>
    CHAT_V2 && sessionRef.current?.kind === 'anonymous' && conversations.length > 0 && Boolean(readGuestToken());

  const handleGuestTransfer = async () => {
    setIsGuestTransferring(true);
    try {
      const session = await ensureSession();
      const moved = await transferGuestThreads(session.access_token, readGuestToken());
      forgetGuestToken();
      setAuthNotice({ type: 'success', text: guestTransferMessage(moved) });
      if (moved > 0) await loadThreads(session.access_token);
    } catch (err) {
      setAuthNotice({ type: 'error', text: err?.message || 'Không thể chuyển cuộc trò chuyện.' });
    } finally {
      setIsGuestTransferring(false);
      setIsGuestOfferOpen(false);
    }
  };

  const handleResendVerification = async (email) => {
    try {
      const siteKey = authCapabilities.turnstile_site_key;
      await resendVerification(email, siteKey ? await obtainTurnstileToken(siteKey) : undefined);
      setAuthNotice({ type: 'success', text: 'Nếu tài khoản đang chờ xác minh, email mới đã được gửi.' });
    } catch (err) {
      setAuthNotice({ type: 'error', text: err?.message || 'Không thể gửi lại email xác minh.' });
    }
  };

  const handleLogout = async () => {
    applySession(await logout());
    setAuthNotice({ type: 'success', text: 'Đã đăng xuất.' });
  };

  const startProviderSignIn = async (provider, intent) => {
    const session = intent === 'link' ? await ensureSession() : null;
    if (intent === 'login' && hasGuestThread()) markGuestOffer();
    await startOAuth(provider, intent, session?.access_token);
  };

  const handleOAuth = async (provider, intent = 'login') => {
    try {
      await startProviderSignIn(provider, intent);
    } catch (err) {
      setAuthNotice({ type: 'error', text: err?.message || 'Không thể bắt đầu đăng nhập.' });
    }
  };

  // Rejects with a Vietnamese message; the methods dialog shows it next to the row.
  const handleUnlink = async (provider) => {
    const session = await ensureSession();
    const account = await unlinkIdentity(session.access_token, provider);
    applySession({ ...sessionRef.current, account });
    setAuthNotice({ type: 'success', text: 'Đã huỷ liên kết.' });
  };

  // Backend memory belongs to the verified principal, never a local UI thread ID.
  // A slow read must not overwrite the thread the person has since opened.
  const showThread = async (id, accessToken) => {
    selectedThreadRef.current = id;
    const turns = id ? await threadApi(V2_BASE, accessToken).turns(id) : [];
    if (selectedThreadRef.current === id) setMessages(turnsToMessages(turns, GREETING));
  };

  const loadThreads = async (accessToken) => {
    const threads = await threadApi(V2_BASE, accessToken).list();
    const first = threads[0]?.id ?? null;
    setConversations(toConversations(threads, UNTITLED_THREAD));
    setActiveSessionId(first);
    await showThread(first, accessToken);
  };

  const subjectId = webSession?.subject_id;
  useEffect(() => {
    if (!subjectId) return undefined;
    let active = true;
    setIsHistoryLoading(true);
    (async () => {
    const session = await ensureSession();
    if (!active) return;
    const config = { headers: { authorization: `Bearer ${session.access_token}` } };
    
    // Fetch History
    const history = CHAT_V2
      ? loadThreads(session.access_token)
      : axios.get(`${BASE}/chat/history/${session.subject_id}?limit=50`, config)
        .then(res => {
          const hist = res.data?.history || [];
          setMessages(hist.length
            ? hist.map(m => ({ role: m.role === 'assistant' ? 'chisa' : m.role, content: m.content }))
            : [GREETING]
          );
        });
    history
      .catch(() => setMessages([GREETING]))
      .finally(() => setIsHistoryLoading(false));

    // Fetch Emotions
    axios.get(`${BASE}/chat/emotions/${session.subject_id}`, config)
      .then(res => {
        if (res.data) {
          setEmotions(res.data);
          if (res.data.caption) setEmotionCaption(res.data.caption);
        }
      })
      .catch(console.error);
    })().catch(console.error);
    return () => { active = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [subjectId]);

  useEffect(() => { scrollToBottom(); }, [messages, isLoading]);

  // Auto-grow textarea
  const handleInput = e => {
    setInput(e.target.value);
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
      textareaRef.current.style.height = `${Math.min(textareaRef.current.scrollHeight, 180)}px`;
    }
  };

  // Create a new conversation thread
  const handleCreateNewChat = () => {
    if (CHAT_V2) {
      if (isLoading) return;
      // The server creates the thread with its first turn, so an empty chat leaves no record.
      selectedThreadRef.current = null;
      setActiveSessionId(null);
      setMessages([GREETING]);
      return;
    }
    const newId = `chisa-conv-${Date.now()}-${Math.random().toString(36).substring(2, 7)}`;
    const newTitle = `Cuộc trò chuyện ${conversations.length + 1}`;
    const newConv = { id: newId, title: newTitle, createdAt: Date.now() };

    const updated = [newConv, ...conversations];
    setConversations(updated);
    saveConversations(updated);
    setActiveSessionId(newId);
    setEmotions({ joy: 0.5, sadness: 0.0, trust: 0.5, irritation: 0.0, attachment: 0.0 });
  };

  // Select a conversation thread
  const handleSelectSession = (id) => {
    if (id === activeSessionId || (CHAT_V2 && isLoading)) return;
    setActiveSessionId(id);
    if (!CHAT_V2) return;
    setIsHistoryLoading(true);
    ensureSession()
      .then(session => showThread(id, session.access_token))
      .catch(console.error)
      .finally(() => setIsHistoryLoading(false));
  };

  const removeThread = async (id) => {
    const session = await ensureSession();
    await threadApi(V2_BASE, session.access_token).remove(id);
    const remaining = conversations.filter(c => c.id !== id);
    setConversations(remaining);
    if (id !== activeSessionId) return;
    const next = remaining[0]?.id ?? null;
    setActiveSessionId(next);
    await showThread(next, session.access_token);
  };

  // Delete a conversation thread (Wipes backend memory + removes from local session list)
  const handleDeleteSession = async (e, id) => {
    e.stopPropagation();
    if (!window.confirm("Senpai có chắc chắn muốn xóa đoạn hội thoại này không?")) {
      return;
    }

    if (CHAT_V2) {
      if (!isLoading) await removeThread(id).catch(console.error);
      return;
    }

    try {
      if (webSession) {
        const session = await ensureSession();
        await axios.delete(
          `${BASE}/chat/clear/${session.subject_id}`,
          { headers: { authorization: `Bearer ${session.access_token}` } },
        ).catch(console.error);
      }
    } catch {
      // Ignore backend delete errors if network issue
    }

    const filtered = conversations.filter(c => c.id !== id);
    if (filtered.length === 0) {
      // If deleted the last conversation, generate a fresh new one
      const freshId = `chisa-conv-${Date.now()}`;
      const freshConv = [{ id: freshId, title: 'Cuộc trò chuyện 1', createdAt: Date.now() }];
      setConversations(freshConv);
      saveConversations(freshConv);
      setActiveSessionId(freshId);
    } else {
      setConversations(filtered);
      saveConversations(filtered);
      if (id === activeSessionId) {
        setActiveSessionId(filtered[0].id);
      }
    }
  };

  // Clear memory for current session
  const handleClearMemory = async () => {
    const clearPrompt = CHAT_V2
      ? "Senpai có chắc chắn muốn xóa đi mọi kỷ niệm và mọi đoạn hội thoại không?"
      : "Senpai có chắc chắn muốn xóa đi mọi kỷ niệm của đoạn hội thoại này không?";
    if (!window.confirm(clearPrompt)) {
      return;
    }
    setMessages(prev => [...prev, { role: 'user', content: '/clear' }]);
    setIsLoading(true);
    try {
      if (!webSession) throw new Error('Web session is unavailable');
      const session = await ensureSession();
      const res = await axios.delete(
        `${BASE}/chat/clear/${session.subject_id}`,
        { headers: { authorization: `Bearer ${session.access_token}` } },
      );
      setMessages([{ role: 'chisa', content: `🌸 ${res.data?.message || 'Ký ức đã được xóa!'}` }]);
      if (CHAT_V2) {
        selectedThreadRef.current = null;
        setConversations([]);
        setActiveSessionId(null);
      }
      setEmotions({ joy: 0.1, sadness: 0.0, trust: 0.5, irritation: 0.0, attachment: 0.0 });
      setEmotionCaption('🍃 Chisa ở trạng thái Kuudere điềm tĩnh, ấm áp ngầm và quan tâm Senpai tinh tế.');
    } catch {
      setMessages(prev => [...prev, { role: 'chisa', content: '*(Lỗi)* Em không thể xóa ký ức lúc này, hãy thử lại nhé!' }]);
    } finally {
      setIsLoading(false);
    }
  };

  // The first turn creates the thread on the server, and the sidebar adopts it from there.
  const sendTurnV2 = (userText, accessToken, humanToken, siteKey) => streamTurn({
    base: V2_BASE,
    accessToken,
    humanToken,
    refreshHumanToken: siteKey ? () => obtainTurnstileToken(siteKey) : undefined,
    body: newTurnBody(userText, activeSessionId),
    onStarted: (started) => {
      const notice = turnNotice(started);
      if (notice) setMessages(prev => [...prev, { role: 'system', content: notice }]);
      if (activeSessionId) return;
      const threadId = started.thread_id;
      const title = threadTitle(userText);
      selectedThreadRef.current = threadId;
      setActiveSessionId(threadId);
      setConversations(prev => [{ id: threadId, title }, ...prev]);
      threadApi(V2_BASE, accessToken).rename(threadId, title).catch(console.error);
    },
    onToken: (delta) => setStreamedText(prev => prev + delta),
    onStep: (event) => dispatchTimeline({ type: 'step', event }),
    onEvidence: (event) => dispatchTimeline({ type: 'evidence', event }),
  });

  // Send message
  const handleSend = async () => {
    if (!input.trim() || isLoading || !webSession) return;
    const userText = input.trim();
    setInput('');
    if (textareaRef.current) textareaRef.current.style.height = 'auto';

    if (userText.toLowerCase() === '/clear') return handleClearMemory();

    // Auto-update conversation title if it's generic ("Cuộc trò chuyện X")
    const currentConv = conversations.find(c => c.id === activeSessionId);
    if (!CHAT_V2 && currentConv && currentConv.title.startsWith('Cuộc trò chuyện')) {
      const truncatedTitle = userText.length > 22 ? `${userText.slice(0, 22)}...` : userText;
      const updatedConvs = conversations.map(c => 
        c.id === activeSessionId ? { ...c, title: truncatedTitle } : c
      );
      setConversations(updatedConvs);
      saveConversations(updatedConvs);
    }

    setMessages(prev => [...prev, { role: 'user', content: userText }]);
    setIsLoading(true);
    setIsThinkingMode(false);
    setStreamedText('');
    dispatchTimeline({ type: 'reset' });
    turnStartedAtRef.current = Date.now();

    try {
      const session = await ensureSession();
      const siteKey = authCapabilities.turnstile_site_key;
      const humanToken = needsGuestHumanCheck(session, activeSessionId, siteKey)
        ? await obtainTurnstileToken(siteKey)
        : undefined;
      const res = CHAT_V2
        ? await sendTurnV2(userText, session.access_token, humanToken, siteKey)
        : await streamChatResponse(
          { message: userText },
          session.access_token,
          {
            onLoopThinkingStart: () => {
              setIsThinkingMode(true);
            },
            onToken: (token) => {
              setIsThinkingMode(false);
              setStreamedText(prev => prev + token);
            }
          },
        );

      if (res?.response) {
        const caption = res.emotion_caption || '';
        const { steps, evidence } = timelineRef.current;
        const timeline = steps.length || evidence.length
          ? { steps, evidence, elapsedMs: Date.now() - turnStartedAtRef.current }
          : null;
        setMessages(prev => [...prev, { role: 'chisa', content: res.response, caption, citations: res.citations, image: res.image, timeline }]);
        if (res.emotions) {
          setEmotions(res.emotions);
          if (caption) setEmotionCaption(caption);
        }
      } else {
        throw new Error('bad response');
      }
    } catch (err) {
      const content = err?.humanCheck
        ? `*(Chưa xác minh)* ${CHAT_HUMAN_CHECK_MESSAGE}`
        : '*(Lỗi kết nối)* Xin lỗi Senpai... Em đang gặp sự cố, hãy thử lại sau nhé!';
      setMessages(prev => [...prev, { role: 'chisa', content }]);
    } finally {
      setIsThinkingMode(false);
      setIsLoading(false);
      setStreamedText('');
      dispatchTimeline({ type: 'reset' });
    }
  };

  const handleKeyDown = e => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleSend(); }
  };

  const currentConv = conversations.find(c => c.id === activeSessionId);

  return (
    <div className="app-shell">
      {/* ── Left Sidebar: Conversation Threads ── */}
      <Sidebar 
        conversations={conversations}
        activeSessionId={activeSessionId}
        onSelectSession={handleSelectSession}
        onCreateSession={handleCreateNewChat}
        onDeleteSession={handleDeleteSession}
        onClearMemory={handleClearMemory}
        accountPanel={
          <AccountStatus
            session={webSession}
            capabilities={authCapabilities}
            onOpen={() => openAuth('login')}
            onChangePassword={() => openAuth('change')}
            onLogout={handleLogout}
            onMethods={() => setIsMethodsOpen(true)}
            onResendVerification={handleResendVerification}
            onMemory={() => setIsMemoryOpen(true)}
          />
        }
      />
      <MemorySettings
        open={isMemoryOpen}
        onClose={() => setIsMemoryOpen(false)}
        v1Base={BASE}
        v2Base={V2_BASE}
        chatV2={CHAT_V2}
        getToken={async () => (await ensureSession()).access_token}
      />
      <LoginMethodsModal
        open={isMethodsOpen}
        account={webSession?.kind === 'account' ? webSession.account : null}
        capabilities={authCapabilities}
        onClose={() => setIsMethodsOpen(false)}
        onLink={(provider) => startProviderSignIn(provider, 'link')}
        onUnlink={handleUnlink}
        onChangePassword={() => { setIsMethodsOpen(false); openAuth('change'); }}
      />
      <GuestTransferPrompt
        open={isGuestOfferOpen}
        busy={isGuestTransferring}
        onAccept={handleGuestTransfer}
        onDecline={() => setIsGuestOfferOpen(false)}
      />
      <AuthModal
        open={isAuthOpen}
        mode={authMode}
        onModeChange={setAuthMode}
        capabilities={authCapabilities}
        onClose={() => { setIsAuthOpen(false); setResetToken(null); }}
        handlers={authHandlers}
        onOAuth={(provider) => handleOAuth(provider, 'login')}
      />

      {/* ── Main Chat Panel ── */}
      <div className="chat-panel">
        {/* Header with Right Side Emotion Toggle */}
        <header className="chat-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <span className="chat-header-title">{currentConv?.title || 'Cuộc trò chuyện'}</span>
            <div className="chat-header-badge">
              <Zap size={11} />
              Chisa AI
            </div>
          </div>

          <button 
            className={`emotion-toggle-btn ${isEmotionOpen ? 'active' : ''}`}
            onClick={() => setIsEmotionOpen(prev => !prev)}
            title="Trạng thái cảm xúc của Chisa"
          >
            <Heart size={14} />
            <span>Cảm xúc Chisa</span>
          </button>
        </header>

        {authNotice && (
          <div className={`auth-notice ${authNotice.type}`} role="status">
            <span>{authNotice.text}</span>
            <button className="drawer-close-btn" onClick={() => setAuthNotice(null)} aria-label="Đóng">
              <X size={14} />
            </button>
          </div>
        )}

        {/* Messages Feed */}
        <div className="messages-feed">
          {isHistoryLoading ? (
            <div className="history-loading">
              <div className="typing-dot" />
              <div className="typing-dot" />
              <div className="typing-dot" />
            </div>
          ) : (
            messages.map((msg, i) => <Message key={i} msg={msg} />)
          )}

          {isLoading && (
            <div className="msg-row">
              {liveTimeline.steps.length > 0 && (
                <div className="msg-chisa live-timeline-row"><StepTimeline timeline={liveTimeline} /></div>
              )}
              <div className="msg-chisa">
                <img src="/pet_chisa_gif.gif" className="chisa-avatar-img" alt="Chisa" />
                {streamedText ? (
                  <div className="chisa-bubble">
                    <div className="chisa-content">
                      <ReactMarkdown>{streamedText}</ReactMarkdown>
                    </div>
                  </div>
                ) : isThinkingMode ? (
                  <div className="thinking-mode-bubble">
                    <div className="thinking-mode-label">
                      <span className="thinking-mode-icon">⚙️</span>
                      Chisa đang suy luận sâu...
                    </div>
                    <div className="thinking-mode-dots">
                      <div className="thinking-mode-dot" />
                      <div className="thinking-mode-dot" />
                      <div className="thinking-mode-dot" />
                    </div>
                  </div>
                ) : (
                  <div className="typing-indicator">
                    <div className="typing-dot" />
                    <div className="typing-dot" />
                    <div className="typing-dot" />
                  </div>
                )}
              </div>
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>

        {/* Input Area */}
        <div className="input-area">
          <div className="input-wrapper">
            <textarea
              ref={textareaRef}
              className="chat-input"
              placeholder="Nhắn gì đó với Chisa... (Shift+Enter để xuống dòng)"
              value={input}
              onChange={handleInput}
              onKeyDown={handleKeyDown}
              rows={1}
              disabled={isLoading}
            />
            <button
              className="send-btn"
              onClick={handleSend}
              disabled={!input.trim() || isLoading}
            >
              <Send size={16} />
            </button>
          </div>
          <div className="input-hint">
            Gõ <code>/clear</code> để xóa ký ức • Shift+Enter để xuống dòng •{' '}
            <a href="/privacy.html" target="_blank" rel="noopener noreferrer">Quyền riêng tư</a>
          </div>
        </div>
      </div>

      {/* ── Right Side Emotion Panel (Desktop Column) ── */}
      <div className={`emotion-drawer ${isEmotionOpen ? 'open' : ''}`}>
        <div className="drawer-header">
          <div className="drawer-title">
            <Heart size={16} className="drawer-title-icon" />
            <span>Trạng thái cảm xúc</span>
          </div>
          <button className="drawer-close-btn" onClick={() => setIsEmotionOpen(false)}>
            <X size={16} />
          </button>
        </div>
        <div className="drawer-body">
          <div className="sidebar-chisa-art">
            <img src="/chisa_drink.gif" alt="Chisa" className="sidebar-chisa-img" />
          </div>
          <EmotionPanel emotions={emotions} caption={emotionCaption} />
        </div>
      </div>
    </div>
  );
}
