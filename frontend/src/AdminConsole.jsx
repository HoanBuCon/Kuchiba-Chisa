import { useMemo, useRef, useState } from 'react';
import { createAdminClient, createOneTimeReveal } from './adminApi.js';

// Plain-Vietnamese operator screens (not Chisa's persona voice). Nothing here is linked
// from the chat UI; the page is reached only by typing /admin.

const errorText = (error) => error?.message ?? 'Đã xảy ra lỗi.';

function Notice({ error, children }) {
  if (!error && !children) return null;
  return (
    <div className={`alert ${error ? 'alert-danger' : 'alert-info'} py-2`} role={error ? 'alert' : 'status'}>
      {error ? errorText(error) : children}
    </div>
  );
}

function Field({ label, children }) {
  return (
    <label className="form-label w-100">
      {label}
      {children}
    </label>
  );
}

function LoginForm({ onLogin }) {
  const [form, setForm] = useState({ email: '', password: '', code: '', recovery: false });
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (key) => (event) =>
    setForm({ ...form, [key]: event.target.type === 'checkbox' ? event.target.checked : event.target.value });

  const submit = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await onLogin(form);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="d-grid gap-2">
      <h2 className="h5">Đăng nhập Admin</h2>
      <Notice error={error} />
      <Field label="Email">
        <input className="form-control" type="email" autoComplete="username" required value={form.email} onChange={set('email')} />
      </Field>
      <Field label="Mật khẩu">
        <input className="form-control" type="password" autoComplete="current-password" required value={form.password} onChange={set('password')} />
      </Field>
      <Field label={form.recovery ? 'Mã khôi phục' : 'Mã TOTP (6 chữ số)'}>
        <input className="form-control" autoComplete="one-time-code" value={form.code} onChange={set('code')} />
      </Field>
      <div className="form-check">
        <input id="adm-recovery" className="form-check-input" type="checkbox" checked={form.recovery} onChange={set('recovery')} />
        <label htmlFor="adm-recovery" className="form-check-label">Dùng mã khôi phục</label>
      </div>
      <p className="text-muted small mb-0">Tài khoản Admin mới được cấp có thể để trống mã để đăng ký xác thực hai bước.</p>
      <button className="btn btn-primary" disabled={busy}>Đăng nhập</button>
    </form>
  );
}

function Enrollment({ client, onDone }) {
  const [enrollment, setEnrollment] = useState(null);
  const [code, setCode] = useState('');
  const [error, setError] = useState(null);
  const reveal = useRef(createOneTimeReveal());
  const [codes, setCodes] = useState(null);

  const start = async () => {
    setError(null);
    try {
      setEnrollment(await client.enroll());
    } catch (err) {
      setError(err);
    }
  };

  const confirm = async (event) => {
    event.preventDefault();
    setError(null);
    try {
      const result = await client.confirmEnrollment(code);
      reveal.current.store(result.recovery_codes);
      setCodes(reveal.current.take());
      setEnrollment(null);
    } catch (err) {
      setError(err);
    }
  };

  if (codes) {
    return (
      <div className="d-grid gap-2">
        <h2 className="h5">Mã khôi phục</h2>
        <div className="alert alert-warning" role="alert">
          Hãy lưu các mã này ngay bây giờ. Chúng chỉ hiện một lần và không xem lại được. Mỗi mã chỉ dùng một lần.
        </div>
        <ul className="list-unstyled font-monospace" aria-label="Mã khôi phục">
          {codes.map((item) => <li key={item}>{item}</li>)}
        </ul>
        <button className="btn btn-primary" onClick={() => { setCodes(null); onDone(); }}>
          Tôi đã lưu các mã này
        </button>
      </div>
    );
  }

  return (
    <div className="d-grid gap-2">
      <h2 className="h5">Đăng ký xác thực hai bước</h2>
      <Notice error={error} />
      {!enrollment ? (
        <>
          <p>Tài khoản cần có xác thực hai bước (TOTP) trước khi dùng Admin Console.</p>
          <button className="btn btn-primary" onClick={start}>Bắt đầu đăng ký</button>
        </>
      ) : (
        <form onSubmit={confirm} className="d-grid gap-2">
          <p className="mb-1">Thêm khoá vào ứng dụng xác thực bằng URI sau (hoặc nhập khoá thủ công), rồi nhập mã 6 chữ số.</p>
          <code className="text-break user-select-all">{enrollment.provisioning_uri}</code>
          <Field label="Mã 6 chữ số">
            <input className="form-control" inputMode="numeric" autoComplete="one-time-code" required value={code} onChange={(e) => setCode(e.target.value)} />
          </Field>
          <button className="btn btn-primary">Xác nhận</button>
        </form>
      )}
    </div>
  );
}

function StepUpPrompt({ prompt }) {
  const [code, setCode] = useState('');
  const [recovery, setRecovery] = useState(false);
  if (!prompt) return null;
  const finish = (answer) => {
    setCode('');
    prompt.resolve(answer);
  };
  return (
    <form
      className="border rounded p-3 mb-3 d-grid gap-2"
      aria-label="Xác thực lại"
      onSubmit={(e) => { e.preventDefault(); finish({ code, recovery }); }}
    >
      <strong>Cần xác thực lại (step-up)</strong>
      <Field label={recovery ? 'Mã khôi phục' : 'Mã TOTP'}>
        <input className="form-control" autoComplete="one-time-code" autoFocus required value={code} onChange={(e) => setCode(e.target.value)} />
      </Field>
      <div className="form-check">
        <input id="adm-step-recovery" className="form-check-input" type="checkbox" checked={recovery} onChange={(e) => setRecovery(e.target.checked)} />
        <label htmlFor="adm-step-recovery" className="form-check-label">Dùng mã khôi phục</label>
      </div>
      <div className="d-flex gap-2">
        <button className="btn btn-primary">Xác thực</button>
        <button type="button" className="btn btn-outline-secondary" onClick={() => finish(null)}>Huỷ</button>
      </div>
    </form>
  );
}

function RoleManager({ client, runStepUp }) {
  const [accountId, setAccountId] = useState('');
  const [summary, setSummary] = useState(null);
  const [reason, setReason] = useState('');
  const [expiresAt, setExpiresAt] = useState('');
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);

  const attempt = async (action) => {
    setError(null);
    setResult(null);
    try {
      return await action();
    } catch (err) {
      setError(err);
      return null;
    }
  };

  const lookup = async (event) => {
    event.preventDefault();
    setSummary(null);
    const found = await attempt(() => client.accountSummary(accountId));
    if (found) setSummary(found);
  };

  const change = async (kind) => {
    const call = kind === 'grant'
      ? () => client.grantChiaCon(accountId, { reason, expiresAt })
      : () => client.revokeChiaCon(accountId, { reason });
    const done = await attempt(() => runStepUp(call));
    if (!done) return;
    setReason('');
    setResult(kind === 'grant' ? 'Đã cấp vai trò Chía-con.' : done.revoked ? 'Đã thu hồi vai trò Chía-con.' : 'Tài khoản không có vai trò Chía-con để thu hồi.');
  };

  return (
    <section className="mb-4" aria-labelledby="adm-roles">
      <h2 className="h5" id="adm-roles">Vai trò Chía-con</h2>
      <form onSubmit={lookup} className="d-flex gap-2 mb-2">
        <input className="form-control" aria-label="ID tài khoản (UUID)" placeholder="ID tài khoản (UUID)" required value={accountId} onChange={(e) => setAccountId(e.target.value)} />
        <button className="btn btn-outline-primary">Tra cứu</button>
      </form>
      <Notice error={error} />
      {result && <Notice>{result}</Notice>}
      {summary && (
        <div>
          <dl className="row mb-2">
            <dt className="col-4">Email</dt><dd className="col-8">{summary.masked_email ?? '(không có)'}</dd>
            <dt className="col-4">Trạng thái</dt><dd className="col-8">{summary.status}</dd>
            <dt className="col-4">Đã xác minh email</dt><dd className="col-8">{summary.email_verified ? 'Có' : 'Chưa'}</dd>
            <dt className="col-4">Liên kết</dt><dd className="col-8">{summary.linked_providers.join(', ') || '(không có)'}</dd>
            <dt className="col-4">Tạo lúc</dt><dd className="col-8">{new Date(summary.created_at).toLocaleString('vi-VN')}</dd>
          </dl>
          <Field label="Lý do (bắt buộc)">
            <textarea className="form-control" rows={2} maxLength={1000} value={reason} onChange={(e) => setReason(e.target.value)} />
          </Field>
          <Field label="Hết hạn (tuỳ chọn, chỉ khi cấp)">
            <input className="form-control" type="datetime-local" value={expiresAt} onChange={(e) => setExpiresAt(e.target.value)} />
          </Field>
          <div className="d-flex gap-2">
            <button className="btn btn-primary" onClick={() => change('grant')}>Cấp Chía-con</button>
            <button className="btn btn-outline-danger" onClick={() => change('revoke')}>Thu hồi Chía-con</button>
          </div>
        </div>
      )}
    </section>
  );
}

const EMPTY_FILTERS = { action: '', actor: '', target: '', since: '', until: '' };

function AuditPanel({ client, runStepUp }) {
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [rows, setRows] = useState([]);
  const [cursors, setCursors] = useState([null]);
  const [next, setNext] = useState(null);
  const [loaded, setLoaded] = useState(false);
  const [verify, setVerify] = useState(null);
  const [exportForm, setExportForm] = useState({ since: '', until: '', reason: '', format: 'csv' });
  const [error, setError] = useState(null);
  const [message, setMessage] = useState(null);

  const attempt = async (action) => {
    setError(null);
    try {
      return await action();
    } catch (err) {
      setError(err);
      return null;
    }
  };

  const load = async (after) => {
    const page = await attempt(() => client.listAudit({ ...filters, after_seq: after ?? '', limit: 50 }));
    if (!page) return;
    setRows(page.items);
    setNext(page.next_cursor);
    setLoaded(true);
  };

  const search = (event) => {
    event.preventDefault();
    setCursors([null]);
    load(null);
  };
  const goNext = () => {
    setCursors([...cursors, next]);
    load(next);
  };
  const goPrev = () => {
    const trail = cursors.slice(0, -1);
    setCursors(trail);
    load(trail[trail.length - 1]);
  };

  const runVerify = async () => {
    setVerify(null);
    const result = await attempt(() => client.verifyAudit());
    if (result) setVerify(result);
  };

  const runExport = async (event) => {
    event.preventDefault();
    setMessage(null);
    const file = await attempt(() => runStepUp(() => client.exportAudit(exportForm)));
    if (!file) return;
    const url = URL.createObjectURL(file.blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `audit.${exportForm.format}`;
    link.click();
    URL.revokeObjectURL(url);
    setMessage(`Đã xuất audit. Chuỗi băm toàn vẹn: ${file.chainIntact === 'true' ? 'có' : 'KHÔNG (hãy kiểm tra)'}.`);
  };

  const setFilter = (key) => (e) => setFilters({ ...filters, [key]: e.target.value });
  const setExport = (key) => (e) => setExportForm({ ...exportForm, [key]: e.target.value });

  return (
    <section aria-labelledby="adm-audit">
      <h2 className="h5" id="adm-audit">Audit</h2>
      <Notice error={error} />
      {message && <Notice>{message}</Notice>}
      <form onSubmit={search} className="row g-2 mb-2">
        {['action', 'actor', 'target'].map((key) => (
          <div className="col-6 col-md-4" key={key}>
            <input className="form-control" aria-label={`Lọc theo ${key}`} placeholder={key} value={filters[key]} onChange={setFilter(key)} />
          </div>
        ))}
        <div className="col-6 col-md-4"><input className="form-control" type="datetime-local" aria-label="Từ" value={filters.since} onChange={setFilter('since')} /></div>
        <div className="col-6 col-md-4"><input className="form-control" type="datetime-local" aria-label="Đến" value={filters.until} onChange={setFilter('until')} /></div>
        <div className="col-12 d-flex gap-2">
          <button className="btn btn-outline-primary">Tìm</button>
          <button type="button" className="btn btn-outline-secondary" onClick={runVerify}>Kiểm tra chuỗi băm</button>
        </div>
      </form>
      {verify && (
        <Notice>
          {verify.intact
            ? `Chuỗi toàn vẹn (${verify.checked} dòng).`
            : `Chuỗi bị phá vỡ tại seq ${verify.first_broken_seq} (đã kiểm ${verify.checked} dòng).`}
        </Notice>
      )}
      {loaded && rows.length === 0 && <p className="text-muted">Không có dòng nào.</p>}
      {rows.length > 0 && (
        <div className="table-responsive">
          <table className="table table-sm">
            <thead><tr><th>Seq</th><th>Thời gian</th><th>Actor</th><th>Hành động</th><th>Đối tượng</th><th>Lý do</th></tr></thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.seq}>
                  <td>{row.seq}</td>
                  <td>{new Date(row.created_at).toLocaleString('vi-VN')}</td>
                  <td>{row.actor}</td><td>{row.action}</td><td className="text-break">{row.target}</td><td>{row.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {loaded && (
        <div className="d-flex gap-2 mb-3">
          <button className="btn btn-sm btn-outline-secondary" disabled={cursors.length <= 1} onClick={goPrev}>Trang trước</button>
          <button className="btn btn-sm btn-outline-secondary" disabled={next == null} onClick={goNext}>Trang sau</button>
        </div>
      )}
      <form onSubmit={runExport} className="border rounded p-3 d-grid gap-2">
        <strong>Xuất audit (cần xác thực lại)</strong>
        <Field label="Từ"><input className="form-control" type="datetime-local" required value={exportForm.since} onChange={setExport('since')} /></Field>
        <Field label="Đến"><input className="form-control" type="datetime-local" required value={exportForm.until} onChange={setExport('until')} /></Field>
        <Field label="Định dạng">
          <select className="form-select" value={exportForm.format} onChange={setExport('format')}>
            <option value="csv">CSV</option>
            <option value="jsonl">JSONL</option>
          </select>
        </Field>
        <Field label="Lý do (bắt buộc)">
          <textarea className="form-control" rows={2} maxLength={1000} value={exportForm.reason} onChange={setExport('reason')} />
        </Field>
        <button className="btn btn-primary">Xuất</button>
      </form>
    </section>
  );
}

export default function AdminConsole() {
  const client = useMemo(() => createAdminClient(), []);
  const [stage, setStage] = useState('login');
  const [stepUp, setStepUp] = useState(null);

  const login = async (form) => {
    const session = await client.login(form);
    setStage(session.enrollment_only ? 'enroll' : 'console');
  };
  const logout = async () => {
    try {
      await client.logout();
    } finally {
      setStage('login');
    }
  };
  const promptStepUp = () =>
    new Promise((resolve) => {
      setStepUp({ resolve: (answer) => { setStepUp(null); resolve(answer); } });
    });
  const runStepUp = (call) => client.withStepUp(call, promptStepUp);

  return (
    <main className="container py-4" style={{ maxWidth: 760 }}>
      <header className="d-flex justify-content-between align-items-center mb-3">
        <h1 className="h4 mb-0">Admin Console</h1>
        {stage !== 'login' && <button className="btn btn-sm btn-outline-secondary" onClick={logout}>Đăng xuất</button>}
      </header>
      {stage === 'login' && <LoginForm onLogin={login} />}
      {stage === 'enroll' && <Enrollment client={client} onDone={() => setStage('console')} />}
      {stage === 'console' && (
        <>
          <StepUpPrompt prompt={stepUp} />
          <RoleManager client={client} runStepUp={runStepUp} />
          <AuditPanel client={client} runStepUp={runStepUp} />
        </>
      )}
    </main>
  );
}
