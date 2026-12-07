import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Trash2, X } from 'lucide-react';
import { eraseMemory, memoryApi, toggleConsent } from './memoryApi.js';

// Long-term memory settings for members: one switch, an erase button and a read-only list (MEM-008).
export function MemorySettings({ open, onClose, v1Base, v2Base, chatV2 = false, getToken }) {
  // The token getter changes identity every render; a ref keeps the client (and the load effect) stable.
  const getTokenRef = useRef(getToken);
  getTokenRef.current = getToken;
  const api = useMemo(
    () => memoryApi({ v1Base, v2Base, chatV2, getToken: () => getTokenRef.current() }),
    [v1Base, v2Base, chatV2],
  );
  const [enabled, setEnabled] = useState(false);
  const [items, setItems] = useState([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setError('');
    try {
      const consent = await api.getConsent();
      setEnabled(consent.enabled);
      setItems(consent.enabled ? (await api.listItems()).items : []);
    } catch {
      setError('Không tải được cài đặt trí nhớ, Senpai thử lại nhé.');
    }
  }, [api]);

  useEffect(() => {
    if (open) load();
  }, [open, load]);

  if (!open) return null;

  const run = async (action) => {
    setBusy(true);
    setError('');
    try {
      await action();
    } catch {
      setError('Chưa thực hiện được, Senpai thử lại nhé.');
    } finally {
      setBusy(false);
    }
  };

  const onToggle = (event) => run(async () => {
    const consent = await toggleConsent(api, event.target.checked, window.confirm);
    if (consent) await load();
  });
  const onErase = () => run(async () => {
    if (await eraseMemory(api, window.confirm)) setItems([]);
  });
  const onDeleteItem = (id) => run(async () => {
    await api.deleteItem(id);
    setItems((prev) => prev.filter((item) => item.id !== id));
  });

  return (
    <div className="auth-backdrop" role="dialog" aria-modal="true" aria-label="Trí nhớ dài hạn">
      <div className="auth-modal">
        <div className="auth-header">
          <span>Trí nhớ dài hạn</span>
          <button type="button" className="drawer-close-btn" onClick={onClose} aria-label="Đóng">
            <X size={16} />
          </button>
        </div>
        <label className="memory-switch">
          <input type="checkbox" checked={enabled} disabled={busy} onChange={onToggle} />
          <span>Cho Chisa ghi nhớ lâu dài</span>
        </label>
        <p className="auth-hint">
          Chisa nhớ những điều Senpai kể để trò chuyện tự nhiên hơn. Tắt sẽ xoá toàn bộ trí nhớ dài hạn.
        </p>
        {error && <div className="auth-error">{error}</div>}
        {enabled && (
          <>
            <ul className="memory-list">
              {items.length === 0 && <li className="auth-hint">Chisa chưa nhớ điều gì.</li>}
              {items.map((item) => (
                <li key={item.id} className="memory-item">
                  <span>{item.content}</span>
                  <button
                    type="button"
                    className="conv-delete-btn"
                    disabled={busy}
                    onClick={() => onDeleteItem(item.id)}
                    title="Xoá mục này"
                  >
                    <Trash2 size={13} />
                  </button>
                </li>
              ))}
            </ul>
            <button type="button" className="sidebar-item" disabled={busy} onClick={onErase}>
              <Trash2 size={14} />
              Xoá trí nhớ
            </button>
          </>
        )}
      </div>
    </div>
  );
}
