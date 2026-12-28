import { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, FileBarChart2, HandCoins, RefreshCw } from 'lucide-react';
import { apiFetch, dataMode } from '../../core/api/client';
import { Badge, Field, Modal, PageHeading, Panel, TableView } from '../../core/ui/controls';
import type { Row } from '../../data/types';

export default function PartnersSettlementsPage({ onToast }: { onToast: (msg: string) => void }) {
  const [partners, setPartners] = useState<Row[]>([]);
  const [settlements, setSettlements] = useState<Row[]>([]);
  const [report, setReport] = useState<Record<string, any> | null>(null);
  const [payTarget, setPayTarget] = useState<Row | null>(null);
  const [payoutRef, setPayoutRef] = useState('');

  const load = useCallback(async () => {
    if (dataMode === 'mock') return;
    try {
      const [p, s] = await Promise.all([apiFetch<Row[]>('/partners'), apiFetch<Row[]>('/partners/settlements')]);
      setPartners(p);
      setSettlements(s);
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not load partner settlements.');
    }
  }, [onToast]);

  useEffect(() => { void load(); }, [load]);

  const verifyPartner = async (id: number) => {
    try {
      await apiFetch(`/partners/${id}/verify`, { method: 'POST', body: JSON.stringify({ status: 'Verified' }) });
      onToast('Partner verified.');
      await load();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Verification failed.');
    }
  };

  const createSettlement = async (id: number) => {
    try {
      await apiFetch(`/partners/${id}/settlements`, { method: 'POST', body: JSON.stringify({}) });
      onToast('Partner settlement generated.');
      await load();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not create settlement.');
    }
  };

  const markPaid = async () => {
    if (!payTarget || !payoutRef.trim()) return;
    try {
      await apiFetch(`/partners/settlements/${payTarget.id}/pay`, { method: 'POST', body: JSON.stringify({ payout_reference: payoutRef.trim() }) });
      setPayTarget(null);
      setPayoutRef('');
      onToast('Settlement marked Paid.');
      await load();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not mark settlement paid.');
    }
  };

  const openReport = async (id: number) => {
    try {
      setReport(await apiFetch(`/partners/${id}/report`));
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not load report.');
    }
  };

  const inr = (v: unknown) => `₹${Number(v || 0).toFixed(2)}`;

  return (
    <div className="page-stack">
      <PageHeading
        title="Partner Performance & Settlements"
        subtitle="CPO verification, station ownership revenue sharing, commission splits, and payout settlements."
        actions={<button className="button button-quiet" onClick={() => void load()}><RefreshCw size={14} /> Refresh</button>}
      />

      <Panel title="CPO & Revenue-Sharing Partners">
        <TableView
          columns={[
            { key: 'organisation_name', label: 'PARTNER' },
            { key: 'email', label: 'EMAIL' },
            { key: 'stations_count', label: 'STATIONS' },
            { key: 'revenue_share', label: 'PARTNER SHARE', render: (v) => `${v}%` },
            { key: 'commission_percent', label: 'COMMISSION', render: (v) => `${v}%` },
            { key: 'verification_status', label: 'VERIFICATION', render: (v) => <Badge tone={v === 'Verified' ? 'green' : 'amber'}>{String(v)}</Badge> },
            {
              key: 'actions',
              label: 'ACTIONS',
              render: (_v, r) => (
                <div style={{ display: 'flex', gap: '6px' }}>
                  {r.verification_status !== 'Verified' && (
                    <button className="button button-quiet table-action" onClick={() => void verifyPartner(Number(r.id))}><CheckCircle2 size={12} /> Verify</button>
                  )}
                  <button className="button button-quiet table-action" onClick={() => void openReport(Number(r.id))}><FileBarChart2 size={12} /> Report</button>
                  {r.verification_status === 'Verified' && (
                    <button className="button button-quiet table-action" onClick={() => void createSettlement(Number(r.id))}><HandCoins size={12} /> Settle</button>
                  )}
                </div>
              ),
            },
          ]}
          rows={partners}
          empty="No partners registered yet."
        />
      </Panel>

      <Panel title="Settlement Ledger">
        <TableView
          columns={[
            { key: 'settlement_ref', label: 'REF' },
            { key: 'partner_name', label: 'PARTNER' },
            { key: 'sessions_count', label: 'SESSIONS' },
            { key: 'gross_revenue_inr', label: 'GROSS', render: (v) => inr(v) },
            { key: 'partner_share_inr', label: 'PARTNER SHARE', render: (v) => inr(v) },
            { key: 'platform_fee_inr', label: 'PLATFORM FEE', render: (v) => inr(v) },
            { key: 'status', label: 'STATUS', render: (v) => <Badge tone={v === 'Paid' ? 'green' : 'amber'}>{String(v)}</Badge> },
            { key: 'payout_reference', label: 'PAYOUT REF' },
            {
              key: 'actions',
              label: 'PAYOUT',
              render: (_v, r) =>
                r.status !== 'Paid' ? (
                  <button className="button button-quiet table-action" onClick={() => { setPayoutRef(''); setPayTarget(r); }}>Mark Paid</button>
                ) : null,
            },
          ]}
          rows={settlements}
          empty="No settlements created yet."
        />
      </Panel>

      {report && (
        <Modal title={`Partner Report · ${String(report.partner?.organisation_name)}`} onClose={() => setReport(null)}>
          <div className="spec-grid">
            <div className="spec-item"><small>Stations</small><b>{report.stations?.length || 0}</b></div>
            <div className="spec-item"><small>Chargers Online</small><b>{report.online_chargers}/{report.chargers_count}</b></div>
            <div className="spec-item"><small>Sessions</small><b>{report.sessions_count}</b></div>
            <div className="spec-item"><small>Energy</small><b>{Number(report.energy_kwh || 0).toFixed(3)} kWh</b></div>
            <div className="spec-item"><small>Gross Revenue</small><b>{inr(report.gross_revenue_inr)}</b></div>
            <div className="spec-item"><small>Partner Share ({report.revenue_share_percent}%)</small><b>{inr(report.partner_share_inr)}</b></div>
            <div className="spec-item"><small>Platform Fee</small><b>{inr(report.platform_fee_inr)}</b></div>
          </div>
        </Modal>
      )}

      {payTarget && (
        <Modal
          title={`Record Payout · ${String(payTarget.settlement_ref)}`}
          onClose={() => setPayTarget(null)}
          footer={<><button className="button button-quiet" onClick={() => setPayTarget(null)}>Cancel</button><button className="button button-primary" onClick={() => void markPaid()}>Confirm Paid</button></>}
        >
          <Field label="Bank UTR / Payout Reference *"><input value={payoutRef} onChange={(e) => setPayoutRef(e.target.value)} placeholder="e.g. UTR-NEFT-98765" /></Field>
        </Modal>
      )}
    </div>
  );
}
