'use client';
import { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { api, type Me } from '@/lib/api';
import DashboardNav from './DashboardNav';

type Member = { user_id: string; name: string; email: string; role: string; totp_enabled: boolean; suspended: boolean };
type Invite = { id: string; email: string; role: string; expires_at: string };
type AuditRow = { id: string; user_id: string | null; action: string; target: string; result: string; ip: string; at: string };

export default function Team() {
  const [me, setMe] = useState<Me | null>(null);
  const [members, setMembers] = useState<Member[]>([]);
  const [invites, setInvites] = useState<Invite[]>([]);
  const [maxMembers, setMaxMembers] = useState(1);
  const [logs, setLogs] = useState<AuditRow[]>([]);
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const router = useRouter();

  const load = useCallback(async () => {
    const m = await api<Me>('/auth/me');
    if (!m.ok) { router.replace('/login'); return; }
    setMe(m.data);
    const t = await api<{ max_members: number; members: Member[]; invitations: Invite[] }>('/team');
    if (t.ok) {
      setMaxMembers(t.data.max_members);
      setMembers(t.data.members);
      setInvites(t.data.invitations);
    }
    if (m.data.role === 'owner' || m.data.role === 'security_admin') {
      const l = await api<AuditRow[]>('/audit-logs');
      if (l.ok) setLogs(l.data);
    }
  }, [router]);

  useEffect(() => { load(); }, [load]);

  async function invite(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); setErr(''); setMsg('');
    const form = e.currentTarget;
    const f = new FormData(form);
    const r = await api('/team/invite', { email: f.get('email'), role: f.get('role') });
    if (r.ok) { form.reset(); setMsg('Invitation sent.'); load(); } else setErr(r.error);
  }

  async function changeRole(userId: string, role: string) {
    const r = await api(`/team/members/${userId}`, { role }, 'PATCH');
    if (r.ok) load(); else setErr(r.error);
  }

  async function removeMember(userId: string) {
    const r = await api(`/team/members/${userId}`, undefined, 'DELETE');
    if (r.ok) load(); else setErr(r.error);
  }

  async function revokeInvite(id: string) {
    const r = await api(`/team/invitations/${id}`, undefined, 'DELETE');
    if (r.ok) load(); else setErr(r.error);
  }

  if (!me) return <p className="lead">Loading…</p>;
  const canManage = me.role === 'owner' || me.role === 'security_admin';

  return (
    <>
      <DashboardNav me={me} />
      <p className="note">Seats used: {members.length + invites.length} of {maxMembers} allowed by your {me.plan} plan.</p>
      {msg && <p role="status" className="note" style={{ color: 'var(--ok)', marginTop: 8 }}>{msg}</p>}
      <p role="alert" className="err">{err}</p>

      {canManage && (
        <form className="addbar" onSubmit={invite}>
          <label htmlFor="inv-email">Invite teammate by email<input id="inv-email" name="email" type="email" required placeholder="alex@company.com" /></label>
          <label htmlFor="inv-role">
            Role
            <select id="inv-role" name="role" defaultValue="analyst">
              <option value="security_admin">Security admin</option>
              <option value="analyst">Analyst</option>
              <option value="viewer">Viewer</option>
            </select>
          </label>
          <button className="pill" type="submit">Send invite</button>
        </form>
      )}

      <div className="block" style={{ maxWidth: '100%', marginTop: 28 }}>
        <h3>Members</h3>
        <div tabIndex={0} role="region" aria-label="Team members" className="table">
          <table>
            <thead><tr><th scope="col">Name</th><th scope="col">Email</th><th scope="col">Role</th><th scope="col">2FA</th><th scope="col">Actions</th></tr></thead>
            <tbody>
              {members.map(m => (
                <tr key={m.user_id}>
                  <td><b>{m.name}</b></td>
                  <td>{m.email}</td>
                  <td>
                    {me.role === 'owner' && m.role !== 'owner' ? (
                      <select aria-label={`Role for ${m.name}`} value={m.role} onChange={e => changeRole(m.user_id, e.target.value)}>
                        <option value="security_admin">Security admin</option>
                        <option value="analyst">Analyst</option>
                        <option value="viewer">Viewer</option>
                      </select>
                    ) : m.role}
                  </td>
                  <td>{m.totp_enabled ? 'Enabled' : 'Off'}</td>
                  <td>
                    {me.role === 'owner' && m.role !== 'owner' && (
                      <button type="button" className="mini danger" onClick={() => removeMember(m.user_id)}>Remove</button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {invites.length > 0 && (
        <div className="block" style={{ maxWidth: '100%', marginTop: 24 }}>
          <h3>Pending invitations</h3>
          <ul className="auths">
            {invites.map(i => (
              <li key={i.id}>
                <span><b>{i.email}</b> · {i.role} · expires {new Date(i.expires_at + 'Z').toLocaleDateString('en-IN')}</span>
                <button type="button" className="mini" onClick={() => revokeInvite(i.id)}>Revoke</button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {canManage && (
        <div className="block" style={{ maxWidth: '100%', marginTop: 32 }}>
          <h3>Organization audit log</h3>
          <div tabIndex={0} role="region" aria-label="Organization audit log" className="table">
            <table>
              <thead><tr><th scope="col">When</th><th scope="col">Action</th><th scope="col">Target</th><th scope="col">Result</th><th scope="col">IP</th></tr></thead>
              <tbody>
                {logs.map(l => (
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
