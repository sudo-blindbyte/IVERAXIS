import Link from 'next/link';

export default function Footer() {
  return (
    <footer className="foot">
      <div className="wrap foot-in">
        <div>
          <strong>Iveraxis</strong>
          <p>Website security you can follow, step by step.</p>
        </div>
        <div className="foot-links">
          <Link href="/product">Product</Link><Link href="/how-it-works">How it works</Link><Link href="/pricing">Pricing</Link><Link href="/security-tools">Security tools</Link><Link href="/docs">Docs</Link><Link href="/contact">Contact</Link><Link href="/terms">Terms</Link><Link href="/privacy">Privacy</Link><Link href="/responsible-disclosure">Disclosure</Link><Link href="/login">Sign in</Link>
        </div>
      </div>
      <div className="wrap fine">Iveraxis is in development. An automated scan is not a human-led penetration test, and a clean result does not mean a website is completely secure.</div>
    </footer>
  );
}
