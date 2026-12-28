import { useCallback, useEffect, useState } from 'react';
import { Calculator, FileText, Plus, RefreshCw } from 'lucide-react';
import { apiFetch, dataMode } from '../../core/api/client';
import { Badge, Field, MetricCard, Modal, PageHeading, Panel, TableView } from '../../core/ui/controls';
import type { Row } from '../../data/types';

export default function BillingInvoicesPage({ onToast }: { onToast: (msg: string) => void }) {
  const [tariffs, setTariffs] = useState<Row[]>([]);
  const [selectedTariff, setSelectedTariff] = useState('');
  const [schedules, setSchedules] = useState<Row[]>([]);
  const [invoices, setInvoices] = useState<Row[]>([]);
  const [schedOpen, setSchedOpen] = useState(false);
  const [schedForm, setSchedForm] = useState({ name: 'Off-Peak Night', days_of_week: '0,1,2,3,4,5,6', start_hour: '22', end_hour: '6', per_kwh_rate: '14', per_minute_rate: '0' });
  const [calcForm, setCalcForm] = useState({ energy_kwh: '15', duration_minutes: '30', idle_minutes: '10' });
  const [preview, setPreview] = useState<Record<string, any> | null>(null);

  const load = useCallback(async () => {
    if (dataMode === 'mock') return;
    try {
      const [t, inv] = await Promise.all([apiFetch<Row[]>('/tariffs'), apiFetch<Row[]>('/invoices')]);
      setTariffs(t);
      setInvoices(inv);
      if (!selectedTariff && t[0]?.id) setSelectedTariff(String(t[0].id));
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Unable to load billing data.');
    }
  }, [selectedTariff, onToast]);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    if (!selectedTariff || dataMode === 'mock') return;
    apiFetch<Row[]>(`/tariffs/${selectedTariff}/schedules`).then(setSchedules).catch(() => setSchedules([]));
  }, [selectedTariff]);

  const addSchedule = async () => {
    if (!selectedTariff) return;
    try {
      await apiFetch(`/tariffs/${selectedTariff}/schedules`, {
        method: 'POST',
        body: JSON.stringify({
          name: schedForm.name,
          days_of_week: schedForm.days_of_week,
          start_hour: Number(schedForm.start_hour),
          end_hour: Number(schedForm.end_hour),
          per_kwh_rate: Number(schedForm.per_kwh_rate),
          per_minute_rate: Number(schedForm.per_minute_rate),
        }),
      });
      setSchedOpen(false);
      onToast('Time-based tariff schedule added.');
      setSchedules(await apiFetch<Row[]>(`/tariffs/${selectedTariff}/schedules`));
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Failed to create schedule.');
    }
  };

  const runPreview = async () => {
    try {
      const res = await apiFetch<Record<string, any>>('/billing/preview', {
        method: 'POST',
        body: JSON.stringify({
          tariff_id: selectedTariff ? Number(selectedTariff) : null,
          energy_kwh: Number(calcForm.energy_kwh || 0),
          duration_minutes: Number(calcForm.duration_minutes || 0),
          idle_minutes: Number(calcForm.idle_minutes || 0),
        }),
      });
      setPreview(res);
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Calculation failed.');
    }
  };

  const inr = (v: unknown) => `₹${Number(v || 0).toFixed(2)}`;

  return (
    <div className="page-stack">
      <PageHeading
        title="Tariff Schedules & Customer Invoices"
        subtitle="Time-of-day pricing, per-kWh/minute/session/idle fees, GST tax calculation, and issued customer invoices."
        actions={
          <>
            <label className="inline-label">
              <span>Tariff</span>
              <select value={selectedTariff} onChange={(e) => setSelectedTariff(e.target.value)}>
                <option value="">Select tariff</option>
                {tariffs.map((t) => <option key={String(t.id)} value={String(t.id)}>{String(t.name)} (₹{String(t.selling_price)}/kWh)</option>)}
              </select>
            </label>
            <button className="button button-primary" disabled={!selectedTariff} onClick={() => setSchedOpen(true)}><Plus size={14} /> Add Schedule</button>
            <button className="button button-quiet" onClick={() => void load()}><RefreshCw size={14} /> Refresh</button>
          </>
        }
      />

      <Panel title="Time-Based Tariff Schedules" subtitle="Override kWh or per-minute rates by hour and day of week">
        <TableView
          columns={[
            { key: 'name', label: 'SCHEDULE' },
            { key: 'days_of_week', label: 'DAYS (0=MON)' },
            { key: 'start_hour', label: 'START HR' },
            { key: 'end_hour', label: 'END HR' },
            { key: 'per_kwh_rate', label: '₹ / kWh' },
            { key: 'per_minute_rate', label: '₹ / MIN' },
            { key: 'active', label: 'STATE', render: (v) => <Badge tone={v ? 'green' : 'neutral'}>{v ? 'Active' : 'Off'}</Badge> },
          ]}
          rows={schedules}
          empty="No time-based schedules defined for this tariff yet."
        />
      </Panel>

      <Panel title="Billing & GST Tax Calculator">
        <div className="form-grid">
          <Field label="Energy (kWh)"><input type="number" value={calcForm.energy_kwh} onChange={(e) => setCalcForm({ ...calcForm, energy_kwh: e.target.value })} /></Field>
          <Field label="Charging Duration (min)"><input type="number" value={calcForm.duration_minutes} onChange={(e) => setCalcForm({ ...calcForm, duration_minutes: e.target.value })} /></Field>
          <Field label="Idle Duration (min)"><input type="number" value={calcForm.idle_minutes} onChange={(e) => setCalcForm({ ...calcForm, idle_minutes: e.target.value })} /></Field>
        </div>
        <div className="execute-row" style={{ marginTop: '12px' }}>
          <span>Applies active tariff, schedule, session fee, idle grace, and GST split (CGST + SGST).</span>
          <button className="button button-primary" onClick={() => void runPreview()}><Calculator size={14} /> Calculate Bill</button>
        </div>
        {preview && (
          <div className="detail-kpis" style={{ marginTop: '14px' }}>
            <MetricCard label="SUBTOTAL" value={inr(preview.subtotal_inr)} meta={`Energy ${inr(preview.energy_charge_inr)} · Idle ${inr(preview.idle_fee_inr)}`} tone="blue" />
            <MetricCard label={`GST (${preview.gst_percent}%)`} value={inr(preview.tax_inr)} meta={`CGST ${inr(preview.cgst_inr)} + SGST ${inr(preview.sgst_inr)}`} tone="amber" />
            <MetricCard label="GRAND TOTAL" value={inr(preview.total_inr)} meta={preview.schedule_applied || preview.tariff_name} tone="green" />
          </div>
        )}
      </Panel>

      <Panel title="Customer GST Invoices" subtitle="Issued invoices linked to charging sessions">
        <TableView
          columns={[
            { key: 'invoice_no', label: 'INVOICE #' },
            { key: 'session_id', label: 'SESSION' },
            { key: 'customer_mobile', label: 'CUSTOMER' },
            { key: 'charger_id', label: 'CHARGER' },
            { key: 'energy_kwh', label: 'ENERGY', render: (v) => `${Number(v || 0).toFixed(3)} kWh` },
            { key: 'subtotal_inr', label: 'SUBTOTAL', render: (v) => inr(v) },
            { key: 'tax_inr', label: 'GST', render: (v) => inr(v) },
            { key: 'total_inr', label: 'TOTAL', render: (v) => inr(v) },
            { key: 'status', label: 'STATUS', render: (v) => <Badge tone="green"><FileText size={11} /> {String(v)}</Badge> },
          ]}
          rows={invoices}
          empty="No customer invoices generated yet."
        />
      </Panel>

      {schedOpen && (
        <Modal
          title="Add Time-Based Schedule"
          onClose={() => setSchedOpen(false)}
          footer={<><button className="button button-quiet" onClick={() => setSchedOpen(false)}>Cancel</button><button className="button button-primary" onClick={() => void addSchedule()}>Save Schedule</button></>}
        >
          <div className="form-grid">
            <Field label="Schedule Name"><input value={schedForm.name} onChange={(e) => setSchedForm({ ...schedForm, name: e.target.value })} /></Field>
            <Field label="Days (0=Mon..6=Sun)"><input value={schedForm.days_of_week} onChange={(e) => setSchedForm({ ...schedForm, days_of_week: e.target.value })} /></Field>
            <Field label="Start Hour (0-23)"><input type="number" value={schedForm.start_hour} onChange={(e) => setSchedForm({ ...schedForm, start_hour: e.target.value })} /></Field>
            <Field label="End Hour (1-24)"><input type="number" value={schedForm.end_hour} onChange={(e) => setSchedForm({ ...schedForm, end_hour: e.target.value })} /></Field>
            <Field label="Per kWh Rate (₹)"><input type="number" step="0.01" value={schedForm.per_kwh_rate} onChange={(e) => setSchedForm({ ...schedForm, per_kwh_rate: e.target.value })} /></Field>
            <Field label="Per Minute Rate (₹)"><input type="number" step="0.01" value={schedForm.per_minute_rate} onChange={(e) => setSchedForm({ ...schedForm, per_minute_rate: e.target.value })} /></Field>
          </div>
        </Modal>
      )}
    </div>
  );
}
