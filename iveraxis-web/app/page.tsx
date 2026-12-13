import Link from 'next/link';
import Hands from '@/components/Hands';
import LiveScan from '@/components/LiveScan';
import Reveal from '@/components/Reveal';

const DEPTHS = [
  ['Quick security check', 'HTTPS, certificate, security headers, cookies, DNS indicators and common misconfigurations. Mostly passive.', '1 credit'],
  ['Standard assessment', 'Everything in Quick, plus safe crawling, passive web testing, curated templates and TLS review.', '5 credits'],
  ['Advanced assessment', 'Deeper safe testing, approved API and signed-in checks, and more evidence. Needs extra approval.', '15 credits'],
  ['Continuous monitoring', 'Scheduled checks that alert you to certificate, header and DNS changes, and to issues that come back.', 'By plan'],
];

export default function Home() {
  return (
    <>
      <section className="hero">
        <Hands />
        <div className="copy">
          <h1><span>Website security,</span>made clear.</h1>
          <p>Verify your domain, authorize a scan, and watch every check happen. Then fix what matters first.</p>
          <div className="cta"><Link className="pill" href="#live">Watch a scan</Link></div>
        </div>
        <div className="engines"><small>Scanning engines we are building on</small><div><span>OWASP ZAP</span><span>Nuclei</span><span>SSLyze</span><span>httpx</span><span>Subfinder</span><span>Nikto</span></div></div>
      </section>

      <section className="band" id="live"><div className="wrap">
        <Reveal><h2>No spinner. <span>You see the work.</span></h2>
        <p className="lead">Pick a scan type to replay what the live view will look like. Open a finding to read its explanation.</p></Reveal>
        <LiveScan />
      </div></section>

      <section className="band"><div className="wrap">
        <Reveal><h2>Choose the depth.</h2></Reveal>
        <div className="scans">
          {DEPTHS.map(([t, d, c], i) => (
            <Reveal key={t} delay={i * 60}><div><h3>{t}</h3><p>{d}</p><small>{c}</small></div></Reveal>
          ))}
        </div>
        <Reveal><p className="more"><Link href="/product">See everything we check →</Link></p></Reveal>
      </div></section>

      <section className="band end"><div className="wrap">
        <Reveal>
          <h2>Permission first. <span>Then testing.</span></h2>
          <p className="lead">Owning a domain does not authorize every test. See how verification and authorization work.</p>
          <div className="cta"><Link className="pill" href="/how-it-works">How it works</Link></div>
        </Reveal>
      </div></section>
    </>
  );
}
