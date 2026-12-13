'use client';
import { useState } from 'react';
import { api } from '@/lib/api';

export default function ForgotForm() {
  const [msg, setMsg] = useState('');
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const r = await api<{ message: string }>('/auth/forgot-password', { email: new FormData(e.currentTarget).get('email') });
    setMsg(r.ok ? r.data.message : r.error);
  }
  return (
    <form className="form" onSubmit={submit}>
      <label htmlFor="email">Work email<input id="email" name="email" type="email" required autoComplete="email" /></label>
      <button className="pill" type="submit">Send reset link</button>
      <p role="status">{msg}</p>
    </form>
  );
}
