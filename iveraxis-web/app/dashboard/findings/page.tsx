import { Suspense } from 'react';
import type { Metadata } from 'next';
import Findings from '@/components/Findings';
export const metadata: Metadata = { title: 'Findings' };
export default function Page() {
  return (
    <section className="page-head">
      <div className="wrap">
        <h1>Findings</h1>
        <p className="lead">Review discovered weaknesses, mark fixed or accepted items, and keep notes for your team.</p>
        <Suspense fallback={<p className="lead">Loading…</p>}>
          <Findings />
        </Suspense>
      </div>
    </section>
  );
}
