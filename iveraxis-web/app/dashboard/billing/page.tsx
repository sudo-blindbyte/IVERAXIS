import type { Metadata } from 'next';
import Billing from '@/components/Billing';
export const metadata: Metadata = { title: 'Billing & credits' };
export default function Page() {
  return (
    <section className="page-head">
      <div className="wrap">
        <h1>Billing & credits</h1>
        <p className="lead">Track your scan credits, upgrade plans, and inspect credit transactions.</p>
        <Billing />
      </div>
    </section>
  );
}
