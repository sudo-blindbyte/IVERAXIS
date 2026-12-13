import type { Metadata } from 'next';
export const metadata: Metadata = { title: 'Responsible disclosure' };
const SECURITY_EMAIL = process.env.NEXT_PUBLIC_SECURITY_EMAIL || 'security@iveraxis.com';

export default function Disclosure() {
  return (
    <section className="page-head"><div className="wrap prose">
      <h1>Responsible disclosure</h1>
      <p className="lead">Report security vulnerabilities in Iveraxis privately to <code>{SECURITY_EMAIL}</code>.</p>
      <h2>If you find a weakness in Iveraxis</h2><p>Email <a className="under" href={`mailto:${SECURITY_EMAIL}`}>{SECURITY_EMAIL}</a> with steps to reproduce and give us reasonable time to fix it before sharing publicly.</p>
      <h2>Please do not</h2><p>Access other customers&apos; data, disrupt the service, or run tests that degrade availability.</p>
      <h2>What we will do</h2><p>Acknowledge your report within 2 business days, keep you updated on remediation, and credit you if you wish once resolved.</p>
    </div></section>
  );
}
