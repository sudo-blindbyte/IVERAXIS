import type { Metadata } from 'next';
import Settings from '@/components/Settings';
export const metadata: Metadata = { title: 'Account settings' };
export default function Page() {
  return (
    <section className="page-head">
      <div className="wrap">
        <h1>Account settings</h1>
        <p className="lead">Manage your profile, password, two-factor authentication, and active sessions.</p>
        <Settings />
      </div>
    </section>
  );
}
