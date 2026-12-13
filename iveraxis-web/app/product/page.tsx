import type { Metadata } from 'next';
import Reveal from '@/components/Reveal';

export const metadata: Metadata = { title: 'Product' };

const CHECKS = [
  ['Security headers', 'Content-Security-Policy, HSTS, frame and content-type protections.'],
  ['HTTPS and TLS', 'Redirects, certificate expiry and chain, weak protocols and ciphers.'],
  ['Cookies', 'Secure, HttpOnly and SameSite flags.'],
  ['CORS', 'Overly open cross-origin rules.'],
  ['DNS records', 'SPF, DKIM, DMARC and related records.'],
  ['Exposed files', 'Directory listings, backup files and sensitive paths.'],
  ['Server disclosure', 'Version banners and debug output.'],
  ['security.txt', 'Whether researchers know where to report issues.'],
];
const PRINCIPLES = [
  ['Authorization is checked twice', 'The backend checks before a scan is queued, and the worker checks again before every request.'],
  ['Findings are real or absent', 'A result appears only after a scanner produced it. Nothing is invented to look busy.'],
  ['Severity and confidence stay separate', 'A scary score from one tool does not make a finding critical.'],
  ['The AI explains, it does not decide', 'It explains findings in plain language. It cannot authorize a scan or run commands.'],
];

export default function Product() {
  return (
    <>
      <section className="page-head"><div className="wrap">
        <Reveal><h1>What Iveraxis <span>checks.</span></h1>
        <p className="lead">A unified scanner for websites and web apps, with safe profiles and explanations you can act on.</p></Reveal>
      </div></section>

      <section className="band"><div className="wrap">
        <Reveal><h2>Configuration checks</h2></Reveal>
        <div className="grid">
          {CHECKS.map(([t, d], i) => <Reveal key={t} delay={(i % 4) * 60}><div className="cell"><h3>{t}</h3><p>{d}</p></div></Reveal>)}
        </div>
      </div></section>

      <section className="band"><div className="wrap">
        <Reveal><h2>Rules we build by.</h2></Reveal>
        <div className="grid two">
          {PRINCIPLES.map(([t, d], i) => <Reveal key={t} delay={(i % 2) * 80}><div className="cell"><h3>{t}</h3><p>{d}</p></div></Reveal>)}
        </div>
      </div></section>
    </>
  );
}
