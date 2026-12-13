import type { Metadata } from 'next';
import PlanFinder from '@/components/PlanFinder';
import Reveal from '@/components/Reveal';

export const metadata: Metadata = { title: 'Pricing' };

export default function Pricing() {
  return (
    <>
      <section className="page-head"><div className="wrap">
        <Reveal><h1>Pricing <span>for small teams.</span></h1>
        <p className="lead">Proposed launch prices in INR. They may change before launch. Credit costs are estimates.</p></Reveal>
      </div></section>
      <section className="band"><div className="wrap"><PlanFinder /></div></section>
    </>
  );
}
