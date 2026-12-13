import type { Metadata } from 'next';
export const metadata: Metadata = { title: 'Terms of service' };
export default function Terms() {
  return (
    <section className="page-head"><div className="wrap prose">
      <h1>Terms of service</h1>
      <p className="lead">Draft for legal review. Not yet in force.</p>
      <h2>Authorized use only</h2><p>You may scan only websites you own or have written permission to test. You must verify each domain and authorize each scan scope in the product.</p>
      <h2>No harmful testing</h2><p>You may not use Iveraxis to test third-party systems, cause outages, or attempt to bypass the scope limits we enforce.</p>
      <h2>Automated results</h2><p>Reports come from automated tools. They are not a penetration test, and we do not promise that a website is secure or that every weakness is found.</p>
      <h2>Plans and credits</h2><p>Plans, scan limits and credits are described on the pricing page. Prices may change with notice.</p>
      <h2>Suspension</h2><p>We may suspend an account that breaks these terms or targets systems it is not authorized to test.</p>
    </div></section>
  );
}
