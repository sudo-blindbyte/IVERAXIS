import type { Metadata } from 'next';
import TokenAction from '@/components/TokenAction';
export const metadata: Metadata = { title: 'Confirm email' };
export default function Page() { return <section className="page-head"><div className="wrap narrow"><h1>Confirm email</h1><TokenAction mode="verify" /></div></section>; }
