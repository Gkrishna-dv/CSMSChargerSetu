import { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, History, Plus, RefreshCw, Search } from 'lucide-react';
import { apiFetch, dataMode } from '../../core/api/client';
import { Badge, Field, Modal, PageHeading, Panel, TableView } from '../../core/ui/controls';
import type { Row } from '../../data/types';

export default function EvDatabasePage({ onToast }: { onToast: (msg: string) => void }) {
  const [vehicles, setVehicles] = useState<Row[]>([]);
  const [discovery, setDiscovery] = useState<Row[]>([]);
  const [sources, setSources] = useState<Row[]>([]);
  const [tab, setTab] = useState<'Vehicles' | 'Review Queue' | 'Sync Sources'>('Vehicles');
  const [manufacturer, setManufacturer] = useState('');
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [modal, setModal] = useState(false);
  const [sourceModal, setSourceModal] = useState(false);
  const [versionsModal, setVersionsModal] = useState<{ vehicle: Row; versions: Row[]; sources: Row[] } | null>(null);
  const [form, setForm] = useState<Record<string, string>>({});
  const [sourceForm, setSourceForm] = useState({ name: '', base_url: '', is_authorized: 'true' });

  const load = useCallback(async () => {
    if (dataMode === 'mock') return;
    try {
      const qs = new URLSearchParams();
      if (manufacturer.trim()) qs.set('manufacturer', manufacturer.trim());
      if (search.trim()) qs.set('search', search.trim());
      if (statusFilter) qs.set('status', statusFilter);
      const [v, d, s] = await Promise.all([
        apiFetch<Row[]>(`/upgrade/ev-compatibility?${qs.toString()}`),
        apiFetch<Row[]>('/upgrade/discovery').catch(() => []),
        apiFetch<Row[]>('/upgrade/ev-sources').catch(() => []),
      ]);
      setVehicles(v);
      setDiscovery(d);
      setSources(s);
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Unable to load EV database.');
    }
  }, [manufacturer, search, statusFilter, onToast]);

  useEffect(() => {
    void load();
  }, [load]);

  const createVehicle = async () => {
    if (!form.manufacturer?.trim() || !form.model?.trim()) {
      onToast('Manufacturer and model are required.');
      return;
    }
    try {
      await apiFetch('/upgrade/ev-compatibility', {
        method: 'POST',
        body: JSON.stringify({
          manufacturer: form.manufacturer,
          model: form.model,
          variant: form.variant || '',
          battery_variant: form.battery_variant || '',
          connector_type: form.connector_type || '',
          current_type: form.current_type || '',
          max_ac_power_kw: form.max_ac_power_kw ? Number(form.max_ac_power_kw) : null,
          max_dc_power_kw: form.max_dc_power_kw ? Number(form.max_dc_power_kw) : null,
          max_charge_power_kw: form.max_charge_power_kw ? Number(form.max_charge_power_kw) : null,
          battery_capacity_kwh: form.battery_capacity_kwh ? Number(form.battery_capacity_kwh) : null,
          min_voltage_v: form.min_voltage_v ? Number(form.min_voltage_v) : null,
          max_voltage_v: form.max_voltage_v ? Number(form.max_voltage_v) : null,
          max_current_a: form.max_current_a ? Number(form.max_current_a) : null,
          verified_at: form.verified_at || '',
          source_url: form.source_url || '',
          source_name: form.source_name || '',
          source_version: form.source_version || '',
          is_authorized: form.is_authorized === 'true',
        }),
      });
      setModal(false);
      setForm({});
      onToast('EV variant registered.');
      await load();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not register EV variant.');
    }
  };

  const reviewVehicle = async (id: number, decision: 'approve' | 'reject') => {
    try {
      await apiFetch(`/upgrade/ev-compatibility/${id}/review`, {
        method: 'POST',
        body: JSON.stringify({ decision, note: `Reviewed via console (${decision})` }),
      });
      onToast(`Vehicle ${decision}d.`);
      await load();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Review failed.');
    }
  };

  const reviewDiscovery = async (id: number, decision: 'approve' | 'reject') => {
    try {
      await apiFetch(`/upgrade/discovery/${id}/review`, {
        method: 'POST',
        body: JSON.stringify({ decision, note: `Discovery ${decision}d` }),
      });
      onToast(`Discovery record ${decision}d.`);
      await load();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Review failed.');
    }
  };

  const openVersions = async (id: number) => {
    try {
      const data = await apiFetch<{ vehicle: Row; versions: Row[]; sources: Row[] }>(`/upgrade/ev-compatibility/${id}/versions`);
      setVersionsModal(data);
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not load version history.');
    }
  };

  const createSource = async () => {
    try {
      await apiFetch('/upgrade/ev-sources', {
        method: 'POST',
        body: JSON.stringify({
          name: sourceForm.name,
          base_url: sourceForm.base_url,
          is_authorized: sourceForm.is_authorized === 'true',
        }),
      });
      setSourceModal(false);
      setSourceForm({ name: '', base_url: '', is_authorized: 'true' });
      onToast('Sync source registered.');
      await load();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not add sync source.');
    }
  };

  return (
    <div className="page-stack">
      <PageHeading
        title="EV Compatibility Database"
        subtitle="Verifiable EV specifications, manufacturer filtering, duplicate detection, approval workflow, and version history."
        actions={
          <>
            <button className="button button-quiet" onClick={() => void load()}><RefreshCw size={14} /> Refresh</button>
            <button className="button button-primary" onClick={() => { setForm({}); setModal(true); }}><Plus size={15} /> Register EV Variant</button>
          </>
        }
      />

      <div className="page-tabs">
        {(['Vehicles', 'Review Queue', 'Sync Sources'] as const).map((t) => (
          <button key={t} className={tab === t ? 'active' : ''} onClick={() => setTab(t)}>{t}</button>
        ))}
      </div>

      {tab === 'Vehicles' && (
        <>
          <div className="directory-toolbar">
            <label className="search-control">
              <Search size={16} />
              <input placeholder="Search model, variant, battery..." value={search} onChange={(e) => setSearch(e.target.value)} />
            </label>
            <input className="control-select" placeholder="Filter manufacturer..." value={manufacturer} onChange={(e) => setManufacturer(e.target.value)} />
            <select className="control-select" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="">All Status</option>
              <option value="approved">Approved</option>
              <option value="pending">Pending</option>
              <option value="rejected">Rejected</option>
            </select>
          </div>
          <Panel>
            <TableView
              columns={[
                { key: 'manufacturer', label: 'MANUFACTURER' },
                { key: 'model', label: 'MODEL' },
                { key: 'variant', label: 'VARIANT' },
                { key: 'battery_capacity_kwh', label: 'BATTERY', render: (v) => (v != null ? `${v} kWh` : '—') },
                { key: 'connector_type', label: 'CONNECTOR' },
                { key: 'max_ac_power_kw', label: 'MAX AC', render: (v) => (v != null ? `${v} kW` : '—') },
                { key: 'max_dc_power_kw', label: 'MAX DC', render: (v) => (v != null ? `${v} kW` : '—') },
                { key: 'max_voltage_v', label: 'VOLTAGE', render: (_v, r) => (r.min_voltage_v || r.max_voltage_v ? `${r.min_voltage_v ?? '?'}–${r.max_voltage_v ?? '?'} V` : '—') },
                { key: 'max_current_a', label: 'MAX A', render: (v) => (v != null ? `${v} A` : '—') },
                { key: 'version', label: 'VER', render: (v) => `v${v ?? 1}` },
                { key: 'source_status', label: 'STATUS', render: (v) => <Badge tone={v === 'approved' ? 'green' : v === 'rejected' ? 'red' : 'amber'}>{String(v)}</Badge> },
                {
                  key: 'actions',
                  label: 'ACTIONS',
                  render: (_v, r) => (
                    <div style={{ display: 'flex', gap: '6px' }}>
                      <button className="button button-quiet table-action" onClick={() => void openVersions(Number(r.id))}><History size={13} /> History</button>
                      {r.source_status !== 'approved' && (
                        <button className="button button-quiet table-action" onClick={() => void reviewVehicle(Number(r.id), 'approve')}><CheckCircle2 size={13} /> Approve</button>
                      )}
                    </div>
                  ),
                },
              ]}
              rows={vehicles}
              pageSize={15}
              empty="No EV variants registered yet. Register verified vehicle specifications to begin."
            />
          </Panel>
        </>
      )}

      {tab === 'Review Queue' && (
        <Panel title="Discovery & Sync Staging Queue" subtitle="Duplicate-checked records awaiting admin approval">
          <TableView
            columns={[
              { key: 'id', label: '#' },
              { key: 'source_url', label: 'SOURCE URL' },
              { key: 'source_version', label: 'VERSION' },
              { key: 'state', label: 'STATE', render: (v) => <Badge tone={v === 'approved' ? 'green' : v === 'conflict' ? 'red' : 'amber'}>{String(v)}</Badge> },
              { key: 'conflict_reason', label: 'NOTE' },
              {
                key: 'actions',
                label: 'REVIEW',
                render: (_v, r) =>
                  r.state === 'pending' || r.state === 'conflict' ? (
                    <div style={{ display: 'flex', gap: '6px' }}>
                      <button className="button button-quiet table-action" onClick={() => void reviewDiscovery(Number(r.id), 'approve')}>Approve</button>
                      <button className="button button-danger-quiet table-action" onClick={() => void reviewDiscovery(Number(r.id), 'reject')}>Reject</button>
                    </div>
                  ) : null,
              },
            ]}
            rows={discovery}
            empty="No staged discovery records."
          />
        </Panel>
      )}

      {tab === 'Sync Sources' && (
        <Panel
          title="Authorized Data Sources"
          subtitle="Verifiable external specification feeds"
          action={<button className="button button-primary" onClick={() => setSourceModal(true)}><Plus size={14} /> Add Source</button>}
        >
          <TableView
            columns={[
              { key: 'name', label: 'SOURCE NAME' },
              { key: 'base_url', label: 'BASE URL' },
              { key: 'is_authorized', label: 'AUTHORIZED', render: (v) => <Badge tone={v ? 'green' : 'red'}>{v ? 'Authorized' : 'Unauthorized'}</Badge> },
              { key: 'last_synced_at', label: 'LAST SYNC' },
              { key: 'last_sync_status', label: 'STATUS' },
            ]}
            rows={sources}
            empty="No sync sources configured."
          />
        </Panel>
      )}

      {modal && (
        <Modal
          title="Register EV Variant"
          subtitle="Specifications are stored with source provenance and version history."
          onClose={() => setModal(false)}
          footer={<><button className="button button-quiet" onClick={() => setModal(false)}>Cancel</button><button className="button button-primary" onClick={() => void createVehicle()}>Register</button></>}
        >
          <div className="form-grid">
            <Field label="Manufacturer *"><input value={form.manufacturer || ''} onChange={(e) => setForm({ ...form, manufacturer: e.target.value })} placeholder="e.g. Tata Motors" /></Field>
            <Field label="Model *"><input value={form.model || ''} onChange={(e) => setForm({ ...form, model: e.target.value })} placeholder="e.g. Nexon EV" /></Field>
            <Field label="Variant"><input value={form.variant || ''} onChange={(e) => setForm({ ...form, variant: e.target.value })} placeholder="e.g. Long Range" /></Field>
            <Field label="Battery Variant"><input value={form.battery_variant || ''} onChange={(e) => setForm({ ...form, battery_variant: e.target.value })} placeholder="e.g. 40.5 kWh" /></Field>
            <Field label="Battery Capacity (kWh)"><input type="number" step="any" value={form.battery_capacity_kwh || ''} onChange={(e) => setForm({ ...form, battery_capacity_kwh: e.target.value })} /></Field>
            <Field label="Connector Type"><input value={form.connector_type || ''} onChange={(e) => setForm({ ...form, connector_type: e.target.value })} placeholder="CCS2 / Type 2" /></Field>
            <Field label="Current Type"><input value={form.current_type || ''} onChange={(e) => setForm({ ...form, current_type: e.target.value })} placeholder="DC / AC" /></Field>
            <Field label="Max AC Power (kW)"><input type="number" step="any" value={form.max_ac_power_kw || ''} onChange={(e) => setForm({ ...form, max_ac_power_kw: e.target.value })} /></Field>
            <Field label="Max DC Power (kW)"><input type="number" step="any" value={form.max_dc_power_kw || ''} onChange={(e) => setForm({ ...form, max_dc_power_kw: e.target.value })} /></Field>
            <Field label="Min Voltage (V)"><input type="number" step="any" value={form.min_voltage_v || ''} onChange={(e) => setForm({ ...form, min_voltage_v: e.target.value })} /></Field>
            <Field label="Max Voltage (V)"><input type="number" step="any" value={form.max_voltage_v || ''} onChange={(e) => setForm({ ...form, max_voltage_v: e.target.value })} /></Field>
            <Field label="Max Current (A)"><input type="number" step="any" value={form.max_current_a || ''} onChange={(e) => setForm({ ...form, max_current_a: e.target.value })} /></Field>
            <Field label="Verification Date"><input type="date" value={form.verified_at || ''} onChange={(e) => setForm({ ...form, verified_at: e.target.value })} /></Field>
            <Field label="Source URL"><input value={form.source_url || ''} onChange={(e) => setForm({ ...form, source_url: e.target.value })} placeholder="https://oem-spec..." /></Field>
            <Field label="Source Name"><input value={form.source_name || ''} onChange={(e) => setForm({ ...form, source_name: e.target.value })} /></Field>
            <label className="access-option">
              <input type="checkbox" checked={form.is_authorized === 'true'} onChange={(e) => setForm({ ...form, is_authorized: String(e.target.checked) })} />
              <span><b>Verified / Authorized OEM Source</b><small>Marks specification approved immediately.</small></span>
            </label>
          </div>
        </Modal>
      )}

      {sourceModal && (
        <Modal
          title="Register EV Data Source"
          onClose={() => setSourceModal(false)}
          footer={<><button className="button button-quiet" onClick={() => setSourceModal(false)}>Cancel</button><button className="button button-primary" onClick={() => void createSource()}>Save</button></>}
        >
          <div className="form-grid">
            <Field label="Source Name *"><input value={sourceForm.name} onChange={(e) => setSourceForm({ ...sourceForm, name: e.target.value })} /></Field>
            <Field label="Base URL *"><input value={sourceForm.base_url} onChange={(e) => setSourceForm({ ...sourceForm, base_url: e.target.value })} placeholder="https://..." /></Field>
            <label className="access-option">
              <input type="checkbox" checked={sourceForm.is_authorized === 'true'} onChange={(e) => setSourceForm({ ...sourceForm, is_authorized: String(e.target.checked) })} />
              <span><b>Authorized Source</b></span>
            </label>
          </div>
        </Modal>
      )}

      {versionsModal && (
        <Modal
          title={`Version History · ${String(versionsModal.vehicle.manufacturer)} ${String(versionsModal.vehicle.model)}`}
          onClose={() => setVersionsModal(null)}
        >
          <TableView
            columns={[
              { key: 'version', label: 'VER', render: (v) => `v${v}` },
              { key: 'changed_by', label: 'BY' },
              { key: 'change_note', label: 'NOTE' },
              { key: 'created_at', label: 'DATE', render: (v) => String(v || '').replace('T', ' ').slice(0, 19) },
            ]}
            rows={versionsModal.versions}
            pageSize={10}
          />
        </Modal>
      )}
    </div>
  );
}
