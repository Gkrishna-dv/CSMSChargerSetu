import { useCallback, useEffect, useState } from 'react';
import { Bolt, Play, RefreshCw } from 'lucide-react';
import { apiFetch, dataMode } from '../../core/api/client';
import { Badge, Field, MetricCard, PageHeading, Panel, TableView } from '../../core/ui/controls';
import type { Row } from '../../data/types';

type GunInput = {
  connector_no: number;
  requested_kw: string;
  vehicle_limit_kw: string;
  max_power_kw: string;
  cable_limit_kw: string;
  voltage_v: string;
  vehicle_max_current_a: string;
  priority: string;
};

type AllocationResult = {
  state: string;
  budget_kw: number;
  remaining_kw: number;
  allocations: {
    connector_no: number;
    requested_kw: number;
    allocated_kw: number;
    safety_state: string;
    profile_applied?: boolean;
    profile_status?: string;
  }[];
};

export default function PowerAllocationPage({
  chargers = [],
  onToast,
}: {
  chargers?: Row[];
  onToast: (msg: string) => void;
}) {
  const [chargerId, setChargerId] = useState('');
  const [availableKw, setAvailableKw] = useState('120');
  const [siteLimitKw, setSiteLimitKw] = useState('');
  const [thermalLimitKw, setThermalLimitKw] = useState('');
  const [applyOcpp, setApplyOcpp] = useState(true);
  const [guns, setGuns] = useState<GunInput[]>([
    { connector_no: 1, requested_kw: '60', vehicle_limit_kw: '60', max_power_kw: '120', cable_limit_kw: '120', voltage_v: '400', vehicle_max_current_a: '200', priority: '1' },
    { connector_no: 2, requested_kw: '40', vehicle_limit_kw: '40', max_power_kw: '120', cable_limit_kw: '120', voltage_v: '400', vehicle_max_current_a: '150', priority: '1' },
  ]);
  const [result, setResult] = useState<AllocationResult | null>(null);
  const [history, setHistory] = useState<Row[]>([]);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!chargerId && chargers.length > 0) {
      setChargerId(String(chargers[0].charger_id || chargers[0].id || ''));
    }
  }, [chargerId, chargers]);

  const loadHistory = useCallback(async () => {
    if (!chargerId || dataMode === 'mock') return;
    try {
      const rows = await apiFetch<Row[]>(`/upgrade/chargers/${encodeURIComponent(chargerId)}/power-allocation`);
      setHistory(rows);
    } catch {
      setHistory([]);
    }
  }, [chargerId]);

  useEffect(() => {
    void loadHistory();
  }, [loadHistory]);

  const updateGun = (idx: number, key: keyof GunInput, val: string) => {
    setGuns((cur) => cur.map((g, i) => (i === idx ? { ...g, [key]: val } : g)));
  };

  const runAllocation = async () => {
    if (!chargerId) {
      onToast('Select a charger first.');
      return;
    }
    setBusy(true);
    try {
      const nowIso = new Date().toISOString();
      const body = {
        charger_id: chargerId,
        available_power_kw: Number(availableKw || 120),
        ...(siteLimitKw.trim() ? { site_limit_kw: Number(siteLimitKw) } : {}),
        ...(thermalLimitKw.trim() ? { thermal_limit_kw: Number(thermalLimitKw) } : {}),
        apply_ocpp_profiles: applyOcpp,
        guns: guns.map((g) => ({
          connector_no: g.connector_no,
          requested_kw: Number(g.requested_kw || 0),
          vehicle_limit_kw: Number(g.vehicle_limit_kw || 0),
          max_power_kw: Number(g.max_power_kw || 0),
          cable_limit_kw: Number(g.cable_limit_kw || 0),
          voltage_v: Number(g.voltage_v || 400),
          vehicle_max_current_a: Number(g.vehicle_max_current_a || 200),
          priority: Number(g.priority || 0),
          telemetry_at: nowIso,
          telemetry_source: 'live_operator_input',
        })),
      };
      const res = await apiFetch<AllocationResult>('/upgrade/power-allocation/calculate', {
        method: 'POST',
        body: JSON.stringify(body),
      });
      setResult(res);
      onToast(`Power allocation computed (${res.state}).`);
      await loadHistory();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Power allocation failed.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page-stack">
      <PageHeading
        title="Intelligent Dual-Gun Power Allocation"
        subtitle="Safe power sharing across simultaneous connectors with hardware, thermal, grid, and OCPP 1.6 Smart Charging verification."
        actions={
          <>
            <label className="inline-label">
              <span>Charger</span>
              <select value={chargerId} onChange={(e) => setChargerId(e.target.value)}>
                <option value="">{chargers.length ? 'Select charger' : 'No chargers'}</option>
                {chargers.map((c) => {
                  const id = String(c.charger_id || c.id);
                  return <option key={id} value={id}>{id}</option>;
                })}
              </select>
            </label>
            <button className="button button-quiet" onClick={() => void loadHistory()}><RefreshCw size={14} /> Refresh</button>
          </>
        }
      />

      <Panel title="Allocation Parameters" subtitle="Configure cabinet budget, site grid cap, thermal limit, and gun demands">
        <div className="form-grid">
          <Field label="Available Charger Power (kW)"><input type="number" value={availableKw} onChange={(e) => setAvailableKw(e.target.value)} /></Field>
          <Field label="Station Grid Limit (kW, optional)"><input type="number" value={siteLimitKw} onChange={(e) => setSiteLimitKw(e.target.value)} placeholder="Use station default" /></Field>
          <Field label="Thermal Limit (kW, optional)"><input type="number" value={thermalLimitKw} onChange={(e) => setThermalLimitKw(e.target.value)} placeholder="Use capability default" /></Field>
          <label className="access-option">
            <input type="checkbox" checked={applyOcpp} onChange={(e) => setApplyOcpp(e.target.checked)} />
            <span><b>Dispatch OCPP SetChargingProfile</b><small>Sends TxProfile/TxDefaultProfile when smart charging is supported & online.</small></span>
          </label>
        </div>

        <div className="connector-grid" style={{ marginTop: '16px' }}>
          {guns.map((g, idx) => (
            <div key={g.connector_no} className="connector-card">
              <div className="connector-top">
                <b>Gun / Connector {g.connector_no}</b>
                <Badge tone="blue">Active Demand</Badge>
              </div>
              <div className="form-grid" style={{ marginTop: '8px' }}>
                <Field label="Requested (kW)"><input type="number" value={g.requested_kw} onChange={(e) => updateGun(idx, 'requested_kw', e.target.value)} /></Field>
                <Field label="Vehicle Max (kW)"><input type="number" value={g.vehicle_limit_kw} onChange={(e) => updateGun(idx, 'vehicle_limit_kw', e.target.value)} /></Field>
                <Field label="Connector Max (kW)"><input type="number" value={g.max_power_kw} onChange={(e) => updateGun(idx, 'max_power_kw', e.target.value)} /></Field>
                <Field label="Cable Limit (kW)"><input type="number" value={g.cable_limit_kw} onChange={(e) => updateGun(idx, 'cable_limit_kw', e.target.value)} /></Field>
                <Field label="Voltage (V)"><input type="number" value={g.voltage_v} onChange={(e) => updateGun(idx, 'voltage_v', e.target.value)} /></Field>
                <Field label="Max Current (A)"><input type="number" value={g.vehicle_max_current_a} onChange={(e) => updateGun(idx, 'vehicle_max_current_a', e.target.value)} /></Field>
              </div>
            </div>
          ))}
        </div>

        <div className="execute-row" style={{ marginTop: '16px' }}>
          <span>Requires configured Charger Capability profile. Stale telemetry automatically receives 0 kW.</span>
          <button className="button button-primary" disabled={busy || !chargerId} onClick={() => void runAllocation()}>
            <Play size={14} /> {busy ? 'Allocating…' : 'Calculate & Apply'}
          </button>
        </div>
      </Panel>

      {result && (
        <>
          <div className="detail-kpis">
            <MetricCard label="STATE" value={result.state} icon={<Bolt size={16} />} tone={result.state === 'allocated' ? 'green' : 'red'} />
            <MetricCard label="EFFECTIVE BUDGET" value={`${result.budget_kw} kW`} icon={<Bolt size={16} />} tone="blue" />
            <MetricCard label="REMAINING POWER" value={`${result.remaining_kw} kW`} icon={<Bolt size={16} />} tone="amber" />
          </div>
          <Panel title="Latest Allocation Output">
            <TableView
              columns={[
                { key: 'connector_no', label: 'CONNECTOR' },
                { key: 'requested_kw', label: 'REQUESTED (kW)' },
                { key: 'allocated_kw', label: 'ALLOCATED (kW)' },
                { key: 'safety_state', label: 'SAFETY STATE', render: (v) => <Badge tone={v === 'safe' ? 'green' : 'red'}>{String(v)}</Badge> },
                { key: 'profile_applied', label: 'OCPP APPLIED', render: (v) => <Badge tone={v ? 'green' : 'neutral'}>{v ? 'Yes' : 'No'}</Badge> },
                { key: 'profile_status', label: 'OCPP STATUS' },
              ]}
              rows={result.allocations as unknown as Row[]}
            />
          </Panel>
        </>
      )}

      <Panel title="Allocation History" subtitle={`Recorded decisions for ${chargerId || 'charger'}`}>
        <TableView
          columns={[
            { key: 'created_at', label: 'TIME', render: (v) => String(v || '').replace('T', ' ').slice(0, 19) },
            { key: 'connector_no', label: 'CONN' },
            { key: 'requested_kw', label: 'REQ (kW)' },
            { key: 'allocated_kw', label: 'ALLOC (kW)' },
            { key: 'safety_state', label: 'SAFETY', render: (v) => <Badge tone={v === 'safe' ? 'green' : 'red'}>{String(v)}</Badge> },
            { key: 'profile_applied', label: 'PROFILE', render: (v, r) => <Badge tone={v ? 'green' : 'neutral'}>{String(r.profile_status || (v ? 'Accepted' : '—'))}</Badge> },
          ]}
          rows={history}
          pageSize={15}
          empty="No allocation records yet."
        />
      </Panel>
    </div>
  );
}
