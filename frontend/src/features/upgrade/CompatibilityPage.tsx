import { useEffect, useState } from 'react';
import { CheckCircle2, ShieldAlert } from 'lucide-react';
import { apiFetch, dataMode } from '../../core/api/client';
import { Badge, Field, MetricCard, PageHeading, Panel } from '../../core/ui/controls';
import type { Row } from '../../data/types';

type CheckResult = {
  compatible: boolean;
  effective_max_power_kw: number;
  charger_power_kw: number;
  vehicle_power_kw: number | null;
  reasons: string[];
  warnings: string[];
};

export default function CompatibilityPage({
  chargers = [],
  onToast,
}: {
  chargers?: Row[];
  onToast: (msg: string) => void;
}) {
  const [vehicles, setVehicles] = useState<Row[]>([]);
  const [vehicleId, setVehicleId] = useState('');
  const [chargerId, setChargerId] = useState('');
  const [connectorNo, setConnectorNo] = useState('1');
  const [result, setResult] = useState<CheckResult | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (dataMode === 'mock') return;
    apiFetch<Row[]>('/upgrade/ev-compatibility')
      .then((rows) => {
        setVehicles(rows);
        if (rows[0]?.id) setVehicleId(String(rows[0].id));
      })
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    if (!chargerId && chargers.length > 0) {
      setChargerId(String(chargers[0].charger_id || chargers[0].id || ''));
    }
  }, [chargerId, chargers]);

  const runCheck = async () => {
    if (!vehicleId || !chargerId) {
      onToast('Select both an EV variant and a charger.');
      return;
    }
    setBusy(true);
    try {
      const res = await apiFetch<CheckResult>('/upgrade/ev-compatibility/check', {
        method: 'POST',
        body: JSON.stringify({
          vehicle_id: Number(vehicleId),
          charger_id: chargerId,
          connector_no: Number(connectorNo || 1),
        }),
      });
      setResult(res);
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Compatibility check failed.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page-stack">
      <PageHeading
        title="Vehicle & Charger Compatibility"
        subtitle="Verify connector type, AC/DC match, voltage window, and achievable charging power against hardware capabilities."
      />

      <Panel title="Compatibility Checker">
        <div className="form-grid">
          <Field label="EV Variant">
            <select value={vehicleId} onChange={(e) => setVehicleId(e.target.value)}>
              <option value="">{vehicles.length ? 'Select EV' : 'Register an EV in EV Database first'}</option>
              {vehicles.map((v) => (
                <option key={String(v.id)} value={String(v.id)}>
                  {String(v.manufacturer)} {String(v.model)} {String(v.variant || '')} ({String(v.connector_type || '—')})
                </option>
              ))}
            </select>
          </Field>
          <Field label="Charger">
            <select value={chargerId} onChange={(e) => setChargerId(e.target.value)}>
              <option value="">{chargers.length ? 'Select Charger' : 'No chargers'}</option>
              {chargers.map((c) => {
                const id = String(c.charger_id || c.id);
                return <option key={id} value={id}>{id} ({String(c.power)})</option>;
              })}
            </select>
          </Field>
          <Field label="Connector #">
            <input type="number" min={1} value={connectorNo} onChange={(e) => setConnectorNo(e.target.value)} />
          </Field>
        </div>
        <div className="execute-row" style={{ marginTop: '14px' }}>
          <span>Validates against registered Connector & ChargerCapability limits.</span>
          <button className="button button-primary" disabled={busy || !vehicleId || !chargerId} onClick={() => void runCheck()}>
            {busy ? 'Checking…' : 'Check Compatibility'}
          </button>
        </div>
      </Panel>

      {result && (
        <>
          <div className="detail-kpis">
            <MetricCard
              label="RESULT"
              value={result.compatible ? 'COMPATIBLE' : 'INCOMPATIBLE'}
              icon={result.compatible ? <CheckCircle2 size={16} /> : <ShieldAlert size={16} />}
              tone={result.compatible ? 'green' : 'red'}
            />
            <MetricCard label="EFFECTIVE MAX POWER" value={`${result.effective_max_power_kw} kW`} tone="blue" />
            <MetricCard label="CHARGER LIMIT" value={`${result.charger_power_kw} kW`} tone="amber" />
            <MetricCard label="EV LIMIT" value={result.vehicle_power_kw != null ? `${result.vehicle_power_kw} kW` : '—'} tone="violet" />
          </div>
          <Panel title="Diagnostic Findings">
            {result.reasons.length === 0 && result.warnings.length === 0 && (
              <div className="muted-empty">All checked electrical and connector parameters match.</div>
            )}
            {result.reasons.map((r, i) => (
              <div key={i} style={{ padding: '8px 12px', color: '#ef4444' }}><Badge tone="red">BLOCK</Badge> {r}</div>
            ))}
            {result.warnings.map((w, i) => (
              <div key={i} style={{ padding: '8px 12px', color: '#eab308' }}><Badge tone="amber">WARN</Badge> {w}</div>
            ))}
          </Panel>
        </>
      )}
    </div>
  );
}
