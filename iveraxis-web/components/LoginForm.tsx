'use client';
import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { api } from '@/lib/api';

type LoginRes = { requires_2fa?: boolean; challenge_token?: string };

export default function LoginForm() {
  const [msg, setMsg] = useState('');
  const [info, setInfo] = useState('');
  const [busy, setBusy] = useState(false);
  const [resending, setResending] = useState(false);
  const [lastEmail, setLastEmail] = useState('');
  const [challenge, setChallenge] = useState<string | null>(null);
  const router = useRouter();

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setMsg('');
    setInfo('');
    const f = new FormData(e.currentTarget);
    if (challenge) {
      const r = await api('/auth/2fa/verify', { challenge_token: challenge, code: String(f.get('code') || '').trim() });
      setBusy(false);
      if (r.ok) { router.push('/dashboard'); router.refresh(); } else setMsg(r.error);
      return;
    }
    const email = String(f.get('email') || '').trim();
    setLastEmail(email);
    const r = await api<LoginRes>('/auth/login', { email, password: f.get('pw') });
    setBusy(false);
    if (r.ok) {
      if (r.data.requires_2fa && r.data.challenge_token) {
        setChallenge(r.data.challenge_token);
        return;
      }
      router.push('/dashboard');
      router.refresh();
    } else {
      setMsg(r.error);
    }
  }

  async function resendVerification() {
    if (!lastEmail) return;
    setResending(true);
    setInfo('');
    const r = await api<{ message: string }>('/auth/resend-verification', { email: lastEmail });
    setResending(false);
    if (r.ok) setInfo(r.data.message);
    else setMsg(r.error);
  }

  if (challenge) {
    return (
      <form className="form" onSubmit={submit}>
        <p className="note">Enter the 6-digit code from your authenticator app, or a one-time recovery code.</p>
        <label htmlFor="totp-code">
          Authentication code
          <input id="totp-code" name="code" type="text" inputMode="numeric" autoComplete="one-time-code" required autoFocus />
        </label>
        <div className="row">
          <button className="pill" type="submit" disabled={busy}>{busy ? 'Verifying…' : 'Verify & sign in'}</button>
          <button className="pill ghost" type="button" onClick={() => { setChallenge(null); setMsg(''); }}>Back</button>
        </div>
        <p role="alert">{msg}</p>
      </form>
    );
  }

  return (
    <form className="form" onSubmit={submit}>
      <label htmlFor="email">Work email<input id="email" name="email" type="email" required autoComplete="email" spellCheck={false} /></label>
      <label htmlFor="pw">Password<input id="pw" name="pw" type="password" required autoComplete="current-password" /></label>
      <button className="pill" type="submit" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
      <p role="alert">{msg}</p>
      {msg.toLowerCase().includes('confirm your email') && lastEmail && (
        <div className="row" style={{ marginTop: 0 }}>
          <button type="button" className="mini" disabled={resending} onClick={resendVerification}>
            {resending ? 'Sending…' : 'Resend confirmation link'}
          </button>
        </div>
      )}
      {info && <p role="status" style={{ color: 'var(--ok)' }}>{info}</p>}
      <p className="alt"><Link href="/forgot-password">Forgot your password?</Link></p>
    </form>
  );
}
