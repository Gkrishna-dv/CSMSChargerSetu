import { useCallback, useEffect, useState } from 'react';
import { Save } from 'lucide-react';
import { apiFetch, dataMode } from '../../core/api/client';
import { Badge, Field, PageHeading, Panel, TableView } from '../../core/ui/controls';
import type { Row } from '../../data/types';

export default function CapabilitiesPage({
  chargers = [],
  onToast,
}: {
  chargers?: Row[];
  onToast: (msg: string) => void;
}) {
  const [list, setList] = useState<Row[]>([]);
  const [chargerId, setChargerId] = useState('');
  const [form, setForm] = useState({
    ocpp_version: '1.6J',
    hardware_version: '',
    connector_count: '2',
    cabinet_max_power_kw: '120',
    max_voltage_v: '1000',
    max_current_a: '250',
    thermal_limit_kw: '120',
    simultaneous_guns_supported: true,
    smart_charging_supported: true,
    firmware_update_supported: true,
    supported_actions: 'RemoteStartTransaction,RemoteStopTransaction,Reset,UnlockConnector,ChangeAvailability,GetConfiguration,ChangeConfiguration,TriggerMessage,SetChargingProfile,UpdateFirmware',
    verified_source: '',
  });
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!chargerId && chargers.length > 0) {
      setChargerId(String(chargers[0].charger_id || chargers[0].id || ''));
    }
  }, [chargerId, chargers]);

  const loadList = useCallback(async () => {
    if (dataMode === 'mock') return;
    try {
      const rows = await apiFetch<Row[]>('/upgrade/capabilities');
      setList(rows);
    } catch {
      setList([]);
    }
  }, []);

  useEffect(() => {
    void loadList();
  }, [loadList]);

  useEffect(() => {
    if (!chargerId || dataMode === 'mock') return;
    apiFetch<Record<string, any>>(`/upgrade/chargers/${encodeURIComponent(chargerId)}/capability`)
      .then((cap) => {
        setForm({
          ocpp_version: String(cap.ocpp_version || '1.6J'),
          hardware_version: String(cap.hardware_version || ''),
          connector_count: String(cap.connector_count || 1),
          cabinet_max_power_kw: cap.cabinet_max_power_kw != null ? String(cap.cabinet_max_power_kw) : '',
          max_voltage_v: cap.max_voltage_v != null ? String(cap.max_voltage_v) : '',
          max_current_a: cap.max_current_a != null ? String(cap.max_current_a) : '',
          thermal_limit_kw: cap.thermal_limit_kw != null ? String(cap.thermal_limit_kw) : '',
          simultaneous_guns_supported: Boolean(cap.simultaneous_guns_supported),
          smart_charging_supported: Boolean(cap.smart_charging_supported),
          firmware_update_supported: Boolean(cap.firmware_update_supported),
          supported_actions: Array.isArray(cap.supported_actions) ? cap.supported_actions.join(',') : '',
          verified_source: String(cap.verified_source || ''),
        });
      })
      .catch(() => undefined);
  }, [chargerId]);

  const save = async () => {
    if (!chargerId) {
      onToast('Select a charger first.');
      return;
    }
    setBusy(true);
    try {
      await apiFetch(`/upgrade/chargers/${encodeURIComponent(chargerId)}/capability`, {
        method: 'PUT',
        body: JSON.stringify({
          ocpp_version: form.ocpp_version,
          hardware_version: form.hardware_version,
          connector_count: Number(form.connector_count || 1),
          cabinet_max_power_kw: form.cabinet_max_power_kw ? Number(form.cabinet_max_power_kw) : null,
          max_voltage_v: form.max_voltage_v ? Number(form.max_voltage_v) : null,
          max_current_a: form.max_current_a ? Number(form.max_current_a) : null,
          thermal_limit_kw: form.thermal_limit_kw ? Number(form.thermal_limit_kw) : null,
          simultaneous_guns_supported: form.simultaneous_guns_supported,
          smart_charging_supported: form.smart_charging_supported,
          firmware_update_supported: form.firmware_update_supported,
          supported_actions: form.supported_actions.split(',').map((s) => s.trim()).filter(Boolean),
          verified_source: form.verified_source,
        }),
      });
      onToast(`Capability profile saved for ${chargerId}.`);
      await loadList();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Save failed.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page-stack">
      <PageHeading
        title="Charger Hardware Capabilities"
        subtitle="Define OCPP version, voltage/current envelopes, Smart Charging, dual-gun, and firmware support used to validate operations."
      />

      <Panel title="Configure Capability Profile">
        <div className="form-grid">
          <Field label="Charger *">
            <select value={chargerId} onChange={(e) => setChargerId(e.target.value)}>
              <option value="">{chargers.length ? 'Select Charger' : 'No chargers'}</option>
              {chargers.map((c) => {
                const id = String(c.charger_id || c.id);
                return <option key={id} value={id}>{id}</option>;
              })}
            </select>
          </Field>
          <Field label="OCPP Version"><input value={form.ocpp_version} onChange={(e) => setForm({ ...form, ocpp_version: e.target.value })} /></Field>
          <Field label="Hardware Version"><input value={form.hardware_version} onChange={(e) => setForm({ ...form, hardware_version: e.target.value })} /></Field>
          <Field label="Connector Count"><input type="number" min={1} value={form.connector_count} onChange={(e) => setForm({ ...form, connector_count: e.target.value })} /></Field>
          <Field label="Cabinet Max Power (kW)"><input type="number" step="any" value={form.cabinet_max_power_kw} onChange={(e) => setForm({ ...form, cabinet_max_power_kw: e.target.value })} /></Field>
          <Field label="Max Voltage (V)"><input type="number" step="any" value={form.max_voltage_v} onChange={(e) => setForm({ ...form, max_voltage_v: e.target.value })} /></Field>
          <Field label="Max Current (A)"><input type="number" step="any" value={form.max_current_a} onChange={(e) => setForm({ ...form, max_current_a: e.target.value })} /></Field>
          <Field label="Thermal Limit (kW)"><input type="number" step="any" value={form.thermal_limit_kw} onChange={(e) => setForm({ ...form, thermal_limit_kw: e.target.value })} /></Field>
          <Field label="Verified Datasheet / Source"><input value={form.verified_source} onChange={(e) => setForm({ ...form, verified_source: e.target.value })} /></Field>
        </div>
        <div className="form-grid" style={{ marginTop: '12px' }}>
          <label className="access-option"><input type="checkbox" checked={form.simultaneous_guns_supported} onChange={(e) => setForm({ ...form, simultaneous_guns_supported: e.target.checked })} /><span><b>Simultaneous Dual-Gun Charging</b></span></label>
          <label className="access-option"><input type="checkbox" checked={form.smart_charging_supported} onChange={(e) => setForm({ ...form, smart_charging_supported: e.target.checked })} /><span><b>OCPP Smart Charging (SetChargingProfile)</b></span></label>
          <label className="access-option"><input type="checkbox" checked={form.firmware_update_supported} onChange={(e) => setForm({ ...form, firmware_update_supported: e.target.checked })} /><span><b>Firmware Update (UpdateFirmware)</b></span></label>
        </div>
        <div style={{ marginTop: '12px' }}>
          <Field label="Supported Remote Actions (comma-separated)">
            <input value={form.supported_actions} onChange={(e) => setForm({ ...form, supported_actions: e.target.value })} />
          </Field>
        </div>
        <div className="execute-row" style={{ marginTop: '14px' }}>
          <span>Operations in OCPP Ops, Power Allocation, and Firmware Jobs validate against this profile.</span>
          <button className="button button-primary" disabled={busy || !chargerId} onClick={() => void save()}><Save size={14} /> {busy ? 'Saving…' : 'Save Capability'}</button>
        </div>
      </Panel>

      <Panel title="Configured Charger Profiles">
        <TableView
          columns={[
            { key: 'charger_id', label: 'CHARGER' },
            { key: 'ocpp_version', label: 'OCPP' },
            { key: 'connector_count', label: 'CONNS' },
            { key: 'cabinet_max_power_kw', label: 'MAX KW' },
            { key: 'max_voltage_v', label: 'MAX V' },
            { key: 'simultaneous_guns_supported', label: 'DUAL GUN', render: (v) => <Badge tone={v ? 'green' : 'neutral'}>{v ? 'Yes' : 'No'}</Badge> },
            { key: 'smart_charging_supported', label: 'SMART CHG', render: (v) => <Badge tone={v ? 'green' : 'neutral'}>{v ? 'Yes' : 'No'}</Badge> },
            { key: 'firmware_update_supported', label: 'FW UPD', render: (v) => <Badge tone={v ? 'green' : 'neutral'}>{v ? 'Yes' : 'No'}</Badge> },
          ]}
          rows={list}
          empty="No capability profiles configured yet."
        />
      </Panel>
    </div>
  );
}
