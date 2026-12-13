'use client';
import { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { api, type Me } from '@/lib/api';
import DashboardNav from './DashboardNav';

type Tab = 'overview' | 'orgs' | 'users' | 'assets' | 'scans' | 'contacts' | 'logs';

type Overview = {
  users: number;
  organizations: number;
  assets: number;
  scans: number;
  findings: number;
  payments: number;
  contacts: number;
  audit_logs: number;
};

type OrgRow = {
  id: string;
  name: string;
  plan_code: string;
  billing_country: string;
  suspended: boolean;
  members: number;
  assets: number;
  scans: number;
  credits_balance: number;
  credits_reserved: number;
  created_at: string;
};

type UserRow = {
  id: string;
  email: string;
  name: string;
  verified: boolean;
  totp_enabled: boolean;
  is_superadmin: boolean;
  suspended: boolean;
  organization_id: string | null;
  organization_name: string;
  role: string | null;
  created_at: string;
};

type AssetRow = {
  id: string;
  organization_id: string;
  organization_name: string;
  hostname: string;
  environment: string;
  verified: boolean;
  verified_until: string | null;
  suspended: boolean;
  scans: number;
  created_at: string;
};

type ScanRow = {
  id: string;
  organization_id: string;
  organization_name: string;
  asset_id: string;
  hostname: string;
  category: string;
  status: string;
  progress: number;
  stage: string;
  error: string;
  credit_cost: number;
  findings_count: number;
  created_at: string;
};

type FindingRow = {
  id: string;
  organization_id: string;
  organization_name: string;
  hostname: string;
  title: string;
  severity: string;
  confidence: string;
  status: string;
  url: string;
  last_seen: string;
};

type ContactRow = {
  id: string;
  name: string;
  email: string;
  message: string;
  ip: string;
  created_at: string;
};

type AuditRow = {
  id: string;
  organization_id: string | null;
  user_id: string | null;
  action: string;
  target: string;
  result: string;
  ip: string;
  at: string;
};

type Integrations = {
  resend: {
    configured: boolean;
    key_prefix: string;
    mail_from: string;
    security_email: string;
    contact_to: string;
    live?: { configured: boolean; reachable: boolean; domains?: { name: string; status: string }[]; error?: string };
  };
  supabase: {
    configured: boolean;
    url: string;
    has_url: boolean;
    has_publishable_key: boolean;
    has_secret_key: boolean;
    publishable_prefix: string;
    secret_prefix: string;
    bucket: string;
    database_backend: string;
    live?: { configured: boolean; reachable?: boolean; storage_reachable?: boolean; status?: number; error?: string };
  };
  billing: { razorpay: boolean; stripe: boolean };
  platform: { zap: boolean; turnstile: boolean; redis: boolean; sentry: boolean };
};

type StorageReportItem = { name?: string; id?: string; created_at?: string; metadata?: { size?: number } };

export default function Admin() {
  const [me, setMe] = useState<Me | null>(null);
  const [tab, setTab] = useState<Tab>('overview');
  const [ov, setOv] = useState<Overview | null>(null);
  const [integrations, setIntegrations] = useState<Integrations | null>(null);
  const [storageReports, setStorageReports] = useState<StorageReportItem[]>([]);
  const [orgs, setOrgs] = useState<OrgRow[]>([]);
  const [users, setUsers] = useState<UserRow[]>([]);
  const [assets, setAssets] = useState<AssetRow[]>([]);
  const [scans, setScans] = useState<ScanRow[]>([]);
  const [findings, setFindings] = useState<FindingRow[]>([]);
  const [contacts, setContacts] = useState<ContactRow[]>([]);
  const [logs, setLogs] = useState<AuditRow[]>([]);

  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);

  // Filters & creation/edit states
  const [orgSearch, setOrgSearch] = useState('');
  const [userSearch, setUserSearch] = useState('');
  const [assetSearch, setAssetSearch] = useState('');
  const [logFilter, setLogFilter] = useState('');

  const [showNewOrg, setShowNewOrg] = useState(false);
  const [editOrg, setEditOrg] = useState<OrgRow | null>(null);

  const [showNewUser, setShowNewUser] = useState(false);
  const [editUser, setEditUser] = useState<UserRow | null>(null);

  const [showNewAsset, setShowNewAsset] = useState(false);
  const [editAsset, setEditAsset] = useState<AssetRow | null>(null);

  const [replyTarget, setReplyTarget] = useState<ContactRow | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<{ kind: string; id: string; label: string } | null>(null);

  const router = useRouter();

  const flash = (okMsg: string, errMsg = '') => {
    setMsg(okMsg);
    setErr(errMsg);
  };

  const load = useCallback(async (checkLive = false) => {
    const m = await api<Me>('/auth/me');
    if (m.status === 401) { router.replace('/login'); return; }
    if (!m.ok || !m.data.is_superadmin) { setErr('Super administrator access required.'); return; }
    setMe(m.data);
    const [o, intg, g, u, a, sc, fd, ct, l] = await Promise.all([
      api<Overview>('/admin/overview'),
      api<Integrations>(`/admin/integrations${checkLive ? '?live=1' : ''}`),
      api<OrgRow[]>('/admin/organizations'),
      api<UserRow[]>('/admin/users'),
      api<AssetRow[]>('/admin/assets'),
      api<ScanRow[]>('/admin/scans'),
      api<FindingRow[]>('/admin/findings'),
      api<ContactRow[]>('/admin/contacts'),
      api<AuditRow[]>('/admin/audit-logs'),
    ]);
    if (o.ok) setOv(o.data);
    if (intg.ok) {
      setIntegrations(intg.data);
      if (intg.data.supabase.configured) {
        const sr = await api<{ configured: boolean; items: StorageReportItem[] }>('/admin/storage/reports');
        if (sr.ok) setStorageReports(sr.data.items || []);
      }
    }
    if (g.ok) setOrgs(g.data);
    if (u.ok) setUsers(u.data);
    if (a.ok) setAssets(a.data);
    if (sc.ok) setScans(sc.data);
    if (fd.ok) setFindings(fd.data);
    if (ct.ok) setContacts(ct.data);
    if (l.ok) setLogs(l.data);
  }, [router]);

  useEffect(() => { load(false); }, [load]);

  // ---------- Integration actions ----------

  async function sendTestEmail(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true); flash('', '');
    const f = new FormData(e.currentTarget);
    const r = await api<{ ok: boolean; id: string; to: string }>('/admin/integrations/test-email', {
      to: f.get('to'),
      subject: f.get('subject'),
      message: f.get('message'),
    });
    setBusy(false);
    if (r.ok) flash(`Test email sent to ${r.data.to} via Resend (ID: ${r.data.id || 'ok'}).`);
    else flash('', r.error);
  }

  async function testSupabase(ensureBucket = false) {
    setBusy(true); flash('', '');
    const r = await api<{ health: Integrations['supabase']['live']; bucket?: { bucket: string; created: boolean } }>(
      `/admin/integrations/test-supabase?ensure_bucket=${ensureBucket ? 'true' : 'false'}`,
      {},
    );
    setBusy(false);
    if (r.ok) {
      const h = r.data.health;
      if (!h?.configured) {
        flash('', 'Supabase keys are present, but SUPABASE_URL is still empty in .env.');
      } else if (h.reachable) {
        flash(`Supabase reachable (REST status ${h.status}, Storage ${h.storage_reachable ? 'OK' : 'pending'})${r.data.bucket ? ` · Bucket "${r.data.bucket.bucket}" ready` : ''}.`);
      } else {
        flash('', h.error || 'Could not reach Supabase URL.');
      }
      load(true);
    } else {
      flash('', r.error);
    }
  }

  async function signStorageDownload(path: string) {
    const r = await api<{ url: string }>('/admin/storage/reports/sign', { path });
    if (r.ok && r.data.url) window.open(r.data.url, '_blank', 'noopener,noreferrer');
    else flash('', r.error || 'Could not generate download link.');
  }

  async function deleteStorageObject(path: string) {
    const r = await api('/admin/storage/reports/delete', { path });
    if (r.ok) { flash(`Deleted "${path}" from Supabase Storage.`); load(false); }
    else flash('', r.error);
  }

  // ---------- Organization CRUD ----------

  async function createOrg(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); setBusy(true); flash('', '');
    const f = new FormData(e.currentTarget);
    const ownerEmail = String(f.get('owner_email') || '').trim();
    const r = await api('/admin/organizations', {
      name: f.get('name'),
      plan_code: f.get('plan_code'),
      billing_country: f.get('billing_country') || 'IN',
      initial_credits: Number(f.get('initial_credits') || 10),
      ...(ownerEmail ? { owner_email: ownerEmail, owner_name: f.get('owner_name'), owner_password: f.get('owner_password') } : {}),
    });
    setBusy(false);
    if (r.ok) { setShowNewOrg(false); flash('Organization created.'); load(); }
    else flash('', r.error);
  }

  async function saveOrg(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); if (!editOrg) return;
    setBusy(true); flash('', '');
    const f = new FormData(e.currentTarget);
    const r = await api(`/admin/organizations/${editOrg.id}`, {
      name: f.get('name'),
      plan_code: f.get('plan_code'),
      billing_country: f.get('billing_country'),
      credit_delta: Number(f.get('credit_delta') || 0),
      reason: String(f.get('reason') || 'Admin edit'),
    }, 'PATCH');
    setBusy(false);
    if (r.ok) { setEditOrg(null); flash('Organization updated.'); load(); }
    else flash('', r.error);
  }

  // ---------- User CRUD ----------

  async function createUser(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); setBusy(true); flash('', '');
    const f = new FormData(e.currentTarget);
    const orgId = String(f.get('organization_id') || '').trim();
    const orgName = String(f.get('org_name') || '').trim();
    const r = await api('/admin/users', {
      name: f.get('name'),
      email: f.get('email'),
      password: f.get('password'),
      organization_id: orgId || null,
      org_name: !orgId && orgName ? orgName : null,
      role: f.get('role'),
      verified: f.get('verified') === 'on',
      is_superadmin: f.get('is_superadmin') === 'on',
    });
    setBusy(false);
    if (r.ok) { setShowNewUser(false); flash('User created.'); load(); }
    else flash('', r.error);
  }

  async function saveUser(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); if (!editUser) return;
    setBusy(true); flash('', '');
    const f = new FormData(e.currentTarget);
    const newPassword = String(f.get('new_password') || '').trim();
    const orgId = String(f.get('organization_id') || '').trim();
    const r = await api(`/admin/users/${editUser.id}`, {
      name: f.get('name'),
      email: f.get('email'),
      verified: f.get('verified') === 'on',
      is_superadmin: f.get('is_superadmin') === 'on',
      reset_2fa: f.get('reset_2fa') === 'on',
      ...(newPassword ? { new_password: newPassword } : {}),
      ...(orgId ? { organization_id: orgId, role: f.get('role') } : {}),
    }, 'PATCH');
    setBusy(false);
    if (r.ok) { setEditUser(null); flash('User updated.'); load(); }
    else flash('', r.error);
  }

  // ---------- Asset CRUD ----------

  async function createAsset(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); setBusy(true); flash('', '');
    const f = new FormData(e.currentTarget);
    const r = await api('/admin/assets', {
      organization_id: f.get('organization_id'),
      hostname: f.get('hostname'),
      environment: f.get('environment'),
      verified: f.get('verified') === 'on',
      auto_authorize: f.get('auto_authorize') === 'on',
    });
    setBusy(false);
    if (r.ok) { setShowNewAsset(false); flash('Website created.'); load(); }
    else flash('', r.error);
  }

  async function saveAsset(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); if (!editAsset) return;
    setBusy(true); flash('', '');
    const f = new FormData(e.currentTarget);
    const r = await api(`/admin/assets/${editAsset.id}`, {
      hostname: f.get('hostname'),
      environment: f.get('environment'),
      verified: f.get('verified') === 'on',
    }, 'PATCH');
    setBusy(false);
    if (r.ok) { setEditAsset(null); flash('Website updated.'); load(); }
    else flash('', r.error);
  }

  // ---------- Shared toggle / delete / contact reply ----------

  async function toggle(kind: 'organizations' | 'users' | 'assets', id: string, suspended: boolean) {
    flash('', '');
    const r = await api(`/admin/${kind}/${id}/${suspended ? 'unsuspend' : 'suspend'}`, {});
    if (r.ok) { flash(`Updated status.`); load(); } else flash('', r.error);
  }

  async function grantCredits(orgId: string, delta: number) {
    flash('', '');
    const r = await api(`/admin/organizations/${orgId}/credits`, { credit_delta: delta, reason: 'Admin quick adjustment' });
    if (r.ok) { flash(`Adjusted credits (${delta > 0 ? `+${delta}` : delta}).`); load(); } else flash('', r.error);
  }

  async function performDelete() {
    if (!confirmDelete) return;
    setBusy(true); flash('', '');
    const r = await api(`/admin/${confirmDelete.kind}/${confirmDelete.id}`, undefined, 'DELETE');
    setBusy(false);
    if (r.ok) {
      flash(`Deleted ${confirmDelete.label}.`);
      setConfirmDelete(null);
      load();
    } else {
      flash('', r.error);
    }
  }

  async function sendContactReply(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); if (!replyTarget) return;
    setBusy(true); flash('', '');
    const f = new FormData(e.currentTarget);
    const r = await api<{ ok: boolean; id: string }>(`/admin/contacts/${replyTarget.id}/reply`, {
      subject: f.get('subject'),
      message: f.get('message'),
    });
    setBusy(false);
    if (r.ok) { setReplyTarget(null); flash(`Reply sent via Resend to ${replyTarget.email}.`); load(); }
    else flash('', r.error);
  }

  if (err && !me) return <p role="alert" className="err">{err}</p>;
  if (!me || !ov) return <p className="lead">Loading…</p>;

  const filteredOrgs = orgs.filter(o => !orgSearch || o.name.toLowerCase().includes(orgSearch.toLowerCase()) || o.plan_code.toLowerCase().includes(orgSearch.toLowerCase()));
  const filteredUsers = users.filter(u => !userSearch || u.email.toLowerCase().includes(userSearch.toLowerCase()) || u.name.toLowerCase().includes(userSearch.toLowerCase()));
  const filteredAssets = assets.filter(a => !assetSearch || a.hostname.toLowerCase().includes(assetSearch.toLowerCase()) || a.organization_name.toLowerCase().includes(assetSearch.toLowerCase()));
  const filteredLogs = logs.filter(l => !logFilter || l.action.toLowerCase().includes(logFilter.toLowerCase()) || l.target.toLowerCase().includes(logFilter.toLowerCase()));

  return (
    <>
      <DashboardNav me={me} />

      <div className="dash-stats">
        <div className="stat-card"><small>Users</small><b>{ov.users}</b></div>
        <div className="stat-card"><small>Organizations</small><b>{ov.organizations}</b></div>
        <div className="stat-card"><small>Websites</small><b>{ov.assets}</b></div>
        <div className="stat-card"><small>Scans / Findings / Inbox</small><b>{ov.scans} / {ov.findings} / {ov.contacts}</b></div>
      </div>

      <div className="seg" role="tablist" aria-label="Admin sections" style={{ marginTop: 24 }}>
        {([
          ['overview', 'Integrations & Storage'],
          ['orgs', `Organizations (${orgs.length})`],
          ['users', `Users (${users.length})`],
          ['assets', `Websites (${assets.length})`],
          ['scans', `Scans & Findings (${scans.length})`],
          ['contacts', `Inbox (${contacts.length})`],
          ['logs', `Audit logs (${logs.length})`],
        ] as [Tab, string][]).map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} aria-pressed={tab === key} onClick={() => setTab(key)}>
            {label}
          </button>
        ))}
      </div>

      {msg && <p role="status" className="status-ok" style={{ marginTop: 14 }}>{msg}</p>}
      {err && <p role="alert" className="err" style={{ marginTop: 14 }}>{err}</p>}

      {confirmDelete && (
        <div className="admin-card" role="alertdialog" aria-label="Confirm deletion">
          <p><b>Confirm deletion:</b> permanently delete <code>{confirmDelete.label}</code>? This cannot be undone.</p>
          <div className="admin-actions">
            <button type="button" className="mini danger" disabled={busy} onClick={performDelete}>{busy ? 'Deleting…' : 'Yes, delete'}</button>
            <button type="button" className="mini" onClick={() => setConfirmDelete(null)}>Cancel</button>
          </div>
        </div>
      )}

      {/* ---------- TAB 1: INTEGRATIONS & STORAGE ---------- */}
      {tab === 'overview' && integrations && (
        <div className="dash-cols">
          <div className="admin-card">
            <div className="block-head">
              <h3>Resend Email Integration</h3>
              <span className="badge">{integrations.resend.configured ? 'Configured' : 'Missing key'}</span>
            </div>
            <dl className="kv">
              <dt>API key</dt><dd><code>{integrations.resend.key_prefix || 'Not set'}</code></dd>
              <dt>From</dt><dd><code>{integrations.resend.mail_from}</code></dd>
              <dt>Inbox</dt><dd><code>{integrations.resend.contact_to}</code></dd>
            </dl>
            {integrations.resend.live && (
              <p className={integrations.resend.live.reachable ? 'status-ok' : 'err'}>
                {integrations.resend.live.reachable
                  ? `Resend API connected (${integrations.resend.live.domains?.length || 0} custom domain(s) found).`
                  : `Resend check failed: ${integrations.resend.live.error}`}
              </p>
            )}
            {integrations.resend.mail_from.toLowerCase().includes('@resend.dev') && (
              <p className="status-warn">
                The Resend test sender can only deliver to your own Resend account email. Verify a sending domain and set <code>MAIL_FROM</code> to an address on that domain for user emails.
              </p>
            )}
            <div className="admin-actions">
              <button type="button" className="mini" onClick={() => load(true)}>Verify Resend API</button>
            </div>
            <form className="form" style={{ marginTop: 8 }} onSubmit={sendTestEmail}>
              <h4>Send test email</h4>
              <label htmlFor="t-to">Recipient email<input id="t-to" name="to" type="email" required defaultValue={me.email} /></label>
              <label htmlFor="t-sub">Subject<input id="t-sub" name="subject" required defaultValue="Iveraxis Resend integration test" /></label>
              <label htmlFor="t-msg">Message<textarea id="t-msg" name="message" rows={3} required defaultValue="Resend is connected and sending transactional emails from Iveraxis." /></label>
              <button type="submit" className="pill" disabled={busy}>{busy ? 'Sending…' : 'Send test email'}</button>
            </form>
          </div>

          <div className="admin-card">
            <div className="block-head">
              <h3>Supabase Integration</h3>
              <span className="badge">{integrations.supabase.configured ? 'Connected' : 'URL needed'}</span>
            </div>
            <dl className="kv">
              <dt>Project URL</dt><dd><code>{integrations.supabase.url || 'Not set (add SUPABASE_URL in .env)'}</code></dd>
              <dt>Publishable</dt><dd><code>{integrations.supabase.publishable_prefix || 'Missing'}</code></dd>
              <dt>Secret key</dt><dd><code>{integrations.supabase.secret_prefix || 'Missing'}</code></dd>
              <dt>Database</dt><dd><code>{integrations.supabase.database_backend}</code></dd>
              <dt>Bucket</dt><dd><code>{integrations.supabase.bucket}</code></dd>
            </dl>
            {!integrations.supabase.has_url && (
              <p className="status-warn">
                Both Supabase keys are saved, but <code>SUPABASE_URL</code> (e.g. <code>https://your-ref.supabase.co</code>) is still empty. Add it to <code>.env</code> and <code>backend/.env</code> to activate Supabase Storage &amp; REST checks.
              </p>
            )}
            {integrations.supabase.configured && integrations.supabase.database_backend !== 'supabase-postgresql' && (
              <p className="status-warn">
                Supabase API keys enable REST and Storage only; app tables are currently using <code>{integrations.supabase.database_backend}</code>. Set <code>DATABASE_URL</code> to your Supabase Postgres connection string (database password, not an API key), then run <code>alembic upgrade head</code>.
              </p>
            )}
            {integrations.supabase.live && integrations.supabase.live.configured && (
              <p className={integrations.supabase.live.reachable ? 'status-ok' : 'err'}>
                {integrations.supabase.live.reachable
                  ? `REST reachable (${integrations.supabase.live.status}) · Storage ${integrations.supabase.live.storage_reachable ? 'reachable' : 'not ready'}`
                  : `Supabase unreachable: ${integrations.supabase.live.error || 'check SUPABASE_URL'}`}
              </p>
            )}
            <div className="admin-actions">
              <button type="button" className="mini" disabled={busy} onClick={() => testSupabase(false)}>Test connection</button>
              <button type="button" className="mini" disabled={busy} onClick={() => testSupabase(true)}>Ensure reports bucket</button>
            </div>

            <div style={{ marginTop: 8 }}>
              <h4>Platform readiness</h4>
              <p className="note" style={{ marginTop: 6 }}>
                Razorpay: <b>{integrations.billing.razorpay ? 'On' : 'Off'}</b> · Stripe: <b>{integrations.billing.stripe ? 'On' : 'Off'}</b> · ZAP: <b>{integrations.platform.zap ? 'On' : 'Off'}</b> · Turnstile: <b>{integrations.platform.turnstile ? 'On' : 'Off'}</b> · Redis: <b>{integrations.platform.redis ? 'On' : 'Off'}</b>
              </p>
            </div>

            {integrations.supabase.configured && (
              <div style={{ marginTop: 8 }}>
                <h4>Supabase Storage reports ({storageReports.length})</h4>
                {storageReports.length === 0 ? (
                  <p className="note">No archived PDF reports in bucket yet.</p>
                ) : (
                  <ul className="auths">
                    {storageReports.map((item, idx) => {
                      const name = item.name || item.id || `file-${idx}`;
                      return (
                        <li key={name}>
                          <span><code>{name}</code></span>
                          <span className="admin-actions">
                            <button type="button" className="mini" onClick={() => signStorageDownload(name)}>Download</button>
                            <button type="button" className="mini danger" onClick={() => deleteStorageObject(name)}>Delete</button>
                          </span>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ---------- TAB 2: ORGANIZATIONS CRUD ---------- */}
      {tab === 'orgs' && (
        <div className="block" style={{ maxWidth: '100%' }}>
          <div className="admin-bar">
            <input className="admin-search" placeholder="Search organizations…" value={orgSearch} onChange={e => setOrgSearch(e.target.value)} aria-label="Search organizations" />
            <button type="button" className="pill" onClick={() => { setShowNewOrg(!showNewOrg); setEditOrg(null); }}>{showNewOrg ? 'Close form' : '+ New organization'}</button>
          </div>

          {showNewOrg && (
            <form className="admin-card form" onSubmit={createOrg}>
              <h3>Create organization</h3>
              <div className="three-col">
                <label>Organization name<input name="name" required placeholder="Acme Security" /></label>
                <label>Plan
                  <select name="plan_code" defaultValue="free">
                    <option value="free">Free</option>
                    <option value="starter">Starter</option>
                    <option value="growth">Growth</option>
                    <option value="business">Business</option>
                  </select>
                </label>
                <label>Initial credits<input name="initial_credits" type="number" defaultValue={10} min={0} /></label>
              </div>
              <div className="three-col">
                <label>Optional owner email<input name="owner_email" type="email" placeholder="owner@acme.com" /></label>
                <label>Owner name<input name="owner_name" placeholder="Jane Doe" /></label>
                <label>Owner password (12+ chars)<input name="owner_password" type="password" minLength={12} /></label>
              </div>
              <input type="hidden" name="billing_country" value="IN" />
              <button type="submit" className="pill" disabled={busy}>{busy ? 'Creating…' : 'Create organization'}</button>
            </form>
          )}

          {editOrg && (
            <form className="admin-card form" onSubmit={saveOrg}>
              <h3>Edit organization: {editOrg.name}</h3>
              <div className="three-col">
                <label>Name<input name="name" required defaultValue={editOrg.name} /></label>
                <label>Plan
                  <select name="plan_code" defaultValue={editOrg.plan_code}>
                    <option value="free">Free</option>
                    <option value="starter">Starter</option>
                    <option value="growth">Growth</option>
                    <option value="business">Business</option>
                  </select>
                </label>
                <label>Country<input name="billing_country" defaultValue={editOrg.billing_country} maxLength={8} /></label>
              </div>
              <div className="two-col">
                <label>Credit adjustment (+/-)<input name="credit_delta" type="number" defaultValue={0} /></label>
                <label>Reason<input name="reason" defaultValue="Admin panel update" /></label>
              </div>
              <div className="admin-actions">
                <button type="submit" className="pill" disabled={busy}>{busy ? 'Saving…' : 'Save changes'}</button>
                <button type="button" className="pill ghost" onClick={() => setEditOrg(null)}>Cancel</button>
              </div>
            </form>
          )}

          <div tabIndex={0} role="region" aria-label="Organizations" className="table">
            <table>
              <thead><tr><th scope="col">Name</th><th scope="col">Plan</th><th scope="col">Credits</th><th scope="col">Members / Sites</th><th scope="col">Status</th><th scope="col">Actions</th></tr></thead>
              <tbody>
                {filteredOrgs.map(o => (
                  <tr key={o.id}>
                    <td><b>{o.name}</b></td>
                    <td>{o.plan_code}</td>
                    <td>{o.credits_balance} ({o.credits_reserved} res)</td>
                    <td>{o.members} / {o.assets}</td>
                    <td>{o.suspended ? 'Suspended' : 'Active'}</td>
                    <td className="admin-actions">
                      <button type="button" className="mini" onClick={() => { setEditOrg(o); setShowNewOrg(false); }}>Edit</button>
                      <button type="button" className="mini" onClick={() => grantCredits(o.id, 20)}>+20</button>
                      <button type="button" className="mini" onClick={() => toggle('organizations', o.id, o.suspended)}>{o.suspended ? 'Unsuspend' : 'Suspend'}</button>
                      {o.id !== me.org_id && (
                        <button type="button" className="mini danger" onClick={() => setConfirmDelete({ kind: 'organizations', id: o.id, label: o.name })}>Delete</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ---------- TAB 3: USERS CRUD ---------- */}
      {tab === 'users' && (
        <div className="block" style={{ maxWidth: '100%' }}>
          <div className="admin-bar">
            <input className="admin-search" placeholder="Search users by name or email…" value={userSearch} onChange={e => setUserSearch(e.target.value)} aria-label="Search users" />
            <button type="button" className="pill" onClick={() => { setShowNewUser(!showNewUser); setEditUser(null); }}>{showNewUser ? 'Close form' : '+ New user'}</button>
          </div>

          {showNewUser && (
            <form className="admin-card form" onSubmit={createUser}>
              <h3>Create user</h3>
              <div className="three-col">
                <label>Full name<input name="name" required /></label>
                <label>Email<input name="email" type="email" required /></label>
                <label>Password (12+ chars)<input name="password" type="password" required minLength={12} /></label>
              </div>
              <div className="three-col">
                <label>Existing organization
                  <select name="organization_id" defaultValue="">
                    <option value="">Create new org below</option>
                    {orgs.map(o => <option key={o.id} value={o.id}>{o.name}</option>)}
                  </select>
                </label>
                <label>Or new organization name<input name="org_name" placeholder="New Org Ltd" /></label>
                <label>Role
                  <select name="role" defaultValue="owner">
                    <option value="owner">Owner</option>
                    <option value="security_admin">Security Admin</option>
                    <option value="analyst">Analyst</option>
                    <option value="viewer">Viewer</option>
                  </select>
                </label>
              </div>
              <div className="admin-actions">
                <label className="check"><input name="verified" type="checkbox" defaultChecked /> Email verified</label>
                <label className="check"><input name="is_superadmin" type="checkbox" /> Platform superadmin</label>
              </div>
              <button type="submit" className="pill" disabled={busy}>{busy ? 'Creating…' : 'Create user'}</button>
            </form>
          )}

          {editUser && (
            <form className="admin-card form" onSubmit={saveUser}>
              <h3>Edit user: {editUser.email}</h3>
              <div className="three-col">
                <label>Name<input name="name" required defaultValue={editUser.name} /></label>
                <label>Email<input name="email" type="email" required defaultValue={editUser.email} /></label>
                <label>New password (leave blank to keep)<input name="new_password" type="password" minLength={12} /></label>
              </div>
              <div className="two-col">
                <label>Organization
                  <select name="organization_id" defaultValue={editUser.organization_id || ''}>
                    <option value="">Keep current</option>
                    {orgs.map(o => <option key={o.id} value={o.id}>{o.name}</option>)}
                  </select>
                </label>
                <label>Role
                  <select name="role" defaultValue={editUser.role || 'analyst'}>
                    <option value="owner">Owner</option>
                    <option value="security_admin">Security Admin</option>
                    <option value="analyst">Analyst</option>
                    <option value="viewer">Viewer</option>
                  </select>
                </label>
              </div>
              <div className="admin-actions">
                <label className="check"><input name="verified" type="checkbox" defaultChecked={editUser.verified} /> Email verified</label>
                <label className="check"><input name="is_superadmin" type="checkbox" defaultChecked={editUser.is_superadmin} disabled={editUser.id === me.id} /> Superadmin</label>
                <label className="check"><input name="reset_2fa" type="checkbox" /> Reset 2FA</label>
              </div>
              <div className="admin-actions">
                <button type="submit" className="pill" disabled={busy}>{busy ? 'Saving…' : 'Save user'}</button>
                <button type="button" className="pill ghost" onClick={() => setEditUser(null)}>Cancel</button>
              </div>
            </form>
          )}

          <div tabIndex={0} role="region" aria-label="Users" className="table">
            <table>
              <thead><tr><th scope="col">Name</th><th scope="col">Email</th><th scope="col">Organization</th><th scope="col">2FA</th><th scope="col">Status</th><th scope="col">Actions</th></tr></thead>
              <tbody>
                {filteredUsers.map(u => (
                  <tr key={u.id}>
                    <td><b>{u.name}</b> {u.is_superadmin ? <span className="badge">Admin</span> : ''}</td>
                    <td>{u.email}</td>
                    <td>{u.organization_name || '—'} {u.role ? `(${u.role})` : ''}</td>
                    <td>{u.totp_enabled ? 'On' : 'Off'}</td>
                    <td>{u.suspended ? 'Suspended' : u.verified ? 'Verified' : 'Unverified'}</td>
                    <td className="admin-actions">
                      <button type="button" className="mini" onClick={() => { setEditUser(u); setShowNewUser(false); }}>Edit</button>
                      {u.id !== me.id && (
                        <>
                          <button type="button" className="mini" onClick={() => toggle('users', u.id, u.suspended)}>{u.suspended ? 'Unsuspend' : 'Suspend'}</button>
                          <button type="button" className="mini danger" onClick={() => setConfirmDelete({ kind: 'users', id: u.id, label: u.email })}>Delete</button>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ---------- TAB 4: WEBSITES / ASSETS CRUD ---------- */}
      {tab === 'assets' && (
        <div className="block" style={{ maxWidth: '100%' }}>
          <div className="admin-bar">
            <input className="admin-search" placeholder="Search websites or org…" value={assetSearch} onChange={e => setAssetSearch(e.target.value)} aria-label="Search websites" />
            <button type="button" className="pill" onClick={() => { setShowNewAsset(!showNewAsset); setEditAsset(null); }}>{showNewAsset ? 'Close form' : '+ Add website'}</button>
          </div>

          {showNewAsset && (
            <form className="admin-card form" onSubmit={createAsset}>
              <h3>Add website</h3>
              <div className="three-col">
                <label>Organization
                  <select name="organization_id" required defaultValue={orgs[0]?.id || ''}>
                    {orgs.map(o => <option key={o.id} value={o.id}>{o.name}</option>)}
                  </select>
                </label>
                <label>Hostname<input name="hostname" required placeholder="app.example.com" /></label>
                <label>Environment
                  <select name="environment" defaultValue="production">
                    <option value="production">Production</option>
                    <option value="staging">Staging</option>
                  </select>
                </label>
              </div>
              <div className="admin-actions">
                <label className="check"><input name="verified" type="checkbox" defaultChecked /> Mark ownership verified</label>
                <label className="check"><input name="auto_authorize" type="checkbox" /> Auto-authorize quick &amp; standard scans (30d)</label>
              </div>
              <button type="submit" className="pill" disabled={busy}>{busy ? 'Adding…' : 'Add website'}</button>
            </form>
          )}

          {editAsset && (
            <form className="admin-card form" onSubmit={saveAsset}>
              <h3>Edit website: {editAsset.hostname}</h3>
              <div className="two-col">
                <label>Hostname<input name="hostname" required defaultValue={editAsset.hostname} /></label>
                <label>Environment
                  <select name="environment" defaultValue={editAsset.environment}>
                    <option value="production">Production</option>
                    <option value="staging">Staging</option>
                  </select>
                </label>
              </div>
              <label className="check"><input name="verified" type="checkbox" defaultChecked={editAsset.verified} /> Ownership verified</label>
              <div className="admin-actions">
                <button type="submit" className="pill" disabled={busy}>{busy ? 'Saving…' : 'Save website'}</button>
                <button type="button" className="pill ghost" onClick={() => setEditAsset(null)}>Cancel</button>
              </div>
            </form>
          )}

          <div tabIndex={0} role="region" aria-label="All websites" className="table">
            <table>
              <thead><tr><th scope="col">Hostname</th><th scope="col">Organization</th><th scope="col">Env</th><th scope="col">Scans</th><th scope="col">Status</th><th scope="col">Actions</th></tr></thead>
              <tbody>
                {filteredAssets.map(a => (
                  <tr key={a.id}>
                    <td><b>{a.hostname}</b></td>
                    <td>{a.organization_name}</td>
                    <td>{a.environment}</td>
                    <td>{a.scans}</td>
                    <td>{a.suspended ? 'Suspended' : a.verified ? 'Verified' : 'Pending'}</td>
                    <td className="admin-actions">
                      <button type="button" className="mini" onClick={() => { setEditAsset(a); setShowNewAsset(false); }}>Edit</button>
                      <button type="button" className="mini" onClick={() => toggle('assets', a.id, a.suspended)}>{a.suspended ? 'Unsuspend' : 'Suspend'}</button>
                      <button type="button" className="mini danger" onClick={() => setConfirmDelete({ kind: 'assets', id: a.id, label: a.hostname })}>Delete</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ---------- TAB 5: SCANS & FINDINGS ---------- */}
      {tab === 'scans' && (
        <div className="block" style={{ maxWidth: '100%' }}>
          <h3 style={{ marginTop: 20 }}>All platform scans</h3>
          <div tabIndex={0} role="region" aria-label="Platform scans" className="table">
            <table>
              <thead><tr><th scope="col">Website</th><th scope="col">Organization</th><th scope="col">Depth</th><th scope="col">Status</th><th scope="col">Findings</th><th scope="col">Actions</th></tr></thead>
              <tbody>
                {scans.map(s => (
                  <tr key={s.id}>
                    <td><b>{s.hostname}</b></td>
                    <td>{s.organization_name}</td>
                    <td>{s.category}</td>
                    <td>{s.status} ({s.progress}%)</td>
                    <td>{s.findings_count}</td>
                    <td className="admin-actions">
                      {['queued', 'running'].includes(s.status) && (
                        <button type="button" className="mini danger" onClick={async () => { const r = await api(`/admin/scans/${s.id}/cancel`, {}); if (r.ok) { flash('Scan cancelled.'); load(); } else flash('', r.error); }}>Cancel</button>
                      )}
                      {integrations?.supabase.configured && (
                        <button type="button" className="mini" onClick={async () => { const r = await api<{ path: string }>(`/admin/scans/${s.id}/archive`, {}); if (r.ok) { flash(`Archived PDF to Supabase: ${r.data.path}`); load(); } else flash('', r.error); }}>Archive PDF</button>
                      )}
                      <button type="button" className="mini danger" onClick={() => setConfirmDelete({ kind: 'scans', id: s.id, label: `scan ${s.id.slice(0, 8)}` })}>Delete</button>
                    </td>
                  </tr>
                ))}
                {scans.length === 0 && <tr><td colSpan={6} className="note">No scans yet.</td></tr>}
              </tbody>
            </table>
          </div>

          <h3 style={{ marginTop: 28 }}>Findings ({findings.length})</h3>
          <div tabIndex={0} role="region" aria-label="Platform findings" className="table">
            <table>
              <thead><tr><th scope="col">Finding</th><th scope="col">Website</th><th scope="col">Severity</th><th scope="col">Status</th><th scope="col">Actions</th></tr></thead>
              <tbody>
                {findings.map(f => (
                  <tr key={f.id}>
                    <td><b>{f.title}</b><br /><small className="note">{f.organization_name}</small></td>
                    <td>{f.hostname}</td>
                    <td>
                      <select
                        aria-label={`Severity for ${f.title}`}
                        value={f.severity}
                        onChange={async e => {
                          const r = await api(`/admin/findings/${f.id}`, { severity: e.target.value }, 'PATCH');
                          if (r.ok) load(); else flash('', r.error);
                        }}
                      >
                        <option value="critical">critical</option>
                        <option value="high">high</option>
                        <option value="medium">medium</option>
                        <option value="low">low</option>
                        <option value="informational">informational</option>
                      </select>
                    </td>
                    <td>
                      <select
                        aria-label={`Status for ${f.title}`}
                        value={f.status}
                        onChange={async e => {
                          const r = await api(`/admin/findings/${f.id}`, { status: e.target.value }, 'PATCH');
                          if (r.ok) load(); else flash('', r.error);
                        }}
                      >
                        <option value="open">open</option>
                        <option value="fixed">fixed</option>
                        <option value="accepted">accepted</option>
                        <option value="false_positive">false_positive</option>
                      </select>
                    </td>
                    <td className="admin-actions">
                      <button type="button" className="mini danger" onClick={() => setConfirmDelete({ kind: 'findings', id: f.id, label: f.title })}>Delete</button>
                    </td>
                  </tr>
                ))}
                {findings.length === 0 && <tr><td colSpan={5} className="note">No findings yet.</td></tr>}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ---------- TAB 6: CONTACT INBOX ---------- */}
      {tab === 'contacts' && (
        <div className="block" style={{ maxWidth: '100%' }}>
          {replyTarget && (
            <form className="admin-card form" onSubmit={sendContactReply}>
              <h3>Reply via Resend to {replyTarget.name} ({replyTarget.email})</h3>
              <p className="note">Original message: “{replyTarget.message}”</p>
              <label>Subject<input name="subject" required defaultValue={`Re: Your message to Iveraxis`} /></label>
              <label>Reply message<textarea name="message" rows={4} required /></label>
              <div className="admin-actions">
                <button type="submit" className="pill" disabled={busy}>{busy ? 'Sending…' : 'Send email reply'}</button>
                <button type="button" className="pill ghost" onClick={() => setReplyTarget(null)}>Cancel</button>
              </div>
            </form>
          )}
          <div tabIndex={0} role="region" aria-label="Contact messages" className="table">
            <table>
              <thead><tr><th scope="col">From</th><th scope="col">Message</th><th scope="col">Received</th><th scope="col">Actions</th></tr></thead>
              <tbody>
                {contacts.map(c => (
                  <tr key={c.id}>
                    <td><b>{c.name}</b><br /><small className="note">{c.email}</small></td>
                    <td style={{ maxWidth: 420 }}>{c.message}</td>
                    <td>{new Date(c.created_at + 'Z').toLocaleString('en-IN')}</td>
                    <td className="admin-actions">
                      <button type="button" className="mini" onClick={() => setReplyTarget(c)}>Reply</button>
                      <button type="button" className="mini danger" onClick={() => setConfirmDelete({ kind: 'contacts', id: c.id, label: c.email })}>Delete</button>
                    </td>
                  </tr>
                ))}
                {contacts.length === 0 && <tr><td colSpan={4} className="note">No contact messages yet.</td></tr>}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ---------- TAB 7: AUDIT LOGS ---------- */}
      {tab === 'logs' && (
        <div className="block" style={{ maxWidth: '100%' }}>
          <div className="admin-bar">
            <input className="admin-search" placeholder="Filter by action or target…" value={logFilter} onChange={e => setLogFilter(e.target.value)} aria-label="Filter audit logs" />
            <button type="button" className="mini" onClick={() => load()}>Refresh</button>
          </div>
          <div tabIndex={0} role="region" aria-label="Global audit log" className="table">
            <table>
              <thead><tr><th scope="col">When</th><th scope="col">Action</th><th scope="col">Target</th><th scope="col">Result</th><th scope="col">IP</th></tr></thead>
              <tbody>
                {filteredLogs.map(l => (
                  <tr key={l.id}>
                    <td>{new Date(l.at + 'Z').toLocaleString('en-IN')}</td>
                    <td><code>{l.action}</code></td>
                    <td>{l.target}</td>
                    <td>{l.result}</td>
                    <td>{l.ip}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
}
