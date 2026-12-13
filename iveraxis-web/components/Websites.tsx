'use client';
import { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { api, type Me } from '@/lib/api';
import DashboardNav from './DashboardNav';

type Auth = { id: string; paths: string[]; excluded_paths: string[]; categories: string[]; intensity: string; window_start: string | null; window_end: string | null; tz: string; expires_at: string; revoked: boolean; active: boolean };
type Site = { id: string; hostname: string; environment: string; status: string; verified_until: string | null; verify: { token: string; dns_name: string; file_url: string }; authorizations: Auth[] };

const LABEL: Record<string, string> = { pending_verification: 'Needs verification', authorization_pending: 'Needs authorization', authorized: 'Authorized', expired: 'Verification expired', revoked: 'Authorization revoked', suspended: 'Suspended' };
const TONE: Record<string, string> = { authorized: 'ok', authorization_pending: 'med', pending_verification: 'mute', expired: 'high', revoked: 'high', suspended: 'crit' };
const day = (iso: string) => new Date(iso + 'Z').toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });

function Copy({ text }: { text: string }) {
  const [done, setDone] = useState(false);
  async function copy() { try { await navigator.clipboard.writeText(text); setDone(true); setTimeout(() => setDone(false), 1500); } catch {} }
  return <button type="button" className="mini" onClick={copy}>{done ? 'Copied' : 'Copy'}</button>;
}

function Verify({ site, onDone }: { site: Site; onDone: () => void }) {
  const [method, setMethod] = useState<'dns' | 'file'>('dns'), [busy, setBusy] = useState(false), [err, setErr] = useState('');
  async function check() {
    setBusy(true); setErr('');
    const r = await api(`/assets/${site.id}/verify`, { method });
    setBusy(false);
    if (r.ok) onDone(); else setErr(r.error);
  }
  const v = site.verify;
  return (
    <div className="block">
      <h3>Verify ownership</h3>
      <p className="note">Choose one method. This only proves you control the website. It does not allow any test yet.</p>
      <div className="seg" role="group" aria-label="Verification method">
        <button type="button" aria-pressed={method === 'dns'} onClick={() => setMethod('dns')}>DNS record</button>
        <button type="button" aria-pressed={method === 'file'} onClick={() => setMethod('file')}>File on your site</button>
      </div>
      {method === 'dns' ? (
        <dl className="kv">
          <dt>Type</dt><dd>TXT</dd>
          <dt>Name</dt><dd><code>{v.dns_name}</code> <Copy text={v.dns_name} /></dd>
          <dt>Value</dt><dd><code>{v.token}</code> <Copy text={v.token} /></dd>
        </dl>
      ) : (
        <dl className="kv">
          <dt>Address</dt><dd><code>{v.file_url}</code> <Copy text={v.file_url} /></dd>
          <dt>Content</dt><dd><code>{v.token}</code> <Copy text={v.token} /></dd>
        </dl>
      )}
      <div className="row"><button type="button" className="pill" disabled={busy} onClick={check}>{busy ? 'Checking…' : 'Check now'}</button></div>
      <p role="alert" className="err">{err}</p>
    </div>
  );
}

function Authorize({ site, onDone }: { site: Site; onDone: () => void }) {
  const [cats, setCats] = useState<string[]>(['quick']), [err, setErr] = useState(''), [busy, setBusy] = useState(false);
  const toggle = (c: string) => setCats(x => (x.includes(c) ? x.filter(y => y !== c) : [...x, c]));
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); setBusy(true); setErr('');
    const f = new FormData(e.currentTarget);
    const lines = (k: string) => String(f.get(k) || '').split('\n').map(s => s.trim()).filter(Boolean);
    const r = await api(`/assets/${site.id}/authorizations`, {
      categories: cats, paths: lines('paths').length ? lines('paths') : ['/'], excluded_paths: lines('excluded'), intensity: f.get('intensity'),
      window_start: f.get('ws') || null, window_end: f.get('we') || null, tz: f.get('tz'), days: Number(f.get('days')), advanced_ack: f.get('ack') === 'on',
    });
    setBusy(false);
    if (r.ok) onDone(); else setErr(r.error);
  }
  return (
    <form className="block form" onSubmit={submit}>
      <h3>Allow a new scan scope</h3>
      <fieldset className="checks"><legend>Scan types</legend>
        {([['quick', 'Quick check'], ['standard', 'Standard'], ['advanced', 'Advanced']] as const).map(([c, l]) => (
          <label key={c} className="check" htmlFor={`c-${site.id}-${c}`}><input id={`c-${site.id}-${c}`} type="checkbox" checked={cats.includes(c)} onChange={() => toggle(c)} />{l}</label>
        ))}
      </fieldset>
      {cats.includes('advanced') && <label className="check" htmlFor={`ack-${site.id}`}><input id={`ack-${site.id}`} name="ack" type="checkbox" />I approve advanced testing on this website. Only the organization owner can.</label>}
      <div className="two-col">
        <label htmlFor={`p-${site.id}`}>Paths to include, one per line<textarea id={`p-${site.id}`} name="paths" rows={3} defaultValue="/" /></label>
        <label htmlFor={`x-${site.id}`}>Paths to exclude, one per line<textarea id={`x-${site.id}`} name="excluded" rows={3} placeholder="/admin" /></label>
      </div>
      <div className="three-col">
        <label htmlFor={`i-${site.id}`}>Intensity<select id={`i-${site.id}`} name="intensity" defaultValue="low"><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option></select></label>
        <label htmlFor={`d-${site.id}`}>Valid for<select id={`d-${site.id}`} name="days" defaultValue="30"><option value="7">7 days</option><option value="30">30 days</option><option value="60">60 days</option><option value="90">90 days</option></select></label>
        <label htmlFor={`z-${site.id}`}>Time zone<select id={`z-${site.id}`} name="tz" defaultValue="Asia/Kolkata"><option>Asia/Kolkata</option><option>UTC</option><option>Europe/London</option><option>America/New_York</option><option>Asia/Singapore</option></select></label>
      </div>
      <div className="two-col">
        <label htmlFor={`ws-${site.id}`}>Testing window starts, optional<input id={`ws-${site.id}`} name="ws" type="time" /></label>
        <label htmlFor={`we-${site.id}`}>Testing window ends<input id={`we-${site.id}`} name="we" type="time" /></label>
      </div>
      <div className="row"><button className="pill" type="submit" disabled={busy || !cats.length}>{busy ? 'Saving…' : 'Allow'}</button></div>
      <p role="alert" className="err">{err}</p>
    </form>
  );
}

function Site({ site, reload }: { site: Site; reload: () => void }) {
  const [open, setOpen] = useState(site.status !== 'authorized'), [confirm, setConfirm] = useState(false), [err, setErr] = useState('');
  const live = site.authorizations.filter(a => a.active);
  async function revoke(id: string) { const r = await api(`/assets/${site.id}/authorizations/${id}/revoke`, {}); if (r.ok) reload(); else setErr(r.error); }
  async function remove() { const r = await api(`/assets/${site.id}`, undefined, 'DELETE'); if (r.ok) reload(); else setErr(r.error); }
  const needsVerify = site.status === 'pending_verification' || site.status === 'expired';
  return (
    <li className="site">
      <button type="button" className="site-head" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className="host">{site.hostname}</span>
        <span className="env">{site.environment}</span>
        <span className={`status ${TONE[site.status]}`}><i />{LABEL[site.status]}</span>
      </button>
      {open && (
        <div className="site-body">
          {needsVerify ? <Verify site={site} onDone={reload} /> : (
            <>
              <p className="note">Ownership verified until {site.verified_until && day(site.verified_until)}. Verify again before then to keep scanning.</p>
              {live.length > 0 && (
                <div className="block"><h3>Active authorizations</h3>
                  <ul className="auths">{live.map(a => (
                    <li key={a.id}>
                      <span>{a.categories.join(', ')} · {a.intensity} intensity · {a.paths.join(', ')}{a.excluded_paths.length ? ` except ${a.excluded_paths.join(', ')}` : ''}{a.window_start ? ` · ${a.window_start}–${a.window_end} ${a.tz}` : ''} · until {day(a.expires_at)}</span>
                      <button type="button" className="mini" onClick={() => revoke(a.id)}>Revoke</button>
                    </li>))}
                  </ul>
                </div>
              )}
              <Authorize site={site} onDone={reload} />
            </>
          )}
          <div className="row end">
            {confirm ? <><span className="note">Remove {site.hostname} and its authorizations?</span><button type="button" className="mini danger" onClick={remove}>Remove</button><button type="button" className="mini" onClick={() => setConfirm(false)}>Keep</button></>
              : <button type="button" className="mini" onClick={() => setConfirm(true)}>Remove website</button>}
          </div>
          <p role="alert" className="err">{err}</p>
        </div>
      )}
    </li>
  );
}

export default function Websites() {
  const [me, setMe] = useState<Me | null>(null);
  const [sites, setSites] = useState<Site[] | null>(null), [err, setErr] = useState(''), [busy, setBusy] = useState(false);
  const router = useRouter();
  const load = useCallback(async () => {
    const [m, r] = await Promise.all([api<Me>('/auth/me'), api<Site[]>('/assets')]);
    if (r.status === 401 || m.status === 401) router.replace('/login');
    else {
      if (m.ok) setMe(m.data);
      if (r.ok) setSites(r.data); else setErr(r.error);
    }
  }, [router]);
  useEffect(() => { load(); }, [load]);
  async function add(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); setBusy(true); setErr('');
    const form = e.currentTarget, f = new FormData(form);
    const r = await api('/assets', { hostname: f.get('host'), environment: f.get('env') });
    setBusy(false);
    if (r.ok) { form.reset(); load(); } else setErr(r.error);
  }
  return (
    <>
      <DashboardNav me={me} />
      <form className="addbar" onSubmit={add}>
        <label htmlFor="host">Website<input id="host" name="host" required placeholder="shop.example.com" autoComplete="off" spellCheck={false} /></label>
        <label htmlFor="env">Environment<select id="env" name="env" defaultValue="production"><option value="production">Production</option><option value="staging">Staging</option></select></label>
        <button className="pill" type="submit" disabled={busy}>{busy ? 'Adding…' : 'Add website'}</button>
      </form>
      <p role="alert" className="err">{err}</p>
      {sites === null ? <p className="note">Loading…</p> : sites.length === 0 ? <p className="note">No websites yet. Add the first one above.</p> : (
        <ul className="sites">{sites.map(s => <Site key={s.id} site={s} reload={load} />)}</ul>
      )}
    </>
  );
}
