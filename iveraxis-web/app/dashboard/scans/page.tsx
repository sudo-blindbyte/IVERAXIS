import { Suspense } from 'react';
import type { Metadata } from 'next';
import Scans from '@/components/Scans';
export const metadata: Metadata = { title: 'Scans' };
export default function Page() {
  return (
    <section className="page-head">
      <div className="wrap">
        <h1>Scans</h1>
        <p className="lead">Run authorized checks, watch live progress, and download PDF reports.</p>
        <Suspense fallback={<p className="lead">Loading…</p>}>
          <Scans />
        </Suspense>
      </div>
    </section>
  );
}
