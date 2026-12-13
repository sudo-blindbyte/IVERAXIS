'use client';
import { useEffect, useRef, useState } from 'react';
import Script from 'next/script';
import { api } from '@/lib/api';

declare global {
  interface Window {
    turnstile?: { render: (el: HTMLElement, opts: { sitekey: string; callback: (t: string) => void }) => void };
  }
}

export default function RegisterForm() {
  const [msg, setMsg] = useState('');
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);
  const [siteKey, setSiteKey] = useState('');
  const [captchaToken, setCaptchaToken] = useState('');
  const widgetRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api<{ turnstile_site_key?: string }>('/auth/config').then(r => {
      if (r.ok && r.data.turnstile_site_key) setSiteKey(r.data.turnstile_site_key);
    });
  }, []);

  function mountWidget() {
    if (siteKey && widgetRef.current && window.turnstile && widgetRef.current.childElementCount === 0) {
      window.turnstile.render(widgetRef.current, { sitekey: siteKey, callback: t => setCaptchaToken(t) });
    }
  }

  useEffect(() => { mountWidget(); });

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setMsg('');
    const f = new FormData(e.currentTarget);
    const r = await api<{ message: string }>('/auth/register', {
      name: f.get('name'),
      org: f.get('org'),
      email: f.get('email'),
      password: f.get('pw'),
      captcha_token: captchaToken || undefined,
    });
    setBusy(false);
    if (r.ok) setDone(true);
    else setMsg(r.status === 422 ? 'Use a valid email and a password of 12 characters or more.' : r.error);
  }

  if (done) return <p className="lead" role="status">Check your email. We sent a confirmation link. It works for 48 hours.</p>;
  return (
    <form className="form" onSubmit={submit}>
      {siteKey && <Script src="https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit" onLoad={mountWidget} />}
      <label htmlFor="name">Your name<input id="name" name="name" required autoComplete="name" /></label>
      <label htmlFor="org">Company name<input id="org" name="org" required autoComplete="organization" /></label>
      <label htmlFor="email">Work email<input id="email" name="email" type="email" required autoComplete="email" spellCheck={false} /></label>
      <label htmlFor="pw">Password, 12 characters or more<input id="pw" name="pw" type="password" required minLength={12} autoComplete="new-password" /></label>
      {siteKey && <div ref={widgetRef} />}
      <label className="check" htmlFor="ok"><input id="ok" type="checkbox" required /> I agree to the Terms and Privacy Policy, and I will only scan websites I am authorized to test.</label>
      <button className="pill" type="submit" disabled={busy}>{busy ? 'Creating…' : 'Create account'}</button>
      <p role="alert">{msg}</p>
    </form>
  );
}
