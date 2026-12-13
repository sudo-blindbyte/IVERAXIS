import type { Metadata } from 'next';
import Team from '@/components/Team';
export const metadata: Metadata = { title: 'Team & audit log' };
export default function Page() {
  return (
    <section className="page-head">
      <div className="wrap">
        <h1>Team & audit log</h1>
        <p className="lead">Invite teammates, manage roles, and inspect organization security events.</p>
        <Team />
      </div>
    </section>
  );
}
