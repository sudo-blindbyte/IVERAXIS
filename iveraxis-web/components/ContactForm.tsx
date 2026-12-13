'use client';
import { useState } from 'react';
import { api } from '@/lib/api';

export default function ContactForm() {
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setMsg('');
    setErr('');
    const form = e.currentTarget;
    const f = new FormData(form);
    const r = await api<{ message: string }>('/contact', {
      name: f.get('name'),
      email: f.get('email'),
      message: f.get('message'),
    });
    setBusy(false);
    if (r.ok) {
      form.reset();
      setMsg(r.data.message || 'Message received.');
    } else {
      setErr(r.error);
    }
  }

  return (
    <form className="form" onSubmit={submit}>
      <label htmlFor="n">Name<input id="n" name="name" required autoComplete="name" /></label>
      <label htmlFor="e">Email<input id="e" name="email" type="email" required autoComplete="email" spellCheck={false} /></label>
      <label htmlFor="m">How can we help?<textarea id="m" name="message" rows={5} required minLength={5} /></label>
      <button className="pill" type="submit" disabled={busy}>{busy ? 'Sending…' : 'Send message'}</button>
      {msg && <p role="status">{msg}</p>}
      {err && <p role="alert">{err}</p>}
    </form>
  );
}
