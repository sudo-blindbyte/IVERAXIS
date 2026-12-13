import type { Metadata } from 'next';
export const metadata: Metadata = { title: 'Privacy policy' };
const SECURITY_EMAIL = process.env.NEXT_PUBLIC_SECURITY_EMAIL || 'security@iveraxis.com';

export default function Privacy() {
  return (
    <section className="page-head"><div className="wrap prose">
      <h1>Privacy policy</h1>
      <p className="lead">Draft pending formal legal sign-off.</p>
      <h2>What we store</h2><p>Your account details, your organization, the websites you register, scan results and reports, and an audit log of important actions.</p>
      <h2>What we do not store</h2><p>We do not store plaintext passwords. We do not put secrets or tokens in logs.</p>
      <h2>Isolation</h2><p>Each organization&apos;s data is kept separate from every other organization&apos;s.</p>
      <h2>Retention and deletion</h2><p>Scan artifacts are kept for a limited, configurable time. You can ask for your account and data to be deleted.</p>
      <h2>Contact</h2><p>Questions about your data or security can be sent through the contact page or to <a className="under" href={`mailto:${SECURITY_EMAIL}`}>{SECURITY_EMAIL}</a>.</p>
    </div></section>
  );
}
