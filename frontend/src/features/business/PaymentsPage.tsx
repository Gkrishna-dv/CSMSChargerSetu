import { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, RefreshCw, RotateCcw } from 'lucide-react';
import { apiFetch, dataMode } from '../../core/api/client';
import { Badge, Field, MetricCard, Modal, PageHeading, Panel, TableView } from '../../core/ui/controls';
import type { Row } from '../../data/types';

export default function PaymentsPage({ onToast }: { onToast: (msg: string) => void }) {
  const [orders, setOrders] = useState<Row[]>([]);
  const [refunds, setRefunds] = useState<Row[]>([]);
  const [recon, setRecon] = useState<Record<string, any> | null>(null);
  const [methodFilter, setMethodFilter] = useState<string>('');
  const [refundTarget, setRefundTarget] = useState<Row | null>(null);
  const [refundForm, setRefundForm] = useState({ amount_inr: '', reason: 'Customer refund', destination: 'wallet' });

  const load = useCallback(async () => {
    if (dataMode === 'mock') return;
    try {
      const [o, r, rc] = await Promise.all([
        apiFetch<Row[]>('/payments/orders'),
        apiFetch<Row[]>('/payments/refunds'),
        apiFetch<Record<string, any>>('/payments/reconciliation'),
      ]);
      setOrders(o);
      setRefunds(r);
      setRecon(rc);
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Unable to load payment records.');
    }
  }, [onToast]);

  useEffect(() => { void load(); }, [load]);

  const submitRefund = async () => {
    if (!refundTarget) return;
    try {
      await apiFetch(`/payments/orders/${encodeURIComponent(String(refundTarget.order_id))}/refund`, {
        method: 'POST',
        body: JSON.stringify({
          amount_inr: Number(refundForm.amount_inr),
          reason: refundForm.reason,
          destination: refundForm.destination,
        }),
      });
      setRefundTarget(null);
      onToast('Refund processed.');
      await load();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Refund failed.');
    }
  };

  const reconcile = async (orderId: string) => {
    try {
      await apiFetch(`/payments/orders/${encodeURIComponent(orderId)}/reconcile`, { method: 'POST' });
      onToast(`Order ${orderId} reconciled.`);
      await load();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Reconciliation failed.');
    }
  };

  const inr = (v: unknown) => `₹${Number(v || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

  return (
    <div className="page-stack">
      <PageHeading
        title="Payments, Refunds & Reconciliation"
        subtitle={`Gateway: ${recon?.gateway?.provider || 'razorpay'} (${String(recon?.gateway?.mode || 'sandbox').toUpperCase()}) · Credentials ${recon?.gateway?.credentials_configured ? 'Configured' : 'Not Configured'}`}
        actions={<button className="button button-quiet" onClick={() => void load()}><RefreshCw size={14} /> Refresh</button>}
      />

      <div className="detail-kpis">
        <MetricCard label="GROSS VERIFIED" value={inr(recon?.gross_inr)} meta={`${recon?.paid_orders || 0} paid orders`} tone="green" />
        <MetricCard label="REFUNDED" value={inr(recon?.refunded_inr)} tone="amber" />
        <MetricCard label="NET COLLECTED" value={inr(recon?.net_inr)} tone="blue" />
        <MetricCard label="RECONCILED" value={`${recon?.reconciled_orders || 0}/${recon?.paid_orders || 0}`} meta={`${recon?.unverified_orders || 0} unverified`} tone="violet" />
      </div>

      <Panel title="Enabled Payment Methods" subtitle="Supported across QR Web Checkout, Mobile App & Gateway Webhooks">
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', padding: '4px 0' }}>
          {(Array.isArray(recon?.gateway?.supported_methods)
            ? recon.gateway.supported_methods
            : ['UPI', 'Google Pay', 'PhonePe', 'Paytm', 'BHIM', 'Amazon Pay UPI', 'CRED UPI', 'Debit Card', 'Credit Card', 'Net Banking', 'Wallet']
          ).map((m: string) => (
            <button
              key={m}
              type="button"
              onClick={() => setMethodFilter((cur) => (cur === m ? '' : m))}
              style={{
                border: methodFilter === m ? '1px solid #499d73' : '1px solid var(--border)',
                background: methodFilter === m ? '#499d73' : 'rgba(148,163,184,0.08)',
                color: methodFilter === m ? '#fff' : 'var(--text)',
                borderRadius: '999px',
                padding: '5px 12px',
                fontSize: '12px',
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              {m}
            </button>
          ))}
          {methodFilter && (
            <button type="button" className="button button-quiet" onClick={() => setMethodFilter('')} style={{ padding: '4px 10px', fontSize: '12px' }}>
              Clear filter
            </button>
          )}
        </div>
      </Panel>

      <Panel title="Payment Transactions" subtitle={methodFilter ? `Filtered by method: ${methodFilter}` : 'All verified and pending payment orders'}>
        <TableView
          columns={[
            { key: 'order_id', label: 'ORDER ID' },
            { key: 'charger_id', label: 'CHARGER' },
            { key: 'mobile', label: 'CUSTOMER' },
            { key: 'payment_method', label: 'METHOD' },
            { key: 'gateway_mode', label: 'MODE', render: (v) => <Badge tone={v === 'production' ? 'green' : 'amber'}>{String(v)}</Badge> },
            { key: 'amount_inr', label: 'AMOUNT', align: 'right', render: (v) => inr(v) },
            { key: 'refunded_amount_inr', label: 'REFUNDED', align: 'right', render: (v) => inr(v) },
            { key: 'payment_status', label: 'STATUS', render: (v) => <Badge tone={v === 'Paid' ? 'green' : v === 'VerificationFailed' ? 'red' : 'amber'}>{String(v)}</Badge> },
            { key: 'reconciled', label: 'RECON', render: (v) => <Badge tone={v ? 'green' : 'neutral'}>{v ? 'Yes' : 'No'}</Badge> },
            {
              key: 'actions',
              label: 'ACTIONS',
              render: (_v, r) => (
                <div style={{ display: 'flex', gap: '6px' }}>
                  {['Paid', 'PartiallyRefunded'].includes(String(r.payment_status)) && (
                    <button className="button button-quiet table-action" onClick={() => { setRefundForm({ amount_inr: String(Number(r.amount_inr || 0) - Number(r.refunded_amount_inr || 0)), reason: 'Customer refund', destination: 'wallet' }); setRefundTarget(r); }}>
                      <RotateCcw size={12} /> Refund
                    </button>
                  )}
                  {['Paid', 'PartiallyRefunded', 'Refunded'].includes(String(r.payment_status)) && !r.reconciled && (
                    <button className="button button-quiet table-action" onClick={() => void reconcile(String(r.order_id))}>
                      <CheckCircle2 size={12} /> Reconcile
                    </button>
                  )}
                </div>
              ),
            },
          ]}
          rows={methodFilter ? orders.filter((o) => String(o.payment_method || '') === methodFilter) : orders}
          pageSize={15}
          empty="No payment orders recorded yet."
        />
      </Panel>

      <Panel title="Refund Ledger">
        <TableView
          columns={[
            { key: 'refund_id', label: 'REFUND ID' },
            { key: 'order_id', label: 'ORDER ID' },
            { key: 'amount_inr', label: 'AMOUNT', render: (v) => inr(v) },
            { key: 'destination', label: 'DESTINATION' },
            { key: 'status', label: 'STATUS', render: (v) => <Badge tone={v === 'Processed' ? 'green' : 'amber'}>{String(v)}</Badge> },
            { key: 'reason', label: 'REASON' },
          ]}
          rows={refunds}
          empty="No refunds issued."
        />
      </Panel>

      {refundTarget && (
        <Modal
          title={`Refund ${String(refundTarget.order_id)}`}
          onClose={() => setRefundTarget(null)}
          footer={<><button className="button button-quiet" onClick={() => setRefundTarget(null)}>Cancel</button><button className="button button-primary" onClick={() => void submitRefund()}>Process Refund</button></>}
        >
          <div className="form-grid">
            <Field label="Refund Amount (₹)"><input type="number" step="0.01" value={refundForm.amount_inr} onChange={(e) => setRefundForm({ ...refundForm, amount_inr: e.target.value })} /></Field>
            <Field label="Destination">
              <select value={refundForm.destination} onChange={(e) => setRefundForm({ ...refundForm, destination: e.target.value })}>
                <option value="wallet">Customer Wallet (Instant)</option>
                <option value="gateway">Original Gateway</option>
              </select>
            </Field>
            <Field label="Reason"><input value={refundForm.reason} onChange={(e) => setRefundForm({ ...refundForm, reason: e.target.value })} /></Field>
          </div>
        </Modal>
      )}
    </div>
  );
}
