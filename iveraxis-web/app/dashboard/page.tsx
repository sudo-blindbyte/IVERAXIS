import type { Metadata } from 'next';
import Account from '@/components/Account';
export const metadata: Metadata = { title: 'Dashboard' };
export default function Page() { return <section className="page-head"><div className="wrap"><h1>Dashboard</h1><Account /></div></section>; }
