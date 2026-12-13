import type { Metadata } from 'next';
import Reveal from '@/components/Reveal';
export const metadata: Metadata = { title: 'Documentation' };

export default function Docs() {
  return (
    <>
      <section className="page-head"><div className="wrap">
        <Reveal><h1>Documentation</h1><p className="lead">How to prepare a website for scanning and read the results.</p></Reveal>
      </div></section>
      <section className="band"><div className="wrap prose">
        <Reveal><h2 id="verify">Verify your domain</h2>
        <p>Choose one method. Verification proves you control the domain. It does not yet allow any test.</p>
        <h3>DNS TXT record</h3>
        <p>Add a TXT record at <code>_iveraxis.yourdomain.com</code> with the token shown in your dashboard.</p>
        <h3>File on your website</h3>
        <p>Publish the token at <code>https://yourdomain.com/.well-known/iveraxis-verify.txt</code>. The file must load over HTTPS.</p></Reveal>
        <Reveal><h2 id="authorize">Authorize a scan</h2>
        <p>For each website you choose the hosts and paths in scope, the scan types allowed, the intensity, a time window, paths to exclude and an expiry date. Advanced scans need an extra approval. You can revoke an authorization at any time.</p></Reveal>
        <Reveal><h2 id="severity">Severity and confidence</h2>
        <p>Severity says how serious a weakness would be: Critical, High, Medium, Low or Informational. Confidence says how sure the scanner is. They are shown separately, so an uncertain finding is never made to look critical.</p></Reveal>
        <Reveal><h2 id="limits">What a scan cannot tell you</h2>
        <p>Automated scans find common weaknesses. They are not a human-led penetration test, and a clean result does not mean a website is completely secure.</p></Reveal>
      </div></section>
    </>
  );
}
