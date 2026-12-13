import { Suspense } from 'react';
import type { Metadata } from 'next';
import AcceptInvite from '@/components/AcceptInvite';
export const metadata: Metadata = { title: 'Accept invitation' };
export default function Page() {
  return (
    <section className="page-head">
      <div className="wrap narrow">
        <h1>Join your team</h1>
        <p className="lead">Complete your account details to accept this Iveraxis invitation.</p>
        <Suspense fallback={<p className="lead">Loading…</p>}>
          <AcceptInvite />
        </Suspense>
      </div>
    </section>
  );
}
