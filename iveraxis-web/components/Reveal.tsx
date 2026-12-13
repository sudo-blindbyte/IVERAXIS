'use client';
import { useEffect, useRef, type ReactNode } from 'react';

/** Fades and lifts children in once they enter the viewport. Visible by default if JS or IntersectionObserver is missing. */
export default function Reveal({ children, delay = 0, as: Tag = 'div', className = '' }: { children: ReactNode; delay?: number; as?: 'div' | 'section' | 'li'; className?: string }) {
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    const el = ref.current!;
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    el.classList.add('rv');
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { el.classList.add('in'); io.disconnect(); } }, { threshold: .15 });
    io.observe(el);
    return () => io.disconnect();
  }, []);
  // @ts-expect-error polymorphic ref
  return <Tag ref={ref} className={className} style={{ transitionDelay: delay + 'ms' }}>{children}</Tag>;
}
