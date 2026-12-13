'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';

const LINKS = [['/product', 'Product'], ['/how-it-works', 'How it works'], ['/pricing', 'Pricing']] as const;

export default function Nav() {
  const path = usePathname();
  const [scrolled, setScrolled] = useState(false);
  const [open, setOpen] = useState(false);
  const [signedIn, setSignedIn] = useState(false);

  useEffect(() => {
    const on = () => {
      setScrolled(scrollY > 24);
      const max = document.documentElement.scrollHeight - innerHeight;
      document.documentElement.style.setProperty('--progress', String(max > 0 ? scrollY / max : 0));
    };
    on(); addEventListener('scroll', on, { passive: true });
    return () => removeEventListener('scroll', on);
  }, []);
  useEffect(() => { setOpen(false); api('/auth/me').then(r => setSignedIn(r.ok)); }, [path]);

  function toggleTheme() {
    const r = document.documentElement;
    const dark = r.dataset.theme ? r.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
    r.dataset.theme = dark ? 'light' : 'dark';
    try { localStorage.setItem('theme', r.dataset.theme); } catch {}
  }

  return (
    <header className={'site-nav' + (scrolled ? ' scrolled' : '')}>
      <i className="progress" aria-hidden="true" />
      <nav aria-label="Main">
        <Link className="brand" href="/">
          <svg width="18" height="18" viewBox="0 0 18 18" fill="currentColor" aria-hidden="true"><path d="M1 1h4v16H1zM7 1h4l3 8-3 8H7l3-8z" /></svg>Iveraxis
        </Link>
        <div className={'links' + (open ? ' open' : '')}>
          {LINKS.map(([h, l]) => <Link key={h} href={h} className={'l' + (path === h ? ' on' : '')}>{l}</Link>)}
        </div>
        <button className="theme" onClick={toggleTheme} aria-label="Switch light or dark theme">
          <svg width="17" height="17" viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="8" fill="none" stroke="currentColor" strokeWidth="1.8" /><path d="M10 2a8 8 0 010 16z" fill="currentColor" /></svg>
        </button>
        <Link className="pill" href={signedIn ? '/dashboard' : '/login'}>{signedIn ? 'Dashboard' : 'Sign in'}</Link>
        <button className="burger" aria-label="Menu" aria-expanded={open} onClick={() => setOpen(!open)}><span /><span /></button>
      </nav>
    </header>
  );
}
