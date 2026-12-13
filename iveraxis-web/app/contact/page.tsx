import type { Metadata } from 'next';
import ContactForm from '@/components/ContactForm';
export const metadata: Metadata = { title: 'Contact' };
export default function Contact() {
  return <section className="page-head"><div className="wrap narrow"><h1>Contact</h1><p className="lead">Questions, enterprise quotes or partnerships. We read every message.</p><ContactForm /></div></section>;
}
