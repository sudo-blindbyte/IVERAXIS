'use client';
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { api, type Me } from '@/lib/api';
import DashboardNav from './DashboardNav';

type Notif = { id: string; kind: string; title: string; body: string; link: string; read: boolean; created_at: string };
type ScanRow = { id: string; hostname: string; category: string; status: string; progress: number; created_at: string };

export default function Account() {
  const [me, setMe] = useState<Me | null>(null);
  const [counts, setCounts] = useState({ assets: 0, scans: 0, openFindings: 0, credits: 0 });
  const [notifs, setNotifs] = useState<{ unread_count: number; items: Notif[] }>({ unread_count: 0, items: [] });
  const [recentScans, setRecentScans] = useState<ScanRow[]>([]);
  const router = useRouter();

  const load = useCallback(async () => {
    const r = await api<Me>('/auth/me');
    if (!r.ok) { router.replace('/login'); return; }
    setMe(r.data);
    const [a, s, f, b, n] = await Promise.all([
      api<unknown[]>('/assets'),
      api<ScanRow[]>('/scans'),
      api<Array<{ status: string }>>('/findings'),
      api<{ credits: { available: number } }>('/billing'),
      api<{ unread_count: number; items: Notif[] }>('/notifications'),
    ]);
    setCounts({
      assets: a.ok ? a.data.length : 0,
      scans: s.ok ? s.data.length : 0,
      openFindings: f.ok ? f.data.filter(x => x.status === 'open').length : 0,
      credits: b.ok ? b.data.credits.available : 0,
    });
    if (s.ok) setRecentScans(s.data.slice(0, 5));
    if (n.ok) setNotifs(n.data);
  }, [router]);

  useEffect(() => { load(); }, [load]);

  async function readAll() {
    await api('/notifications/read-all', {});
    load();
  }

  async function out(all: boolean) {
    await api(all ? '/auth/logout-all' : '/auth/logout', {});
    router.replace('/login');
    router.refresh();
  }

  if (!me) return <p className="lead">Loading…</p>;

  return (
    <>
      <DashboardNav me={me} />
      <p className="lead">
        Signed in as <b>{me.name}</b> ({me.email}). Organization: <b>{me.org}</b> ({me.role}, {me.plan} plan).
        {!me.totp_enabled && <> · <Link href="/dashboard/settings" className="under">Enable 2FA</Link></>}
      </p>

      <div className="dash-stats">
        <Link href="/dashboard/websites" className="stat-card"><small>Websites</small><b>{counts.assets}</b></Link>
        <Link href="/dashboard/scans" className="stat-card"><small>Recent scans</small><b>{counts.scans}</b></Link>
        <Link href="/dashboard/findings" className="stat-card"><small>Open findings</small><b>{counts.openFindings}</b></Link>
        <Link href="/dashboard/billing" className="stat-card"><small>Available credits</small><b>{counts.credits}</b></Link>
      </div>

      <div className="dash-cols">
        <div className="block">
          <div className="block-head">
            <h3>Notifications {notifs.unread_count > 0 && <span className="badge">{notifs.unread_count}</span>}</h3>
            {notifs.unread_count > 0 && <button type="button" className="mini" onClick={readAll}>Mark all read</button>}
          </div>
          {notifs.items.length === 0 ? (
            <p className="note">No notifications yet. Alerts appear here when scans finish or find critical issues.</p>
          ) : (
            <ul className="auths">
              {notifs.items.slice(0, 6).map(n => (
                <li key={n.id} style={{ opacity: n.read ? 0.65 : 1 }}>
                  <div>
                    <strong>{n.title}</strong>
                    <div className="note">{n.body}</div>
                  </div>
                  {n.link && <Link href={n.link} className="mini">Open</Link>}
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="block">
          <div className="block-head">
            <h3>Recent scans</h3>
            <Link href="/dashboard/scans" className="mini">Run a scan</Link>
          </div>
          {recentScans.length === 0 ? (
            <p className="note">No scans yet. <Link href="/dashboard/websites" className="under">Verify and authorize a website</Link> first.</p>
          ) : (
            <ul className="auths">
              {recentScans.map(s => (
                <li key={s.id}>
                  <span><b>{s.hostname}</b> · {s.category} · {s.status}</span>
                  <Link href={`/dashboard/scans?scan=${s.id}`} className="mini">View</Link>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      <div className="row">
        <button type="button" className="pill ghost" onClick={() => out(false)}>Sign out</button>
        <button type="button" className="pill ghost" onClick={() => out(true)}>Sign out everywhere</button>
      </div>
    </>
  );
}
