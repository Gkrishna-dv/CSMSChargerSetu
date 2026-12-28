import { useCallback, useEffect, useMemo, useState } from 'react';
import { ArrowUpDown, Ban, CheckCircle2, Inbox, Plus, ShieldCheck, Trash2 } from 'lucide-react';
import { apiFetch, dataMode } from '../../core/api/client';
import { Field, Modal } from '../../core/ui/controls';

type RfidUserRecord = {
  id: number;
  name: string;
  tag: string;
  parent_id_tag: string;
  customer_ref: string;
  type: string;
  user_type: string;
  phone: string;
  email: string;
  company: string;
  status: string;
  blocked_reason: string;
  expiry_date: string;
  outstanding: number;
  sessions: number;
  sessions_count: number;
  total_energy_kwh: number;
  last_used_at: string;
};

type RfidTransaction = {
  id: number;
  transaction_id: string;
  charger_id: string;
  started_at: string;
  energy_kwh: number;
  amount_inr: number;
  status: string;
};

type SortKey = 'name' | 'tag' | 'type' | 'phone' | 'company' | 'status' | 'outstanding' | 'sessions';

function statusBadgeStyle(status: string): React.CSSProperties {
  const s = (status || '').toLowerCase();
  if (s === 'active') return { background: 'rgba(34,197,94,0.18)', color: '#4ade80', border: '1px solid rgba(34,197,94,0.35)' };
  if (s === 'blocked') return { background: 'rgba(239,68,68,0.18)', color: '#f87171', border: '1px solid rgba(239,68,68,0.35)' };
  if (s === 'expired') return { background: 'rgba(245,158,11,0.18)', color: '#fbbf24', border: '1px solid rgba(245,158,11,0.35)' };
  return { background: 'rgba(148,163,184,0.16)', color: '#cbd5e1', border: '1px solid rgba(148,163,184,0.3)' };
}

export default function RfidUsersPage({
  onToast,
  liveTick = 0,
}: {
  onToast: (msg: string) => void;
  liveTick?: number;
}) {
  const [users, setUsers] = useState<RfidUserRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [sort, setSort] = useState<{ key: SortKey; dir: 'asc' | 'desc' }>({ key: 'name', dir: 'asc' });

  const [createOpen, setCreateOpen] = useState(false);
  const [selected, setSelected] = useState<RfidUserRecord | null>(null);
  const [transactions, setTransactions] = useState<RfidTransaction[]>([]);
  const [authResult, setAuthResult] = useState<string>('');
  const [busy, setBusy] = useState(false);

  const [form, setForm] = useState({
    name: '',
    tag: '',
    user_type: 'Individual',
    phone: '',
    email: '',
    company: '',
    customer_ref: '',
    parent_id_tag: '',
    status: 'Active',
    expiry_date: '',
    blocked_reason: '',
  });

  const loadUsers = useCallback(async () => {
    if (dataMode === 'mock') return;
    setLoading(true);
    try {
      const res = await apiFetch<RfidUserRecord[]>('/rfid');
      setUsers(res);
    } catch {
      // keep existing state on transient error
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadUsers();
  }, [loadUsers, liveTick]);

  const sortedUsers = useMemo(() => {
    const arr = [...users];
    arr.sort((a, b) => {
      const av = a[sort.key];
      const bv = b[sort.key];
      const cmp =
        typeof av === 'number' && typeof bv === 'number'
          ? av - bv
          : String(av ?? '').localeCompare(String(bv ?? ''));
      return sort.dir === 'asc' ? cmp : -cmp;
    });
    return arr;
  }, [users, sort]);

  const toggleSort = (key: SortKey) => {
    setSort((cur) => (cur.key === key ? { key, dir: cur.dir === 'asc' ? 'desc' : 'asc' } : { key, dir: 'asc' }));
  };

  const openCreate = () => {
    setForm({
      name: '',
      tag: '',
      user_type: 'Individual',
      phone: '',
      email: '',
      company: '',
      customer_ref: '',
      parent_id_tag: '',
      status: 'Active',
      expiry_date: '',
      blocked_reason: '',
    });
    setCreateOpen(true);
  };

  const openDetail = async (u: RfidUserRecord) => {
    setSelected(u);
    setAuthResult('');
    setTransactions([]);
    setForm({
      name: u.name || '',
      tag: u.tag || '',
      user_type: u.user_type || u.type || 'Individual',
      phone: u.phone || '',
      email: u.email || '',
      company: u.company || '',
      customer_ref: u.customer_ref || '',
      parent_id_tag: u.parent_id_tag || '',
      status: u.status || 'Active',
      expiry_date: u.expiry_date || '',
      blocked_reason: u.blocked_reason || '',
    });
    try {
      const tx = await apiFetch<RfidTransaction[]>(`/rfid/${u.id}/transactions`);
      setTransactions(tx);
    } catch {
      setTransactions([]);
    }
  };

  const submitCreate = async () => {
    if (!form.name.trim() || !form.tag.trim()) {
      onToast('Name and RFID Tag are required.');
      return;
    }
    setBusy(true);
    try {
      await apiFetch('/rfid', {
        method: 'POST',
        body: JSON.stringify({
          name: form.name.trim(),
          tag: form.tag.trim(),
          user_type: form.user_type,
          phone: form.phone.trim(),
          email: form.email.trim(),
          company: form.company.trim(),
          customer_ref: form.customer_ref.trim(),
          parent_id_tag: form.parent_id_tag.trim(),
          status: form.status,
          expiry_date: form.expiry_date.trim(),
        }),
      });
      setCreateOpen(false);
      onToast('RFID user registered.');
      await loadUsers();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not register RFID user.');
    } finally {
      setBusy(false);
    }
  };

  const submitUpdate = async () => {
    if (!selected) return;
    setBusy(true);
    try {
      const updated = await apiFetch<RfidUserRecord>(`/rfid/${selected.id}`, {
        method: 'PUT',
        body: JSON.stringify({
          name: form.name.trim() || selected.name,
          user_type: form.user_type,
          phone: form.phone.trim(),
          email: form.email.trim(),
          company: form.company.trim(),
          customer_ref: form.customer_ref.trim(),
          parent_id_tag: form.parent_id_tag.trim(),
          status: form.status,
          expiry_date: form.expiry_date.trim(),
        }),
      });
      setSelected(updated);
      onToast('RFID user updated.');
      await loadUsers();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not update RFID user.');
    } finally {
      setBusy(false);
    }
  };

  const toggleBlock = async () => {
    if (!selected) return;
    setBusy(true);
    try {
      const isBlocked = (selected.status || '').toLowerCase() === 'blocked';
      const updated = isBlocked
        ? await apiFetch<RfidUserRecord>(`/rfid/${selected.id}/unblock`, { method: 'POST' })
        : await apiFetch<RfidUserRecord>(`/rfid/${selected.id}/block`, {
            method: 'POST',
            body: JSON.stringify({ reason: form.blocked_reason.trim() || 'Blocked by operator' }),
          });
      setSelected(updated);
      setForm((prev) => ({ ...prev, status: updated.status, blocked_reason: updated.blocked_reason || '' }));
      onToast(isBlocked ? `Unblocked ${updated.tag}.` : `Blocked ${updated.tag}.`);
      await loadUsers();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Action failed.');
    } finally {
      setBusy(false);
    }
  };

  const testAuthorize = async () => {
    if (!selected) return;
    setBusy(true);
    try {
      const res = await apiFetch<{ authorized: boolean; idTagInfo?: { status?: string } }>('/rfid/authorize', {
        method: 'POST',
        body: JSON.stringify({ id_tag: selected.tag }),
      });
      const st = res.idTagInfo?.status || (res.authorized ? 'Accepted' : 'Invalid');
      setAuthResult(st);
      onToast(`OCPP Authorize result for ${selected.tag}: ${st}`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Authorize test failed.');
    } finally {
      setBusy(false);
    }
  };

  const removeUser = async (id: number) => {
    setBusy(true);
    try {
      await apiFetch(`/rfid/${id}`, { method: 'DELETE' });
      setSelected(null);
      onToast('RFID user deleted.');
      await loadUsers();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not delete RFID user.');
    } finally {
      setBusy(false);
    }
  };

  const columns: Array<{ key: SortKey; label: string; align: 'left' | 'right' }> = [
    { key: 'name', label: 'Name', align: 'left' },
    { key: 'tag', label: 'RFID Tag', align: 'left' },
    { key: 'type', label: 'Type', align: 'left' },
    { key: 'phone', label: 'Phone', align: 'left' },
    { key: 'company', label: 'Company', align: 'left' },
    { key: 'status', label: 'Status', align: 'left' },
    { key: 'outstanding', label: 'Outstanding', align: 'left' },
    { key: 'sessions', label: 'Sessions', align: 'right' },
  ];

  return (
    <div className="page-stack" style={{ gap: '18px' }}>
      {/* Clean Header matching reference image */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '12px', flexWrap: 'wrap' }}>
        <h1 style={{ margin: 0, fontSize: '20px', fontWeight: 700 }}>RFID Users</h1>
        <button
          type="button"
          className="button button-primary"
          onClick={openCreate}
          style={{ padding: '9px 16px', fontSize: '13.5px', fontWeight: 600 }}
        >
          <Plus size={15} /> Add RFID User
        </button>
      </div>

      {/* Main RFID Users Table Card */}
      <section
        className="panel"
        style={{
          overflowX: 'auto',
          borderRadius: '12px',
          minHeight: '340px',
          display: 'flex',
          flexDirection: 'column',
        }}
      >
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13.5px' }}>
          <thead>
            <tr
              style={{
                background: 'rgba(32, 74, 68, 0.28)',
                borderBottom: '1px solid var(--border)',
                color: 'var(--text)',
                fontSize: '13px',
                fontWeight: 600,
              }}
            >
              {columns.map((col) => (
                <th
                  key={col.key}
                  onClick={() => toggleSort(col.key)}
                  style={{
                    textAlign: col.align,
                    padding: '13px 18px',
                    cursor: 'pointer',
                    userSelect: 'none',
                    whiteSpace: 'nowrap',
                    fontWeight: 600,
                  }}
                >
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
                    {col.align === 'right' && (
                      <ArrowUpDown size={11} style={{ opacity: sort.key === col.key ? 1 : 0.4 }} />
                    )}
                    {col.label}
                    {col.align === 'left' && (
                      <ArrowUpDown size={11} style={{ opacity: sort.key === col.key ? 1 : 0.4 }} />
                    )}
                  </span>
                </th>
              ))}
            </tr>
          </thead>

          {sortedUsers.length > 0 && (
            <tbody>
              {sortedUsers.map((u) => (
                <tr
                  key={u.id}
                  onClick={() => void openDetail(u)}
                  style={{ borderBottom: '1px solid var(--border)', cursor: 'pointer' }}
                >
                  <td style={{ padding: '14px 18px', fontWeight: 600 }}>{u.name}</td>
                  <td style={{ padding: '14px 18px', fontFamily: 'monospace', fontSize: '12.5px' }}>{u.tag}</td>
                  <td style={{ padding: '14px 18px', color: 'var(--muted)' }}>{u.type || u.user_type || 'Individual'}</td>
                  <td style={{ padding: '14px 18px', color: 'var(--muted)' }}>{u.phone || '—'}</td>
                  <td style={{ padding: '14px 18px', color: 'var(--muted)' }}>{u.company || '—'}</td>
                  <td style={{ padding: '14px 18px' }}>
                    <span style={{ ...statusBadgeStyle(u.status), padding: '3px 10px', borderRadius: '999px', fontSize: '11.5px', fontWeight: 600 }}>
                      {u.status}
                    </span>
                  </td>
                  <td style={{ padding: '14px 18px', fontVariantNumeric: 'tabular-nums' }}>
                    ₹{Number(u.outstanding || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                  </td>
                  <td style={{ padding: '14px 18px', textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>
                    {Number(u.sessions ?? u.sessions_count ?? 0)}
                  </td>
                </tr>
              ))}
            </tbody>
          )}
        </table>

        {/* Centered Empty State matching image */}
        {sortedUsers.length === 0 && (
          <div
            style={{
              flex: 1,
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              justifyContent: 'center',
              padding: '64px 24px',
              textAlign: 'center',
              gap: '10px',
            }}
          >
            <div
              style={{
                width: '52px',
                height: '52px',
                borderRadius: '50%',
                background: 'rgba(73, 157, 115, 0.14)',
                display: 'grid',
                placeItems: 'center',
                color: '#73b896',
                marginBottom: '6px',
              }}
            >
              <Inbox size={22} />
            </div>
            <div style={{ fontSize: '15px', fontWeight: 700, color: 'var(--text)' }}>
              {loading ? 'Loading RFID users…' : 'No RFID users found.'}
            </div>
            <div style={{ fontSize: '13px', color: 'var(--muted)' }}>
              Try adjusting your filters or adding new items.
            </div>
          </div>
        )}
      </section>

      {/* Add RFID User Modal */}
      {createOpen && (
        <Modal
          title="Add RFID User"
          subtitle="Register an RFID card or token for OCPP 1.6J Authorize and StartTransaction."
          onClose={() => setCreateOpen(false)}
          footer={
            <>
              <button className="button button-quiet" onClick={() => setCreateOpen(false)}>Cancel</button>
              <button className="button button-primary" disabled={busy} onClick={() => void submitCreate()}>
                {busy ? 'Saving…' : 'Add RFID User'}
              </button>
            </>
          }
        >
          <div className="form-grid">
            <Field label="Name *"><input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Driver or fleet cardholder name" /></Field>
            <Field label="RFID Tag *"><input value={form.tag} onChange={(e) => setForm({ ...form, tag: e.target.value })} placeholder="e.g. CS-RFID-1001" /></Field>
            <Field label="Type">
              <select value={form.user_type} onChange={(e) => setForm({ ...form, user_type: e.target.value })}>
                <option value="Individual">Individual</option>
                <option value="Fleet">Fleet</option>
                <option value="Corporate">Corporate</option>
                <option value="Staff">Staff</option>
              </select>
            </Field>
            <Field label="Status">
              <select value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
                <option value="Active">Active</option>
                <option value="Blocked">Blocked</option>
              </select>
            </Field>
            <Field label="Phone"><input value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} placeholder="+91…" /></Field>
            <Field label="Company"><input value={form.company} onChange={(e) => setForm({ ...form, company: e.target.value })} placeholder="Company or fleet name" /></Field>
            <Field label="Email"><input value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} placeholder="driver@example.com" /></Field>
            <Field label="Expiry Date (optional)"><input type="date" value={form.expiry_date} onChange={(e) => setForm({ ...form, expiry_date: e.target.value })} /></Field>
          </div>
        </Modal>
      )}

      {/* Inspect / Edit / Block / Authorize Modal */}
      {selected && (
        <Modal
          title={selected.name}
          subtitle={`RFID Tag: ${selected.tag} · ${selected.total_energy_kwh || 0} kWh delivered`}
          onClose={() => setSelected(null)}
          footer={
            <div style={{ display: 'flex', justifyContent: 'space-between', width: '100%', gap: '10px', flexWrap: 'wrap' }}>
              <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                <button className="button button-quiet" style={{ color: '#ef4444' }} disabled={busy} onClick={() => void removeUser(selected.id)}>
                  <Trash2 size={14} /> Delete
                </button>
                <button className="button button-quiet" disabled={busy} onClick={() => void toggleBlock()}>
                  {(selected.status || '').toLowerCase() === 'blocked' ? <><CheckCircle2 size={14} /> Unblock</> : <><Ban size={14} /> Block Tag</>}
                </button>
                <button className="button button-quiet" disabled={busy} onClick={() => void testAuthorize()}>
                  <ShieldCheck size={14} /> Test Authorize
                </button>
              </div>
              <div style={{ display: 'flex', gap: '8px' }}>
                <button className="button button-quiet" onClick={() => setSelected(null)}>Close</button>
                <button className="button button-primary" disabled={busy} onClick={() => void submitUpdate()}>
                  {busy ? 'Saving…' : 'Save changes'}
                </button>
              </div>
            </div>
          }
        >
          {authResult && (
            <div className="panel" style={{ padding: '10px 12px', marginBottom: '12px', fontSize: '13px' }}>
              OCPP Authorize check: <b>{authResult}</b>
            </div>
          )}
          <div className="form-grid">
            <Field label="Name"><input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <Field label="Type">
              <select value={form.user_type} onChange={(e) => setForm({ ...form, user_type: e.target.value })}>
                <option value="Individual">Individual</option>
                <option value="Fleet">Fleet</option>
                <option value="Corporate">Corporate</option>
                <option value="Staff">Staff</option>
              </select>
            </Field>
            <Field label="Phone"><input value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} /></Field>
            <Field label="Company"><input value={form.company} onChange={(e) => setForm({ ...form, company: e.target.value })} /></Field>
            <Field label="Email"><input value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
            <Field label="Expiry Date"><input type="date" value={form.expiry_date} onChange={(e) => setForm({ ...form, expiry_date: e.target.value })} /></Field>
          </div>
          {transactions.length > 0 && (
            <div style={{ marginTop: '14px' }}>
              <div style={{ fontSize: '12px', fontWeight: 600, color: 'var(--muted)', marginBottom: '6px' }}>
                Recent Transactions ({transactions.length})
              </div>
              <div className="panel" style={{ maxHeight: '160px', overflowY: 'auto', padding: '8px 10px', fontSize: '12.5px' }}>
                {transactions.slice(0, 8).map((tx) => (
                  <div key={tx.id} style={{ display: 'flex', justifyContent: 'space-between', padding: '6px 0', borderBottom: '1px solid var(--border)' }}>
                    <span><b>{tx.charger_id}</b> · {tx.energy_kwh} kWh</span>
                    <span>₹{Number(tx.amount_inr || 0).toFixed(2)} · {tx.status}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </Modal>
      )}
    </div>
  );
}
