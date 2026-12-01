// Admin Console API client (SEC-ADM-003/006, ROLE-002/004). The admin session is an
// HttpOnly cookie the page cannot read; the CSRF token returned at login is kept in
// memory only and sent as X-Admin-CSRF (plus X-Chisa-Client) on every write.

const BASE = import.meta.env?.VITE_API_BASE_URL_V2 ?? '/api/v2';
const ADMIN = `${BASE}/admin`;
const CLIENT_HEADERS = { 'X-Chisa-Client': 'web' };
const MAX_REASON_LENGTH = 1000;

export class AdminApiError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

const ERROR_MESSAGES = {
  invalid_credentials: 'Email, mật khẩu hoặc mã xác thực không đúng.',
  mfa_enrollment_required: 'Tài khoản cần đăng ký xác thực hai bước trước khi dùng Admin Console.',
  csrf_failed: 'Phiên không còn hợp lệ, hãy đăng nhập lại.',
  step_up_required: 'Thao tác này cần xác thực lại bằng mã MFA.',
  account_not_found: 'Không tìm thấy tài khoản với ID này.',
  account_not_active: 'Tài khoản không ở trạng thái hoạt động.',
  identity_not_verified: 'Tài khoản chưa xác minh danh tính.',
  range_too_large: 'Khoảng thời gian có quá nhiều dòng, hãy thu hẹp lại.',
};

const STATUS_MESSAGES = {
  401: 'Phiên Admin đã hết hạn, hãy đăng nhập lại.',
  403: 'Bạn không có quyền thực hiện thao tác này.',
  422: 'Dữ liệu không hợp lệ.',
  429: 'Quá nhiều yêu cầu, hãy thử lại sau.',
};

async function toError(response) {
  let code = null;
  try {
    const detail = (await response.json())?.detail;
    code = detail && typeof detail === 'object' ? detail.code ?? null : null;
  } catch {
    // error bodies are optional
  }
  const message = ERROR_MESSAGES[code]
    ?? STATUS_MESSAGES[response.status]
    ?? `Lỗi máy chủ (HTTP ${response.status}).`;
  return new AdminApiError(response.status, code, message);
}

export function requireReason(reason) {
  const trimmed = (reason ?? '').trim();
  if (!trimmed) throw new AdminApiError(0, 'reason_required', 'Cần nhập lý do.');
  if (trimmed.length > MAX_REASON_LENGTH) {
    throw new AdminApiError(0, 'reason_too_long', `Lý do tối đa ${MAX_REASON_LENGTH} ký tự.`);
  }
  return trimmed;
}

const accountPath = (id) => `/accounts/${encodeURIComponent(id.trim())}`;

export function createAdminClient({ fetchImpl = (...args) => fetch(...args) } = {}) {
  let csrfToken = null;

  async function send(path, { method = 'GET', body, query } = {}) {
    const isWrite = method !== 'GET';
    const headers = isWrite ? { ...CLIENT_HEADERS } : {};
    if (isWrite && csrfToken) headers['X-Admin-CSRF'] = csrfToken;
    if (body !== undefined) headers['content-type'] = 'application/json';
    const qs = query ? `?${new URLSearchParams(query)}` : '';
    const response = await fetchImpl(`${ADMIN}${path}${qs}`, {
      method,
      credentials: 'same-origin',
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!response.ok) throw await toError(response);
    return response;
  }

  const json = async (path, options) => (await send(path, options)).json();

  // On 401 step_up_required, asks `promptCode` for a fresh MFA code, verifies it, retries once.
  async function withStepUp(call, promptCode) {
    try {
      return await call();
    } catch (error) {
      if (error?.code !== 'step_up_required') throw error;
      const answer = await promptCode();
      if (!answer?.code?.trim()) throw error;
      await json(answer.recovery ? '/mfa/verify/recovery' : '/mfa/verify', {
        method: 'POST',
        body: { code: answer.code.trim() },
      });
      return call();
    }
  }

  return {
    hasSession: () => csrfToken !== null,
    async login({ email, password, code, recovery = false }) {
      const body = { email, password, recovery };
      if (code?.trim()) body.code = code.trim();
      const session = await json('/session/login', { method: 'POST', body });
      csrfToken = session.csrf_token;
      return session;
    },
    async logout() {
      try {
        await send('/session/logout', { method: 'POST' });
      } finally {
        csrfToken = null;
      }
    },
    enroll: () => json('/mfa/enroll', { method: 'POST' }),
    confirmEnrollment: (code) =>
      json('/mfa/enroll/confirm', { method: 'POST', body: { code: code.trim() } }),
    accountSummary: (id) => json(`${accountPath(id)}/summary`),
    grantChiaCon(id, { reason, expiresAt }) {
      const body = { reason: requireReason(reason) };
      if (expiresAt) body.expires_at = new Date(expiresAt).toISOString();
      return json(`${accountPath(id)}/roles/chia-con/grant`, { method: 'POST', body });
    },
    revokeChiaCon: (id, { reason }) =>
      json(`${accountPath(id)}/roles/chia-con/revoke`, {
        method: 'POST',
        body: { reason: requireReason(reason) },
      }),
    listAudit(filters = {}) {
      const query = {};
      for (const [key, value] of Object.entries(filters)) {
        if (value === '' || value == null) continue;
        query[key] = key === 'since' || key === 'until' ? new Date(value).toISOString() : String(value);
      }
      return json('/audit', { query });
    },
    verifyAudit: () => json('/audit/verify'),
    async exportAudit({ since, until, reason, format = 'csv' }) {
      const query = {
        since: new Date(since).toISOString(),
        until: new Date(until).toISOString(),
        reason: requireReason(reason),
        format,
      };
      const response = await send('/audit/export', { query });
      return { blob: await response.blob(), chainIntact: response.headers.get('X-Audit-Chain-Intact') };
    },
    withStepUp,
  };
}

// Holds a secret that may be read exactly once (recovery codes are never shown again).
export function createOneTimeReveal() {
  let value = null;
  return {
    store(next) {
      value = next;
    },
    take() {
      const current = value;
      value = null;
      return current;
    },
  };
}
