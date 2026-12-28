import { useCallback, useEffect, useState } from 'react';
import { CreditCard, History, Plus, RefreshCw } from 'lucide-react';
import { apiFetch, dataMode } from '../../core/api/client';
import { Badge, Field, Modal, PageHeading, Panel, TableView } from '../../core/ui/controls';
import type { Row } from '../../data/types';

export default function CustomersPage({ onToast }: { onToast: (msg: string) => void }) {
  const [customers, setCustomers] = useState<Row[]>([]);
  const [createOpen, setCreateOpen] = useState(false);
  const [rfidTarget, setRfidTarget] = useState<Row | null>(null);
  const [historyModal, setHistoryModal] = useState<{ customer: Row; sessions: Row[]; invoices: Row[] } | null>(null);
  const [form, setForm] = useState({ full_name: '', mobile: '', email: '', vehicle_make: '', vehicle_model: '' });
  const [rfidTag, setRfidTag] = useState('');

  const load = useCallback(async () => {
    if (dataMode === 'mock') return;
    try {
      setCustomers(await apiFetch<Row[]>('/customers'));
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Unable to load customers.');
    }
  }, [onToast]);

  useEffect(() => { void load(); }, [load]);

  const create = async () => {
    try {
      await apiFetch('/customers', { method: 'POST', body: JSON.stringify(form) });
      setCreateOpen(false);
      setForm({ full_name: '', mobile: '', email: '', vehicle_make: '', vehicle_model: '' });
      onToast('Customer profile created.');
      await load();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not create customer.');
    }
  };

  const linkRfid = async () => {
    if (!rfidTarget || !rfidTag.trim()) return;
    try {
      await apiFetch(`/customers/${rfidTarget.id}/rfid`, { method: 'POST', body: JSON.stringify({ tag: rfidTag.trim() }) });
      setRfidTarget(null);
      setRfidTag('');
      onToast('RFID tag linked to customer.');
      await load();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'RFID link failed.');
    }
  };

  const openHistory = async (id: number) => {
    try {
      setHistoryModal(await apiFetch(`/customers/${id}/history`));
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not load customer history.');
    }
  };

  return (
    <div className="page-stack">
      <PageHeading
        title="Customers"
        subtitle="EV driver profiles, linked RFID cards, wallet balances, and charging history."
        actions={
          <>
            <button className="button button-quiet" onClick={() => void load()}><RefreshCw size={14} /> Refresh</button>
            <button className="button button-primary" onClick={() => setCreateOpen(true)}><Plus size={15} /> Add Customer</button>
          </>
        }
      />

      <Panel>
        <TableView
          columns={[
            { key: 'full_name', label: 'CUSTOMER' },
            { key: 'mobile', label: 'MOBILE' },
            { key: 'email', label: 'EMAIL' },
            { key: 'vehicle_model', label: 'VEHICLE', render: (_v, r) => `${r.vehicle_make || ''} ${r.vehicle_model || '—'}`.trim() },
            { key: 'wallet_balance', label: 'WALLET', render: (v) => `₹${Number(v || 0).toFixed(2)}` },
            { key: 'rfid_tags', label: 'RFID TAGS', render: (v) => (Array.isArray(v) && v.length ? v.join(', ') : '—') },
            { key: 'sessions_count', label: 'SESSIONS' },
            { key: 'status', label: 'STATUS', render: (v) => <Badge tone={v === 'Active' ? 'green' : 'red'}>{String(v)}</Badge> },
            {
              key: 'actions',
              label: 'ACTIONS',
              render: (_v, r) => (
                <div style={{ display: 'flex', gap: '6px' }}>
                  <button className="button button-quiet table-action" onClick={() => { setRfidTag(''); setRfidTarget(r); }}><CreditCard size={12} /> Link RFID</button>
                  <button className="button button-quiet table-action" onClick={() => void openHistory(Number(r.id))}><History size={12} /> History</button>
                </div>
              ),
            },
          ]}
          rows={customers}
          empty="No customer profiles registered yet."
        />
      </Panel>

      {createOpen && (
        <Modal
          title="Register Customer"
          onClose={() => setCreateOpen(false)}
          footer={<><button className="button button-quiet" onClick={() => setCreateOpen(false)}>Cancel</button><button className="button button-primary" onClick={() => void create()}>Create</button></>}
        >
          <div className="form-grid">
            <Field label="Full Name *"><input value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></Field>
            <Field label="Mobile *"><input value={form.mobile} onChange={(e) => setForm({ ...form, mobile: e.target.value })} /></Field>
            <Field label="Email"><input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
            <Field label="Vehicle Make"><input value={form.vehicle_make} onChange={(e) => setForm({ ...form, vehicle_make: e.target.value })} /></Field>
            <Field label="Vehicle Model"><input value={form.vehicle_model} onChange={(e) => setForm({ ...form, vehicle_model: e.target.value })} /></Field>
          </div>
        </Modal>
      )}

      {rfidTarget && (
        <Modal
          title={`Link RFID to ${String(rfidTarget.full_name)}`}
          onClose={() => setRfidTarget(null)}
          footer={<><button className="button button-quiet" onClick={() => setRfidTarget(null)}>Cancel</button><button className="button button-primary" onClick={() => void linkRfid()}>Associate Tag</button></>}
        >
          <Field label="RFID Tag (max 20 chars)"><input value={rfidTag} onChange={(e) => setRfidTag(e.target.value)} placeholder="e.g. RFID-1001" /></Field>
        </Modal>
      )}

      {historyModal && (
        <Modal title={`History · ${String(historyModal.customer.full_name)}`} onClose={() => setHistoryModal(null)}>
          <TableView
            columns={[
              { key: 'transaction_id', label: 'SESSION' },
              { key: 'charger_id', label: 'CHARGER' },
              { key: 'energy_kwh', label: 'ENERGY', render: (v) => `${Number(v || 0).toFixed(3)} kWh` },
              { key: 'amount_inr', label: 'AMOUNT', render: (v) => `₹${Number(v || 0).toFixed(2)}` },
              { key: 'status', label: 'STATUS' },
            ]}
            rows={historyModal.sessions}
            empty="No sessions for this customer yet."
          />
        </Modal>
      )}
    </div>
  );
}
