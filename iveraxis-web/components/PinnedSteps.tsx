'use client';
import { useEffect, useRef, useState } from 'react';

const STEPS = [
  ['Verify the domain', 'Add a DNS TXT record or place a file under your site\'s well-known path. Until you do, nothing can be scanned.', 'dns-txt  _iveraxis.example.com\n"iveraxis-verify=7f3a…c91"\nstatus  waiting for record'],
  ['Authorize the scope', 'Choose hosts, paths, scan categories, intensity, a time window and anything to exclude. Authorization has an expiry date.', 'host      example.com\npaths     /, /shop, /api/public\nexclude   /admin\nwindow    Sat 02:00–04:00 IST'],
  ['Watch the scan', 'Each stage reports as it runs. You can cancel at any time, and workers re-check authorization before every request.', 'scan.stage.started    TLS security assessment\nscan.stage.completed  Security configuration checks\nscan.finding.discovered  1 medium'],
  ['Fix and retest', 'Every finding comes with a plain explanation and a fix. After you deploy it, request a retest to confirm.', 'finding  Content-Security-Policy missing\nfix      add the header\nretest   requested'],
] as const;

/** Left column scrolls; the right panel stays pinned and swaps to the active step. */
export default function PinnedSteps() {
  const [active, setActive] = useState(0);
  const refs = useRef<(HTMLLIElement | null)[]>([]);
  useEffect(() => {
    const io = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) setActive(+(e.target as HTMLElement).dataset.i!); }), { rootMargin: '-45% 0px -45% 0px' });
    refs.current.forEach(r => r && io.observe(r));
    return () => io.disconnect();
  }, []);
  return (
    <div className="pin">
      <ol>
        {STEPS.map(([t, d], i) => (
          <li key={t} data-i={i} ref={el => { refs.current[i] = el; }} className={i === active ? 'cur' : ''}>
            <small>Step {i + 1} of {STEPS.length}</small><h3>{t}</h3><p>{d}</p>
          </li>
        ))}
      </ol>
      <div className="pin-panel" aria-hidden="true"><div className="pin-card"><pre key={active}>{STEPS[active][2]}</pre></div></div>
    </div>
  );
}
