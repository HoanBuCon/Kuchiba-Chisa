// Client for the long-term memory settings: consent on /api/v1 or, with chatV2, /api/v2/me/preferences; stored items on /api/v2 (MEM-008).

export const DEFAULT_RETENTION_DAYS = 365;

export const CONFIRM_DISABLE =
  'Tắt trí nhớ dài hạn sẽ xoá toàn bộ những gì Chisa đã nhớ về Senpai. Senpai có chắc không?';
export const CONFIRM_ERASE = 'Xoá toàn bộ trí nhớ dài hạn của Chisa về Senpai? Không thể hoàn tác.';

export function memoryApi({ v1Base, v2Base, getToken, chatV2 = false, fetchImpl = fetch }) {
  const request = async (base, path, options = {}) => {
    const response = await fetchImpl(`${base}${path}`, {
      ...options,
      headers: {
        'content-type': 'application/json',
        authorization: `Bearer ${await getToken()}`,
      },
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.status === 204 ? null : response.json();
  };
  const v2Consent = {
    getConsent: async () => {
      const preferences = await request(v2Base, '/me/preferences');
      return { ...preferences, enabled: preferences.memory_enabled };
    },
    setConsent: (enabled) =>
      request(v2Base, '/me/preferences', {
        method: 'PUT',
        body: JSON.stringify(
          enabled
            ? { memory_enabled: true, retention_days: DEFAULT_RETENTION_DAYS }
            : { memory_enabled: false },
        ),
      }),
  };
  const v1Consent = {
    getConsent: () => request(v1Base, '/chat/me/memory-consent'),
    setConsent: (enabled) =>
      request(v1Base, '/chat/me/memory-consent', {
        method: 'PUT',
        body: JSON.stringify(
          enabled ? { enabled: true, retention_days: DEFAULT_RETENTION_DAYS } : { enabled: false },
        ),
      }),
  };
  return {
    ...(chatV2 ? v2Consent : v1Consent),
    listItems: () => request(v2Base, '/me/memory/items'),
    deleteItem: (id) => request(v2Base, `/me/memory/items/${id}`, { method: 'DELETE' }),
    // Memories and their facts, then the core profile: the button promises all long-term memory.
    eraseAll: async () => {
      await request(v2Base, '/me/memory/items', { method: 'DELETE' });
      await request(v2Base, '/me/memory/core', { method: 'DELETE' });
    },
  };
}

// Turning memory off erases it, so only that direction needs a confirm; `confirmFn` returns a boolean.
export async function toggleConsent(api, wantEnabled, confirmFn) {
  if (!wantEnabled && !confirmFn(CONFIRM_DISABLE)) return null;
  return api.setConsent(wantEnabled);
}

export async function eraseMemory(api, confirmFn) {
  if (!confirmFn(CONFIRM_ERASE)) return false;
  await api.eraseAll();
  return true;
}
