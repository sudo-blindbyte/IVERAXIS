import type { Metadata } from 'next';
import Websites from '@/components/Websites';
export const metadata: Metadata = { title: 'Websites' };
export default function Page() { return <section className="page-head"><div className="wrap"><h1>Websites</h1><p className="lead">Add a website, prove you own it, then choose what we may test.</p><Websites /></div></section>; }
