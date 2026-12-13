'use client';
import { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { api, type Me } from '@/lib/api';
import DashboardNav from './DashboardNav';

type PlanInfo = { code: string; name: string; max_assets: number; max_members: number; monthly_credits: number; price_inr: number; price_usd: number };
type BillingData = {
  plan: PlanInfo;
  credits: { balance: number; reserved: number; available: number };
  providers: { razorpay: boolean; stripe: boolean };
  plans: PlanInfo[];
  transactions: Array<{ id: string; delta: number; kind: string; description: string; provider: string; created_at: string }>;
};

export default function Billing() {
  const [me, setMe] = useState<Me | null>(null);
  const [data, setData] = useState<BillingData | null>(null);
  const [err, setErr] = useState('');
  const [msg, setMsg] = useState('');
  const router = useRouter();

  const load = useCallback(async () => {
    const [m, b] = await Promise.all([api<Me>('/auth/me'), api<BillingData>('/billing')]);
    if (m.status === 401) { router.replace('/login'); return; }
    if (m.ok) setMe(m.data);
    if (b.ok) setData(b.data); else setErr(b.error);
  }, [router]);

  useEffect(() => { load(); }, [load]);

  async function checkout(plan_code: string, provider: 'razorpay' | 'stripe') {
    setErr(''); setMsg('');
    const r = await api<{ checkout_url?: string; order_id?: string; amount?: number; currency?: string }>('/billing/checkout', { plan_code, provider });
    if (!r.ok) { setErr(r.error); return; }
    if (r.data.checkout_url) {
      window.location.href = r.data.checkout_url;
    } else if (r.data.order_id) {
      setMsg(`Razorpay order ${r.data.order_id} created (${r.data.currency} ${(r.data.amount || 0) / 100}). Complete payment via Razorpay checkout.`);
    }
  }

  if (!me || !data) return <p className="lead">Loading…</p>;

  return (
    <>
      <DashboardNav me={me} />
      <div className="dash-stats">
        <div className="stat-card"><small>Current plan</small><b>{data.plan.name}</b></div>
        <div className="stat-card"><small>Available credits</small><b>{data.credits.available}</b></div>
        <div className="stat-card"><small>Reserved credits</small><b>{data.credits.reserved}</b></div>
        <div className="stat-card"><small>Website limit</small><b>{data.plan.max_assets}</b></div>
      </div>

      {msg && <p role="status" className="note" style={{ color: 'var(--ok)' }}>{msg}</p>}
      <p role="alert" className="err">{err}</p>

      <div className="block" style={{ maxWidth: '100%', marginTop: 24 }}>
        <h3>Plans</h3>
        <div tabIndex={0} role="region" aria-label="Subscription plans" className="table">
          <table>
            <thead>
              <tr><th scope="col">Plan</th><th scope="col">Websites</th><th scope="col">Team seats</th><th scope="col">Monthly credits</th><th scope="col">Price</th><th scope="col">Upgrade</th></tr>
            </thead>
            <tbody>
              {data.plans.map(p => (
                <tr key={p.code} className={p.code === data.plan.code ? 'on' : ''}>
                  <td><b>{p.name}</b></td>
                  <td>{p.max_assets}</td>
                  <td>{p.max_members}</td>
                  <td>{p.monthly_credits}</td>
                  <td>{p.price_inr === 0 ? 'Free' : `₹${p.price_inr}/mo ($${p.price_usd})`}</td>
                  <td>
                    {p.code === 'free' || p.code === data.plan.code ? (
                      <span className="note">{p.code === data.plan.code ? 'Current plan' : '—'}</span>
                    ) : me.role !== 'owner' ? (
                      <span className="note">Owner only</span>
                    ) : (
                      <div className="row" style={{ marginTop: 0 }}>
                        <button type="button" className="mini" onClick={() => checkout(p.code, 'razorpay')}>Razorpay (INR)</button>
                        <button type="button" className="mini" onClick={() => checkout(p.code, 'stripe')}>Stripe (USD)</button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="block" style={{ maxWidth: '100%', marginTop: 32 }}>
        <h3>Credit ledger</h3>
        <div tabIndex={0} role="region" aria-label="Credit transactions" className="table">
          <table>
            <thead><tr><th scope="col">When</th><th scope="col">Kind</th><th scope="col">Credits</th><th scope="col">Description</th></tr></thead>
            <tbody>
              {data.transactions.map(t => (
                <tr key={t.id}>
                  <td>{new Date(t.created_at + 'Z').toLocaleString('en-IN')}</td>
                  <td>{t.kind}</td>
                  <td>{t.delta > 0 ? `+${t.delta}` : t.delta}</td>
                  <td>{t.description}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
