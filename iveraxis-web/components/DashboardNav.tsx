'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import type { Me } from '@/lib/api';

const ITEMS = [
  ['/dashboard', 'Overview'],
  ['/dashboard/websites', 'Websites'],
  ['/dashboard/scans', 'Scans'],
  ['/dashboard/findings', 'Findings'],
  ['/dashboard/team', 'Team & audit'],
  ['/dashboard/billing', 'Billing'],
  ['/dashboard/settings', 'Settings'],
] as const;

export default function DashboardNav({ me }: { me?: Me | null }) {
  const path = usePathname();
  return (
    <nav className="dash-nav" aria-label="Dashboard">
      {ITEMS.map(([href, label]) => (
        <Link key={href} href={href} className={'dash-link' + (path === href ? ' on' : '')}>
          {label}
        </Link>
      ))}
      {me?.is_superadmin && (
        <Link href="/dashboard/admin" className={'dash-link' + (path === '/dashboard/admin' ? ' on' : '')}>
          Admin
        </Link>
      )}
    </nav>
  );
}
