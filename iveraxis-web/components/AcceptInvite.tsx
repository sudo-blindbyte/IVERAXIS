'use client';
import { useState } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { api } from '@/lib/api';

export default function AcceptInvite() {
  const token = useSearchParams().get('token') || '';
  const [msg, setMsg] = useState('');
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); setBusy(true); setMsg('');
    const f = new FormData(e.currentTarget);
    const r = await api<{ message: string }>('/team/accept', {
      token,
      name: String(f.get('name') || '') || undefined,
      password: String(f.get('password') || '') || undefined,
    });
    setBusy(false);
    if (r.ok) { setDone(true); setMsg(r.data.message); } else setMsg(r.error);
  }

  if (!token) return <p className="err">No invitation token found in this link.</p>;
  if (done) return <p className="lead" role="status">{msg} <Link href="/login" className="under">Sign in →</Link></p>;

  return (
    <form className="form" onSubmit={submit}>
      <label htmlFor="acc-name">Your name<input id="acc-name" name="name" required autoComplete="name" /></label>
      <label htmlFor="acc-pw">Choose a password (12+ characters)<input id="acc-pw" name="password" type="password" required minLength={12} autoComplete="new-password" /></label>
      <button className="pill" type="submit" disabled={busy}>{busy ? 'Joining…' : 'Accept invitation'}</button>
      <p role="alert">{msg}</p>
    </form>
  );
}
