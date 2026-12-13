'use client';
import { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { api, type Me } from '@/lib/api';
import DashboardNav from './DashboardNav';

type SessionRow = { id: string; created_at: string; expires_at: string; user_agent: string; ip: string; current: boolean };
type LoginRow = { id: string; ok: boolean; ip: string; at: string };

export default function Settings() {
  const [me, setMe] = useState<Me | null>(null);
  const [sessions, setSessions] = useState<SessionRow[]>([]);
  const [history, setHistory] = useState<LoginRow[]>([]);
  const [setup2fa, setSetup2fa] = useState<{ secret: string; qr_svg: string } | null>(null);
  const [recovery, setRecovery] = useState<string[] | null>(null);
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const router = useRouter();

  const load = useCallback(async () => {
    const [m, s, h] = await Promise.all([
      api<Me>('/auth/me'),
      api<SessionRow[]>('/auth/sessions'),
      api<LoginRow[]>('/auth/login-history'),
    ]);
    if (m.status === 401) { router.replace('/login'); return; }
    if (m.ok) setMe(m.data);
    if (s.ok) setSessions(s.data);
    if (h.ok) setHistory(h.data);
  }, [router]);

  useEffect(() => { load(); }, [load]);

  async function saveName(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); setMsg(''); setErr('');
    const name = String(new FormData(e.currentTarget).get('name') || '');
    const r = await api<Me>('/auth/me', { name }, 'PATCH');
    if (r.ok) { setMe(r.data); setMsg('Profile updated.'); } else setErr(r.error);
  }

  async function changePw(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); setMsg(''); setErr('');
    const form = e.currentTarget;
    const f = new FormData(form);
    const r = await api<{ message: string }>('/auth/change-password', {
      current_password: f.get('cur'),
      new_password: f.get('nw'),
    });
    if (r.ok) { form.reset(); setMsg(r.data.message); load(); } else setErr(r.error);
  }

  async function start2fa() {
    setErr(''); setMsg('');
    const r = await api<{ secret: string; qr_svg: string }>('/auth/2fa/setup', {});
    if (r.ok) setSetup2fa(r.data); else setErr(r.error);
  }

  async function enable2fa(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); setErr(''); setMsg('');
    const code = String(new FormData(e.currentTarget).get('code') || '');
    const r = await api<{ message: string; recovery_codes: string[] }>('/auth/2fa/enable', { code });
    if (r.ok) { setSetup2fa(null); setRecovery(r.data.recovery_codes); setMsg(r.data.message); load(); } else setErr(r.error);
  }

  async function disable2fa(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); setErr(''); setMsg('');
    const f = new FormData(e.currentTarget);
    const r = await api<{ message: string }>('/auth/2fa/disable', { password: f.get('password'), code: f.get('code') });
    if (r.ok) { setRecovery(null); setMsg(r.data.message); load(); } else setErr(r.error);
  }

  async function revokeSession(id: string) {
    const r = await api(`/auth/sessions/${id}`, undefined, 'DELETE');
    if (r.ok) load();
  }

  if (!me) return <p className="lead">Loading…</p>;

  return (
    <>
      <DashboardNav me={me} />
      {msg && <p role="status" className="note" style={{ color: 'var(--ok)', marginTop: 12 }}>{msg}</p>}
      {err && <p role="alert" className="err">{err}</p>}

      <div className="dash-cols">
        <div className="block">
          <h3>Profile</h3>
          <form className="form" style={{ marginTop: 8 }} onSubmit={saveName}>
            <label htmlFor="s-name">Name<input id="s-name" name="name" defaultValue={me.name} required /></label>
            <label htmlFor="s-email">Email<input id="s-email" value={me.email} disabled /></label>
            <button className="pill" type="submit">Save profile</button>
          </form>

          <h3 style={{ marginTop: 28 }}>Change password</h3>
          <form className="form" style={{ marginTop: 8 }} onSubmit={changePw}>
            <label htmlFor="s-cur">Current password<input id="s-cur" name="cur" type="password" required autoComplete="current-password" /></label>
            <label htmlFor="s-nw">New password (12+ characters)<input id="s-nw" name="nw" type="password" required minLength={12} autoComplete="new-password" /></label>
            <button className="pill" type="submit">Update password</button>
          </form>
        </div>

        <div className="block">
          <h3>Two-factor authentication (TOTP)</h3>
          {me.totp_enabled ? (
            <>
              <p className="note">Two-factor authentication is <b>enabled</b> on your account.</p>
              {recovery && (
                <div className="panel-card">
                  <p><b>Save these one-time recovery codes</b> — they will not be shown again:</p>
                  <pre style={{ marginTop: 8, fontFamily: 'var(--mono)', fontSize: 13 }}>{recovery.join('\n')}</pre>
                </div>
              )}
              <form className="form" style={{ marginTop: 12 }} onSubmit={disable2fa}>
                <label htmlFor="d-pw">Current password<input id="d-pw" name="password" type="password" required /></label>
                <label htmlFor="d-code">Authenticator or recovery code<input id="d-code" name="code" required /></label>
                <button className="pill ghost" type="submit">Disable 2FA</button>
              </form>
            </>
          ) : setup2fa ? (
            <>
              <p className="note">Scan this QR code with Google Authenticator, 1Password, or Authy, then enter the 6-digit code.</p>
              <div style={{ background: '#fff', padding: 12, borderRadius: 12, width: 'fit-content' }} dangerouslySetInnerHTML={{ __html: setup2fa.qr_svg }} />
              <p className="note">Manual key: <code>{setup2fa.secret}</code></p>
              <form className="form" style={{ marginTop: 8 }} onSubmit={enable2fa}>
                <label htmlFor="e-code">6-digit code<input id="e-code" name="code" inputMode="numeric" autoComplete="one-time-code" required /></label>
                <div className="row">
                  <button className="pill" type="submit">Confirm & enable 2FA</button>
                  <button className="pill ghost" type="button" onClick={() => setSetup2fa(null)}>Cancel</button>
                </div>
              </form>
            </>
          ) : (
            <>
              <p className="note">Protect your account with an authenticator app.</p>
              <div className="row"><button className="pill" type="button" onClick={start2fa}>Set up 2FA</button></div>
            </>
          )}
        </div>
      </div>

      <div className="dash-cols" style={{ marginTop: 32 }}>
        <div className="block">
          <h3>Active sessions</h3>
          <ul className="auths">
            {sessions.map(s => (
              <li key={s.id}>
                <span>{s.current ? <b>Current session</b> : 'Session'} · {s.ip || 'unknown IP'} · {s.user_agent.slice(0, 48)}</span>
                {!s.current && <button type="button" className="mini" onClick={() => revokeSession(s.id)}>Revoke</button>}
              </li>
            ))}
          </ul>
        </div>
        <div className="block">
          <h3>Recent login activity</h3>
          <ul className="auths">
            {history.map(h => (
              <li key={h.id}>
                <span>{h.ok ? 'Signed in' : 'Failed attempt'} · {h.ip || 'unknown IP'}</span>
                <small>{new Date(h.at + 'Z').toLocaleString('en-IN')}</small>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </>
  );
}
