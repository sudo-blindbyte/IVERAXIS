'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';

/** verify: runs on load with the emailed token. reset: asks for a new password first. */
export default function TokenAction({ mode }: { mode: 'verify' | 'reset' }) {
  const [token, setToken] = useState(''), [msg, setMsg] = useState(mode === 'verify' ? 'Confirming your email…' : ''), [ok, setOk] = useState(false);
  useEffect(() => {
    const t = new URLSearchParams(location.search).get('token') || '';
    setToken(t);
    if (mode === 'verify') {
      if (!t) return setMsg('This link is missing its token. Use the link from your email.');
      api<{ message: string }>('/auth/verify-email', { token: t }).then(r => { setOk(r.ok); setMsg(r.ok ? r.data.message : r.error); });
    }
  }, [mode]);
  async function reset(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const r = await api<{ message: string }>('/auth/reset-password', { token, password: new FormData(e.currentTarget).get('pw') });
    setOk(r.ok); setMsg(r.ok ? r.data.message : r.status === 422 ? 'Use a password of 12 characters or more.' : r.error);
  }
  return (
    <>
      {mode === 'reset' && !ok && (
        <form className="form" onSubmit={reset}>
          <label htmlFor="pw">New password, 12 characters or more<input id="pw" name="pw" type="password" required minLength={12} autoComplete="new-password" /></label>
          <button className="pill" type="submit">Change password</button>
        </form>
      )}
      <p className="lead" role="status" aria-live="polite">{msg}</p>
      {ok && <p className="alt"><Link href="/login">Go to sign in</Link></p>}
    </>
  );
}
