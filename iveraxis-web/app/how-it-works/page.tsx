import type { Metadata } from 'next';
import PinnedSteps from '@/components/PinnedSteps';
import Reveal from '@/components/Reveal';

export const metadata: Metadata = { title: 'How it works' };

export default function HowItWorks() {
  return (
    <>
      <section className="page-head"><div className="wrap">
        <Reveal><h1>Permission first. <span>Then testing.</span></h1>
        <p className="lead">Owning a domain does not authorize every possible test, so each step is separate and recorded.</p></Reveal>
      </div></section>
      <section className="band"><div className="wrap"><PinnedSteps /></div></section>
    </>
  );
}
