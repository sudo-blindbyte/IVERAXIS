import type { Metadata } from 'next';
import RegisterForm from '@/components/RegisterForm';
export const metadata: Metadata = { title: 'Create account' };
export default function Register() {
  return <section className="page-head"><div className="wrap narrow"><h1>Create account</h1><p className="lead">Start with the free plan: one website and three quick checks a month.</p><RegisterForm /></div></section>;
}
