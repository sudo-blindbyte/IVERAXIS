import type { Metadata } from 'next';
import Link from 'next/link';
import LoginForm from '@/components/LoginForm';

export const metadata: Metadata = { title: 'Sign in' };

export default function Login() {
  return <section className="page-head"><div className="wrap narrow"><h1>Sign in</h1><LoginForm /><p className="alt">New here? <Link href="/register">Create an account</Link></p></div></section>;
}
