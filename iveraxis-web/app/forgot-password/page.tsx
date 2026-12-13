import type { Metadata } from 'next';
import ForgotForm from '@/components/ForgotForm';
export const metadata: Metadata = { title: 'Forgot password' };
export default function Page() { return <section className="page-head"><div className="wrap narrow"><h1>Forgot password</h1><p className="lead">Enter your email and we will send a reset link.</p><ForgotForm /></div></section>; }
