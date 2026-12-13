import type { Metadata } from 'next';
import TokenAction from '@/components/TokenAction';
export const metadata: Metadata = { title: 'Reset password' };
export default function Page() { return <section className="page-head"><div className="wrap narrow"><h1>Reset password</h1><TokenAction mode="reset" /></div></section>; }
