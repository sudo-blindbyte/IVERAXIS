'use client';
import { useCallback, useEffect, useRef, useState } from 'react';

type Profile = 'quick' | 'standard' | 'advanced';
type Finding = { at: string; s: 'High' | 'Medium' | 'Low'; c: string; t: string; d: string };

const BASE = ['Initializing scan', 'Validating authorization', 'Checking target scope', 'DNS and host discovery'];
const PROFILES: Record<Profile, string[]> = {
  quick: [...BASE, 'HTTPS and certificate checks', 'Headers and cookie checks', 'Report generation'],
  standard: [...BASE, 'Technology identification', 'TLS security assessment', 'Security configuration checks', 'Passive vulnerability detection', 'Result correlation', 'AI security analysis', 'Report generation'],
  advanced: [...BASE, 'Technology identification', 'TLS security assessment', 'Security configuration checks', 'Passive vulnerability detection', 'Expanded safe web testing', 'Approved API assessment', 'Result correlation', 'AI security analysis', 'Report generation'],
};
const FINDINGS: Finding[] = [
  { at: 'HTTPS and certificate checks|TLS security assessment', s: 'Medium', c: 'med', t: 'Old TLS version still accepted', d: 'Older protocol versions have known weaknesses. Allow only TLS 1.2 and 1.3 on your server, then run the check again.' },
  { at: 'Headers and cookie checks|Security configuration checks', s: 'Medium', c: 'med', t: 'Content-Security-Policy header missing', d: 'The browser has no list of allowed content sources. Define a policy for the resources your site needs, then recheck the response headers.' },
  { at: 'Headers and cookie checks|Security configuration checks', s: 'Low', c: 'low', t: 'Cookie without the Secure flag', d: 'The cookie could be sent over an unencrypted connection. Add Secure to the cookie and verify it in the response.' },
  { at: 'Passive vulnerability detection', s: 'High', c: 'high', t: 'Backup file publicly reachable', d: 'Backup files can reveal configuration or source code. Remove it from the web root and rotate any secrets it contained.' },
  { at: 'Approved API assessment', s: 'High', c: 'high', t: 'API has no rate limit on sign-in', d: 'Repeated password guesses are not slowed down. Add per-account and per-address limits, then retest.' },
];
const mmss = (s: number) => String((s / 60) | 0).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0');

export default function LiveScan() {
  const [prof, setProf] = useState<Profile>('quick');
  const [n, setN] = useState(0);          // current stage index
  const [sub, setSub] = useState(0);      // 0..3 ticks inside a stage
  const [status, setStatus] = useState<'Running' | 'Completed' | 'Cancelled'>('Running');
  const [found, setFound] = useState<Finding[]>([]);
  const [log, setLog] = useState<string[]>([]);
  const [run, setRun] = useState(0);      // bump to restart
  const box = useRef<HTMLDivElement>(null);
  const logEl = useRef<HTMLDivElement>(null);
  const started = useRef(false);

  const stages = PROFILES[prof];
  const sec = Math.floor((n * 4 + sub) / 2);
  const pct = Math.round(((n * 4 + sub) / (stages.length * 4)) * 100);
  const live = status === 'Running' && started.current;

  const restart = useCallback((p: Profile) => {
    started.current = true;
    setProf(p); setN(0); setSub(0); setFound([]); setStatus('Running'); setLog(['00:00  scan.started  example.com (sample)']); setRun(r => r + 1);
  }, []);

  // begin when scrolled into view
  useEffect(() => {
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { restart('quick'); io.disconnect(); } }, { threshold: .25 });
    io.observe(box.current!); return () => io.disconnect();
  }, [restart]);

  useEffect(() => {
    if (!live) return;
    const id = setInterval(() => {
      setSub(s => {
        const next = s + 1, stamp = mmss(Math.floor((n * 4 + next) / 2));
        if (s === 0) setLog(l => [...l, `${stamp}  scan.stage.started  ${stages[n]}`]);
        if (next < 4) return next;
        const hits = FINDINGS.filter(f => f.at.split('|').includes(stages[n]));
        if (hits.length) { setFound(f => [...f, ...hits]); setLog(l => [...l, ...hits.map(h => `${stamp}  scan.finding.discovered  ${h.t}`)]); }
        setLog(l => [...l, `${stamp}  scan.stage.completed  ${stages[n]}`]);
        if (n + 1 === stages.length) { setStatus('Completed'); setLog(l => [...l, `${stamp}  scan.completed  sample run`]); }
        else setN(n + 1);
        return 0;
      });
    }, 350);
    return () => clearInterval(id);
  }, [live, n, stages, run]);

  useEffect(() => { logEl.current?.scrollTo({ top: 1e6 }); }, [log]);

  const count = (s: string) => found.filter(f => f.s === s).length;
  const done = status === 'Completed';

  return (
    <div className="console" ref={box}>
      <div className="bar">
        <div className="seg">
          {(['quick', 'standard', 'advanced'] as Profile[]).map(p => (
            <button key={p} aria-pressed={prof === p} onClick={() => restart(p)}>{p[0].toUpperCase() + p.slice(1)}</button>
          ))}
        </div>
        <span className="tag">Sample replay. No website is being scanned.</span>
        <button className="pill ghost" onClick={() => (status === 'Running' ? (setStatus('Cancelled'), setLog(l => [...l, `${mmss(sec)}  scan.cancelled  stopped by you`])) : restart(prof))}>
          {status === 'Running' ? 'Cancel scan' : 'Replay'}
        </button>
      </div>
      <div className="meta"><span>Target <b>example.com</b></span><span>Status <b>{status}</b></span><span>Progress <b>{done ? 100 : pct}%</b></span><span>Elapsed <b>{mmss(sec)}</b></span></div>
      <div className="track"><i style={{ width: (done ? 100 : pct) + '%' }} /></div>
      <div className="cols">
        <div>
          <ol className="stages">
            {stages.map((s, i) => {
              const k = i < n || done ? 'done' : i === n && status === 'Running' ? 'run' : '';
              return <li key={s} className={k}>{s}<em>{k === 'done' ? 'Completed' : k === 'run' ? 'Running' : 'Pending'}</em></li>;
            })}
          </ol>
        </div>
        <div>
          <div className="counts">
            {([['High', 'high'], ['Medium', 'med'], ['Low', 'low']] as const).map(([s, c]) => <span key={s}><b style={{ color: `var(--${c})` }}>{count(s)}</b>{s}</span>)}
          </div>
          {[...found].reverse().map(f => (
            <details className="find" key={f.t}>
              <summary><span className="sev" style={{ color: `var(--${f.c})` }}>{f.s}</span><span>{f.t}</span></summary>
              <p>{f.d}</p>
            </details>
          ))}
        </div>
      </div>
      <div className="log" ref={logEl} aria-label="Sample event feed">{log.map((l, i) => <div key={i}>{l}</div>)}</div>
    </div>
  );
}
