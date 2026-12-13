'use client';
import { useCallback, useEffect, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { api, type Me } from '@/lib/api';
import DashboardNav from './DashboardNav';

type FindingSummary = {
  id: string;
  asset_id: string;
  hostname: string;
  last_scan_id: string;
  title: string;
  severity: string;
  confidence: string;
  category: string;
  url: string;
  source: string;
  description: string;
  remediation: string;
  status: string;
  first_seen: string;
  last_seen: string;
  notes_count: number;
};

type FindingDetail = FindingSummary & {
  notes: Array<{ id: string; author: string; body: string; created_at: string }>;
  history: Array<{ id: string; actor: string; from_status: string; to_status: string; note: string; at: string }>;
};

const TONE: Record<string, string> = { critical: 'crit', high: 'high', medium: 'med', low: 'low', informational: 'mute' };

export default function Findings() {
  const [me, setMe] = useState<Me | null>(null);
  const [items, setItems] = useState<FindingSummary[]>([]);
  const [selected, setSelected] = useState<FindingDetail | null>(null);
  const [statusFilter, setStatusFilter] = useState('');
  const [sevFilter, setSevFilter] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const router = useRouter();
  const params = useSearchParams();
  const scanId = params.get('scan_id') || '';

  const load = useCallback(async () => {
    const qs = new URLSearchParams();
    if (scanId) qs.set('scan_id', scanId);
    if (statusFilter) qs.set('status', statusFilter);
    if (sevFilter) qs.set('severity', sevFilter);
    const [m, f] = await Promise.all([api<Me>('/auth/me'), api<FindingSummary[]>('/findings' + (qs.toString() ? `?${qs}` : ''))]);
    if (m.status === 401) { router.replace('/login'); return; }
    if (m.ok) setMe(m.data);
    if (f.ok) setItems(f.data); else setErr(f.error);
  }, [router, scanId, statusFilter, sevFilter]);

  useEffect(() => { load(); }, [load]);

  async function openFinding(id: string) {
    const r = await api<FindingDetail>(`/findings/${id}`);
    if (r.ok) setSelected(r.data); else setErr(r.error);
  }

  async function changeStatus(id: string, status: string) {
    setBusy(true);
    setErr('');
    const r = await api<FindingDetail>(`/findings/${id}`, { status }, 'PATCH');
    setBusy(false);
    if (r.ok) { setSelected(r.data); load(); } else setErr(r.error);
  }

  async function addNote(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!selected) return;
    setBusy(true);
    setErr('');
    const form = e.currentTarget;
    const body = String(new FormData(form).get('note') || '').trim();
    const r = await api<FindingDetail>(`/findings/${selected.id}/notes`, { body });
    setBusy(false);
    if (r.ok) { form.reset(); setSelected(r.data); load(); } else setErr(r.error);
  }

  return (
    <>
      <DashboardNav me={me} />
      <search>
        <div className="addbar" style={{ marginTop: 16 }}>
          <label htmlFor="f-status">
            Status
            <select id="f-status" value={statusFilter} onChange={e => setStatusFilter(e.target.value)}>
              <option value="">All statuses</option>
              <option value="open">Open</option>
              <option value="fixed">Fixed</option>
              <option value="accepted">Risk accepted</option>
              <option value="false_positive">False positive</option>
            </select>
          </label>
          <label htmlFor="f-sev">
            Severity
            <select id="f-sev" value={sevFilter} onChange={e => setSevFilter(e.target.value)}>
              <option value="">All severities</option>
              <option value="critical">Critical</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
              <option value="informational">Informational</option>
            </select>
          </label>
        </div>
      </search>
      <p role="alert" className="err">{err}</p>

      <div className="dash-cols" style={{ marginTop: 16 }}>
        <div>
          <h3>Findings ({items.length})</h3>
          {items.length === 0 ? (
            <p className="note" style={{ marginTop: 12 }}>No findings match the current filters.</p>
          ) : (
            <ul className="sites" style={{ marginTop: 12 }}>
              {items.map(f => (
                <li key={f.id} className="site">
                  <button type="button" className="site-head" onClick={() => openFinding(f.id)}>
                    <span className="sev" style={{ color: `var(--${TONE[f.severity] || 'mute'})`, textTransform: 'uppercase' }}>{f.severity}</span>
                    <span className="host" style={{ fontSize: 15 }}>{f.title}</span>
                    <span className="env">{f.hostname} · {f.status.replace('_', ' ')}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="block">
          {!selected ? (
            <p className="note">Select a finding to review its remediation, change its status, or add team notes.</p>
          ) : (
            <div className="panel-card">
              <div className="block-head">
                <h3>{selected.title}</h3>
                <span className="badge">{selected.severity} · {selected.confidence} confidence</span>
              </div>
              <p className="note">Website: <b>{selected.hostname}</b> · Category: {selected.category} · Source: {selected.source}</p>
              <p className="note" style={{ wordBreak: 'break-all' }}>URL: <code>{selected.url}</code></p>
              <p style={{ marginTop: 8 }}>{selected.description}</p>
              <p style={{ marginTop: 8 }}><b>Remediation:</b> {selected.remediation}</p>

              <div className="row" style={{ alignItems: 'center' }}>
                <label htmlFor="set-status" style={{ display: 'flex', gap: 8, alignItems: 'center', fontSize: 13 }}>
                  Status
                  <select id="set-status" value={selected.status} disabled={busy} onChange={e => changeStatus(selected.id, e.target.value)}>
                    <option value="open">Open</option>
                    <option value="fixed">Fixed</option>
                    <option value="accepted">Risk accepted</option>
                    <option value="false_positive">False positive</option>
                  </select>
                </label>
                <a className="mini" href={`/api/scans/${selected.last_scan_id}/report`} download>Download PDF report</a>
              </div>

              <div style={{ marginTop: 20 }}>
                <h4>Notes ({selected.notes.length})</h4>
                {selected.notes.map(n => (
                  <div key={n.id} className="note-item">
                    <small>{n.author} · {new Date(n.created_at + 'Z').toLocaleString('en-IN')}</small>
                    <p>{n.body}</p>
                  </div>
                ))}
                <form className="form" style={{ marginTop: 12 }} onSubmit={addNote}>
                  <label htmlFor="finding-note">Add note<textarea id="finding-note" name="note" rows={2} required placeholder="Document fix verification or compensating control…" /></label>
                  <button className="pill" type="submit" disabled={busy}>Save note</button>
                </form>
              </div>

              {selected.history.length > 0 && (
                <div style={{ marginTop: 20 }}>
                  <h4>Status history</h4>
                  <ul className="auths">
                    {selected.history.map(h => (
                      <li key={h.id}>
                        <span>{h.actor}: {h.from_status} → {h.to_status}{h.note ? ` (${h.note})` : ''}</span>
                        <small>{new Date(h.at + 'Z').toLocaleDateString('en-IN')}</small>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </>
  );
}
