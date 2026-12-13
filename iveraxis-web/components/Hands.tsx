'use client';
import { useEffect, useRef } from 'react';
import { startHands } from '@/lib/hands';

export default function Hands() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => startHands(ref.current!, { reduce: matchMedia('(prefers-reduced-motion: reduce)').matches }), []);
  return <canvas id="dots" ref={ref} aria-hidden="true" />;
}
