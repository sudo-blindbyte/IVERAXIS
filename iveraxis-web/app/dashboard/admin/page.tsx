import type { Metadata } from 'next';
import Admin from '@/components/Admin';
export const metadata: Metadata = { title: 'Platform admin' };
export default function Page() {
  return (
    <section className="page-head">
      <div className="wrap">
        <h1>Platform admin</h1>
        <p className="lead">Manage organizations, accounts, assets, and platform audit logs.</p>
        <Admin />
      </div>
    </section>
  );
}
