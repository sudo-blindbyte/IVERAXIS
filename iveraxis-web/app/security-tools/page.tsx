import type { Metadata } from 'next';
import Reveal from '@/components/Reveal';
export const metadata: Metadata = { title: 'Security tools' };

const TOOLS = [
  ['Custom configuration checks', 'Headers, HTTPS, cookies, CORS, DNS records (DMARC), exposed files, security.txt', 'Available'],
  ['OWASP ZAP', 'Passive web application assessment (when configured on the worker)', 'Available'],
  ['Nuclei', 'Curated, reviewed vulnerability templates', 'Planned (Phase 2)'],
  ['SSLyze and testssl.sh', 'TLS protocols, ciphers and certificate chain', 'Planned (Phase 2)'],
  ['httpx, Subfinder, dnsx', 'Service discovery and passive subdomain lookup', 'Planned (Phase 2)'],
  ['Nikto', 'Web server misconfiguration checks', 'Planned (Phase 2)'],
  ['Semgrep, Gitleaks, Trivy', 'Source code, secrets and dependencies, for code you provide', 'Planned (Phase 4)'],
];

export default function Tools() {
  return (
    <>
      <section className="page-head"><div className="wrap">
        <Reveal><h1>Security tools <span>we integrate.</span></h1>
        <p className="lead">Every tool runs behind an adapter with its own scope limits and time limits. We list a tool as available only after it has been tested end to end.</p></Reveal>
      </div></section>
      <section className="band"><div className="wrap"><div className="table"><table>
        <thead><tr><th scope="col">Tool</th><th scope="col">What it does</th><th scope="col">Status</th></tr></thead>
        <tbody>{TOOLS.map(([t, d, s]) => <tr key={t}><td><b>{t}</b></td><td>{d}</td><td>{s}</td></tr>)}</tbody>
      </table></div></div></section>
    </>
  );
}
