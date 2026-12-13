'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { api, type Me } from '@/lib/api';
import DashboardNav from './DashboardNav';

type Site = { id: string; hostname: string; status: string };
type Scan = {
  id: string;
  asset_id: string;
  hostname: string;
  category: string;
  status: string;
  progress: number;
  stage: string;
  error: string;
  credit_cost: number;
  created_at: string;
  finished_at: string | null;
  findings: Record<string, number>;
};
type FindingRow = { id: string; title: string; severity: string; confidence: string; url: string; status: string; description: string; remediation: string };

const SEV_TONE: Record<string, string> = { critical: 'crit', high: 'high', medium: 'med', low: 'low', informational: 'mute' };

export default function Scans() {
  const [me, setMe] = useState<Me | null>(null);
  const [sites, setSites] = useState<Site[]>([]);
  const [scans, setScans] = useState<Scan[]>([]);
  const [activeId, setActiveId] = useState<string>('');
  const [activeScan, setActiveScan] = useState<Scan | null>(null);
  const [scanFindings, setScanFindings] = useState<FindingRow[]>([]);
  const [events, setEvents] = useState<string[]>([]);
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const logRef = useRef<HTMLDivElement>(null);
  const router = useRouter();
  const params = useSearchParams();

  const loadList = useCallback(async () => {
    const [m, a, s] = await Promise.all([api<Me>('/auth/me'), api<Site[]>('/assets'), api<Scan[]>('/scans')]);
    if (m.status === 401) { router.replace('/login'); return; }
    if (m.ok) setMe(m.data);
    if (a.ok) setSites(a.data);
    if (s.ok) {
      setScans(s.data);
      const q = params.get('scan');
      if (q && s.data.some(x => x.id === q)) setActiveId(q);
      else if (!activeId && s.data.length > 0) setActiveId(s.data[0].id);
    }
  }, [router, params, activeId]);

  useEffect(() => { loadList(); }, [loadList]);

  const loadDetail = useCallback(async (id: string) => {
    if (!id) return;
    const [s, f] = await Promise.all([api<Scan>(`/scans/${id}`), api<FindingRow[]>(`/scans/${id}/findings`)]);
    if (s.ok) setActiveScan(s.data);
    if (f.ok) setScanFindings(f.data);
  }, []);

  useEffect(() => {
    if (!activeId) return;
    setEvents([]);
    loadDetail(activeId);

    const es = new EventSource(`/api/scans/${activeId}/events`);
    const push = (label: string, ev: MessageEvent) => {
      try {
        const d = JSON.parse(ev.data);
        const time = d.at ? new Date(d.at + 'Z').toLocaleTimeString('en-IN', { hour12: false }) : '';
        const detail = d.stage || d.title || d.message || d.target || '';
        setEvents(prev => [...prev.slice(-150), `${time}  ${label}  ${detail}`.trim()]);
      } catch {}
    };

    const names = ['scan.created', 'scan.authorized', 'scan.started', 'scan.stage.started', 'scan.stage.completed', 'scan.progress.updated', 'scan.finding.discovered', 'scan.finding.updated', 'scan.warning', 'scan.completed', 'scan.failed', 'scan.cancelled'];
    for (const name of names) {
      es.addEventListener(name, (ev: Event) => {
        const me = ev as MessageEvent;
        if (name !== 'scan.progress.updated') push(name, me);
        loadDetail(activeId);
        if (['scan.completed', 'scan.failed', 'scan.cancelled'].includes(name)) {
          loadList();
          es.close();
        }
      });
    }
    es.onerror = () => { es.close(); };
    return () => es.close();
  }, [activeId, loadDetail, loadList]);

  useEffect(() => { logRef.current?.scrollTo({ top: 1e6 }); }, [events]);

  async function startScan(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setErr('');
    const f = new FormData(e.currentTarget);
    const key = typeof crypto !== 'undefined' && crypto.randomUUID ? crypto.randomUUID() : `k-${Date.now()}-${Math.random()}`;
    const r = await fetch('/api/scans', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key },
      credentials: 'same-origin',
      body: JSON.stringify({ asset_id: f.get('asset_id'), category: f.get('category') }),
    });
    const data = await r.json().catch(() => ({}));
    setBusy(false);
    if (r.ok) {
      setActiveId(data.id);
      loadList();
    } else {
      setErr(typeof data.detail === 'string' ? data.detail : 'Could not start scan.');
    }
  }

  async function cancelScan(id: string) {
    const r = await api(`/scans/${id}/cancel`, {});
    if (r.ok) { loadDetail(id); loadList(); } else setErr(r.error);
  }

  const authorizedSites = sites.filter(s => s.status === 'authorized');

  return (
    <>
      <DashboardNav me={me} />
      <form className="addbar" onSubmit={startScan}>
        <label htmlFor="scan-site">
          Website
          <select id="scan-site" name="asset_id" required disabled={authorizedSites.length === 0}>
            {authorizedSites.length === 0 ? (
              <option value="">No authorized websites yet</option>
            ) : (
              authorizedSites.map(s => <option key={s.id} value={s.id}>{s.hostname}</option>)
            )}
          </select>
        </label>
        <label htmlFor="scan-cat">
          Scan depth
          <select id="scan-cat" name="category" defaultValue="quick">
            <option value="quick">Quick check (1 credit)</option>
            <option value="standard">Standard assessment (5 credits)</option>
          </select>
        </label>
        <button className="pill" type="submit" disabled={busy || authorizedSites.length === 0}>
          {busy ? 'Starting…' : 'Start scan'}
        </button>
      </form>
      {authorizedSites.length === 0 && (
        <p className="note" style={{ marginTop: 10 }}>
          Verify and authorize a website on the <Link href="/dashboard/websites" className="under">Websites page</Link> before running a scan.
        </p>
      )}
      <p role="alert" className="err">{err}</p>

      {activeScan && (
        <div className="console" style={{ marginTop: 24 }}>
          <div className="bar">
            <div>
              <strong>{activeScan.hostname}</strong> · <span style={{ textTransform: 'capitalize' }}>{activeScan.category}</span>
            </div>
            <div className="row" style={{ marginTop: 0 }}>
              {['queued', 'running'].includes(activeScan.status) && (
                <button type="button" className="mini danger" onClick={() => cancelScan(activeScan.id)}>Cancel scan</button>
              )}
              <a className="mini" href={`/api/scans/${activeScan.id}/report`} download>Download PDF</a>
              <Link className="mini" href={`/dashboard/findings?scan_id=${activeScan.id}`}>Manage findings</Link>
            </div>
          </div>
          <div className="meta">
            <span>Status <b>{activeScan.status}</b></span>
            <span>Progress <b>{activeScan.progress}%</b></span>
            <span>Stage <b>{activeScan.stage || 'Waiting for worker'}</b></span>
          </div>
          <div className="track"><i style={{ width: `${activeScan.progress}%` }} /></div>
          {activeScan.error && <p className="err" style={{ padding: '0 20px 12px' }}>{activeScan.error}</p>}
          <div className="cols">
            <div>
              <h3 style={{ marginBottom: 10 }}>Findings ({scanFindings.length})</h3>
              {scanFindings.length === 0 ? (
                <p className="note">No findings reported yet for this scan.</p>
              ) : (
                scanFindings.map(f => (
                  <details className="find" key={f.id}>
                    <summary>
                      <span className="sev" style={{ color: `var(--${SEV_TONE[f.severity] || 'mute'})` }}>{f.severity}</span>
                      <span>{f.title}</span>
                    </summary>
                    <p>{f.description}</p>
                    <p><b>Fix:</b> {f.remediation}</p>
                  </details>
                ))
              )}
            </div>
            <div>
              <h3 style={{ marginBottom: 10 }}>Live event log</h3>
              <div className="log" ref={logRef} style={{ borderTop: 0, height: 220, padding: 0 }}>
                {events.length === 0 ? 'Waiting for events…' : events.map((l, i) => <div key={i}>{l}</div>)}
              </div>
            </div>
          </div>
        </div>
      )}

      <div className="block" style={{ maxWidth: '100%', marginTop: 36 }}>
        <h3>Scan history</h3>
        <div tabIndex={0} role="region" aria-label="Scan history" className="table">
          <table>
            <thead>
              <tr>
                <th scope="col">Website</th>
                <th scope="col">Type</th>
                <th scope="col">Status</th>
                <th scope="col">Findings</th>
                <th scope="col">Created</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {scans.map(s => {
                const total = Object.values(s.findings || {}).reduce((a, b) => a + b, 0);
                return (
                  <tr key={s.id} className={s.id === activeId ? 'on' : ''}>
                    <td><b>{s.hostname}</b></td>
                    <td>{s.category}</td>
                    <td>{s.status} ({s.progress}%)</td>
                    <td>{total}</td>
                    <td>{new Date(s.created_at + 'Z').toLocaleString('en-IN')}</td>
                    <td>
                      <button type="button" className="mini" onClick={() => setActiveId(s.id)}>Inspect</button>
                      <a className="mini" href={`/api/scans/${s.id}/report`} download>PDF</a>
                    </td>
                  </tr>
                );
              })}
              {scans.length === 0 && (
                <tr><td colSpan={6} className="note">No scans run yet.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
