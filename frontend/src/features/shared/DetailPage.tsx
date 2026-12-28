import { useCallback, useEffect, useState } from 'react';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  Bolt,
  CheckCircle2,
  Clipboard,
  Clock3,
  Download,
  KeyRound,
  MapPin,
  Pencil,
  QrCode,
  RefreshCw,
  Signal,
  Square,
  Trash2,
  Zap,
} from 'lucide-react';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { QRCodeSVG } from 'qrcode.react';
import { apiFetch, dataMode } from '../../core/api/client';
import { Badge, Field, MetricCard, Modal, PageHeading, Panel, TableView, downloadCsv, downloadPdf } from '../../core/ui/controls';
import OcppConsole from '../ocpp/OcppConsole';
import type { Row } from '../../data/types';

const chargerTabs = [
  'Connectors & Live',
  'Health & Telemetry',
  'OCPP 1.6 Ops',
  'Charger Logs',
  'Recent Sessions',
  'Connection & Fault History',
  'Specifications & Config',
];
const stationTabs = ['Chargers', 'Sessions', 'Station Info'];

const toneForStatus = (value: unknown) => {
  const s = String(value || '').toLowerCase();
  if (['online', 'available', 'active', 'completed', 'accepted', 'unlocked', 'operative'].includes(s)) return 'green';
  if (['charging', 'starting', 'stopping'].includes(s)) return 'blue';
  if (['faulted', 'offline', 'failed', 'interrupted', 'rejected', 'timeout', 'callerror'].includes(s)) return 'red';
  return 'amber';
};

const formatRupees = (n: unknown) => `₹${Number(n || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const formatDuration = (sec: unknown) => {
  const s = Math.max(0, Number(sec || 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  return h > 0 ? `${h}h ${m}m` : m > 0 ? `${m}m ${r}s` : `${r}s`;
};

export default function DetailPage({
  onToast,
  liveTick = 0,
  onDataChanged,
}: {
  onToast: (msg: string) => void;
  liveTick?: number;
  onDataChanged?: () => void;
}) {
  const { id = '' } = useParams();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const isCharger = pathname.startsWith('/chargers/');

  const [details, setDetails] = useState<Record<string, any> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [tab, setTab] = useState(isCharger ? chargerTabs[0] : stationTabs[0]);
  const [editing, setEditing] = useState(false);
  const [editDraft, setEditDraft] = useState<Record<string, string>>({});
  const [qrOpen, setQrOpen] = useState(false);
  const [credModal, setCredModal] = useState(false);
  const [credForm, setCredForm] = useState({ auth_enabled: true, secret: '', clear_secret: false });
  const [connectorModal, setConnectorModal] = useState<Row | null>(null);
  const [connectorForm, setConnectorForm] = useState({ connector_type: 'CCS2', current_type: 'DC', max_power_kw: '60', mac_address: '' });
  const [tariffs, setTariffs] = useState<Row[]>([]);
  const [paused, setPaused] = useState(false);
  const [logDirection, setLogDirection] = useState('');
  const [logLevel, setLogLevel] = useState('');

  useEffect(() => {
    setTab(isCharger ? chargerTabs[0] : stationTabs[0]);
  }, [isCharger, id]);

  const load = useCallback(async () => {
    if (dataMode === 'mock' || !id) return;
    setError('');
    try {
      const data = await apiFetch<Record<string, any>>(isCharger ? `/chargers/${encodeURIComponent(id)}` : `/stations/${encodeURIComponent(id)}`);
      setDetails(data);
      if (isCharger) {
        const tf = await apiFetch<Row[]>('/tariffs').catch(() => []);
        setTariffs(tf);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Record could not be loaded.');
    } finally {
      setLoading(false);
    }
  }, [id, isCharger]);

  useEffect(() => {
    if (!paused) void load();
  }, [load, liveTick, paused]);

  if (loading && !details) {
    return <div className="page-stack"><Panel><div className="muted-empty">Loading {isCharger ? 'charger' : 'station'} details…</div></Panel></div>;
  }

  if (error || !details) {
    return (
      <div className="page-stack">
        <PageHeading
          title={isCharger ? 'Charger not found' : 'Station not found'}
          subtitle={error || 'No matching record exists.'}
          actions={<button className="button button-quiet" onClick={() => navigate(isCharger ? '/chargers' : '/stations')}><ArrowLeft size={15} />Back</button>}
        />
      </div>
    );
  }

  const charger = details.charger || {};
  const station = details.station || {};
  const connectors: Row[] = details.connectors || [];
  const logs: Row[] = details.logs || [];
  const sessions: Row[] = details.sessions || [];
  const incidents: Row[] = details.incidents || [];
  const connections: Row[] = details.connections || [];
  const telemetry: Row[] = details.telemetry || [];
  const commands: Row[] = details.commands || [];
  const stationChargers: Row[] = details.chargers || [];
  const configEntries = Object.entries((charger.configuration || {}) as Record<string, { value?: unknown; readonly?: boolean }>);

  const filteredLogs = logs.filter((l) => {
    if (logDirection && String(l.direction) !== logDirection) return false;
    if (logLevel && String(l.level) !== logLevel) return false;
    return true;
  });

  const openFaults = incidents.filter((i) => i.status === 'Faulted' && !i.resolved);
  const title = isCharger ? String(charger.charger_id || id) : String(station.name || id);

  const saveEdit = async () => {
    try {
      if (isCharger) {
        await apiFetch(`/chargers/${encodeURIComponent(title)}`, {
          method: 'PUT',
          body: JSON.stringify({
            model: editDraft.model,
            manufacturer: editDraft.manufacturer,
            serial_number: editDraft.serial_number,
            power_kw: Number(editDraft.power_kw || charger.power_kw),
            heartbeat_interval: Number(editDraft.heartbeat_interval || 60),
            tariff_id: editDraft.tariff_id ? Number(editDraft.tariff_id) : null,
          }),
        });
      } else {
        await apiFetch(`/stations/${station.id}`, {
          method: 'PUT',
          body: JSON.stringify({
            name: editDraft.name,
            address: editDraft.address,
            city: editDraft.city,
            state: editDraft.state,
            status: editDraft.status,
            latitude: Number(editDraft.latitude || 0),
            longitude: Number(editDraft.longitude || 0),
            onsite_contact: editDraft.onsite_contact,
            emergency_contact: editDraft.emergency_contact,
            operating_hours: editDraft.operating_hours,
          }),
        });
      }
      setEditing(false);
      onToast(`${isCharger ? 'Charger' : 'Station'} updated.`);
      await load();
      onDataChanged?.();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Update failed.');
    }
  };

  const deleteRecord = async () => {
    if (!window.confirm(`Delete ${isCharger ? 'charger' : 'station'} ${title}?`)) return;
    try {
      await apiFetch(isCharger ? `/chargers/${encodeURIComponent(title)}` : `/stations/${station.id}`, { method: 'DELETE' });
      onToast(`${isCharger ? 'Charger' : 'Station'} deleted.`);
      onDataChanged?.();
      navigate(isCharger ? '/chargers' : '/stations');
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Delete failed.');
    }
  };

  const saveCredentials = async () => {
    try {
      await apiFetch(`/chargers/${encodeURIComponent(title)}/credentials`, {
        method: 'POST',
        body: JSON.stringify({
          auth_enabled: credForm.auth_enabled,
          secret: credForm.secret.trim() || null,
          clear_secret: credForm.clear_secret,
        }),
      });
      setCredModal(false);
      setCredForm({ auth_enabled: true, secret: '', clear_secret: false });
      onToast('Device credentials updated.');
      await load();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not update credentials.');
    }
  };

  const saveConnector = async () => {
    if (!connectorModal) return;
    try {
      await apiFetch(`/chargers/${encodeURIComponent(title)}/connectors/${connectorModal.connector_no}`, {
        method: 'PUT',
        body: JSON.stringify({
          connector_type: connectorForm.connector_type,
          current_type: connectorForm.current_type,
          max_power_kw: Number(connectorForm.max_power_kw || 0),
          mac_address: connectorForm.mac_address,
        }),
      });
      setConnectorModal(null);
      onToast('Connector updated.');
      await load();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Connector update failed.');
    }
  };

  const resolveIncident = async (incidentId: number) => {
    try {
      await apiFetch(`/monitoring/faults/${incidentId}/resolve`, { method: 'POST' });
      onToast('Incident marked resolved.');
      await load();
      onDataChanged?.();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Failed to resolve incident.');
    }
  };

  const stopSession = async (sessionId: string) => {
    try {
      const res = await apiFetch<{ command_status: string; confirmed: boolean }>(`/sessions/${encodeURIComponent(sessionId)}/stop`, { method: 'POST' });
      onToast(res.confirmed ? `RemoteStopTransaction confirmed: ${res.command_status}` : `Stop not confirmed: ${res.command_status}`);
      await load();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Remote stop failed.');
    }
  };

  const wsUrl = `${window.location.protocol === 'https:' ? 'wss:' : 'ws:'}//${window.location.host}/ws/ocpp/${title}`;

  return (
    <div className="page-stack detail-page">
      <div className="detail-back">
        <button className="button button-quiet" onClick={() => navigate(isCharger ? '/chargers' : '/stations')}>
          <ArrowLeft size={15} /> Back to {isCharger ? 'Chargers' : 'Stations'}
        </button>
        <span className="breadcrumb">{isCharger ? 'Chargers' : 'Stations'} <b>›</b> <strong>{title}</strong></span>
      </div>

      <PageHeading
        eyebrow={`${isCharger ? 'CHARGER' : 'STATION'} DETAIL`}
        title={title}
        subtitle={
          isCharger
            ? `${charger.station || '—'} · ${charger.manufacturer || '—'} ${charger.model || ''} · ${charger.power_kw || 0} kW ${charger.power_type || ''}`
            : `${station.city || station.address || 'Location not set'} · ${station.charger_count || 0} chargers`
        }
        actions={
          <>
            <button className="button button-quiet" onClick={() => void load()}><RefreshCw size={14} /> Refresh</button>
            {isCharger && (
              <>
                <Badge tone={toneForStatus(charger.live_connected || charger.is_online ? charger.status : 'Offline')}>
                  {charger.live_connected || charger.is_online ? String(charger.status || 'Online') : 'Offline'}
                </Badge>
                <Badge tone="blue"><Zap size={12} /> {charger.power_kw} kW</Badge>
                <button className="button button-quiet" onClick={() => { setCredForm({ auth_enabled: Boolean(charger.auth_enabled), secret: '', clear_secret: false }); setCredModal(true); }}>
                  <KeyRound size={14} /> Auth
                </button>
                <button className="button button-quiet" onClick={() => setQrOpen(true)}><QrCode size={14} /> QR</button>
              </>
            )}
            <button
              className="button button-primary"
              onClick={() => {
                setEditDraft(
                  isCharger
                    ? {
                        model: String(charger.model || ''),
                        manufacturer: String(charger.manufacturer || ''),
                        serial_number: String(charger.serial_number || ''),
                        power_kw: String(charger.power_kw || 0),
                        heartbeat_interval: String(charger.heartbeat_interval || 60),
                        tariff_id: charger.tariff?.id ? String(charger.tariff.id) : '',
                      }
                    : {
                        name: String(station.name || ''),
                        address: String(station.address || ''),
                        city: String(station.city || ''),
                        state: String(station.state || ''),
                        status: String(station.status || 'Active'),
                        latitude: String(station.latitude || 0),
                        longitude: String(station.longitude || 0),
                        onsite_contact: String(station.onsite_contact || ''),
                        emergency_contact: String(station.emergency_contact || ''),
                        operating_hours: String(station.operating_hours || '24 hours'),
                      },
                );
                setEditing(true);
              }}
            >
              <Pencil size={14} /> Edit
            </button>
            <button className="button button-danger-quiet" onClick={() => void deleteRecord()}>
              <Trash2 size={14} /> Delete
            </button>
          </>
        }
      />

      {isCharger && openFaults.length > 0 && (
        <div className="panel" style={{ padding: '12px 16px', borderColor: 'rgba(239,68,68,0.45)', background: 'rgba(239,68,68,0.08)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <AlertTriangle size={18} color="#ef4444" />
            <span><b>Active Fault:</b> {String(openFaults[0].error_code)} (Connector {String(openFaults[0].connector_no)}) {openFaults[0].info ? `· ${String(openFaults[0].info)}` : ''}</span>
          </div>
          <button className="button button-quiet" onClick={() => void resolveIncident(Number(openFaults[0].id))}>
            <CheckCircle2 size={14} /> Mark resolved
          </button>
        </div>
      )}

      {!isCharger && (
        <>
          <div className="detail-kpis">
            <MetricCard label="ONLINE CHARGERS" value={`${station.online_chargers || 0}/${station.charger_count || 0}`} icon={<Signal size={16} />} tone="green" />
            <MetricCard label="LIVE SESSIONS" value={String(station.live_sessions || 0)} icon={<Zap size={16} />} tone="blue" />
            <MetricCard label="ENERGY DELIVERED" value={`${Number(station.total_energy_kwh || 0).toFixed(2)} kWh`} icon={<Bolt size={16} />} tone="amber" />
            <MetricCard label="TOTAL REVENUE" value={formatRupees(station.total_revenue_inr)} icon={<Clock3 size={16} />} tone="violet" />
          </div>
        </>
      )}

      {isCharger && (
        <div className="detail-kpis charger-kpis">
          <MetricCard label="POWER (LIVE)" value={charger.latest_power_kw !== null && charger.latest_power_kw !== undefined ? `${Number(charger.latest_power_kw).toFixed(2)} kW` : '—'} meta={`Capacity ${charger.power_kw} kW`} icon={<Zap size={16} />} tone="blue" />
          <MetricCard label="VOLTAGE" value={charger.latest_voltage_v !== null && charger.latest_voltage_v !== undefined ? `${Number(charger.latest_voltage_v).toFixed(1)} V` : '—'} icon={<Activity size={16} />} tone="violet" />
          <MetricCard label="CURRENT" value={charger.latest_current_a !== null && charger.latest_current_a !== undefined ? `${Number(charger.latest_current_a).toFixed(1)} A` : '—'} icon={<Signal size={16} />} tone="amber" />
          <MetricCard label="TOTAL ENERGY" value={`${Number(charger.total_energy_kwh || 0).toFixed(3)} kWh`} meta={charger.latest_soc_percent != null ? `Last SoC ${charger.latest_soc_percent}%` : 'Lifetime'} icon={<Bolt size={16} />} tone="green" />
          <MetricCard label="LAST HEARTBEAT" value={charger.last_heartbeat ? String(charger.last_heartbeat).replace('T', ' ').slice(11, 19) : '—'} meta={charger.last_communication ? `Comm ${String(charger.last_communication).replace('T', ' ').slice(11, 19)}` : 'No traffic yet'} icon={<Clock3 size={16} />} />
        </div>
      )}

      <div className="page-tabs detail-tabs">
        {(isCharger ? chargerTabs : stationTabs).map((t) => (
          <button key={t} className={tab === t ? 'active' : ''} onClick={() => setTab(t)}>
            {t}
          </button>
        ))}
      </div>

      {/* STATION TABS */}
      {!isCharger && tab === 'Chargers' && (
        <Panel title="Chargers at this station" subtitle="Click any charger to open live monitoring & OCPP control">
          <TableView
            columns={[
              { key: 'charger_id', label: 'CHARGER' },
              { key: 'manufacturer', label: 'VENDOR' },
              { key: 'model', label: 'MODEL' },
              { key: 'power', label: 'POWER' },
              { key: 'connectors', label: 'CONNS' },
              { key: 'last_heartbeat', label: 'LAST HEARTBEAT', render: (v) => (v ? String(v).replace('T', ' ').slice(0, 19) : '—') },
              { key: 'status', label: 'STATUS', render: (v) => <Badge tone={toneForStatus(v)}>{String(v)}</Badge> },
            ]}
            rows={stationChargers}
            onRowClick={(r) => navigate(`/chargers/${encodeURIComponent(String(r.charger_id))}`)}
            empty="No chargers assigned to this station yet."
          />
        </Panel>
      )}

      {!isCharger && tab === 'Sessions' && (
        <Panel title="Station sessions" subtitle="Charging sessions at this station" action={<button className="button button-quiet" onClick={() => downloadCsv(sessions, `station-${station.id}-sessions.csv`)}><Download size={14} /> CSV</button>}>
          <TableView columns={sessionColumns(stopSession)} rows={sessions} empty="No sessions recorded at this station." />
        </Panel>
      )}

      {!isCharger && tab === 'Station Info' && (
        <Panel title="Station information" subtitle="Site address, GPS coordinates, and contacts">
          <div className="spec-grid">
            <Spec label="Station name" value={String(station.name || '—')} />
            <Spec label="Address" value={String(station.address || '—')} />
            <Spec label="City / State" value={`${station.city || '—'}, ${station.state || '—'}`} />
            <Spec label="Postal Code" value={String(station.postal_code || '—')} />
            <Spec label="Coordinates" value={`${Number(station.latitude || 0).toFixed(5)}, ${Number(station.longitude || 0).toFixed(5)}`} copy />
            <Spec label="Timezone" value={String(station.timezone || 'Asia/Kolkata')} />
            <Spec label="Operating hours" value={String(station.operating_hours || '24 hours')} />
            <Spec label="On-site person" value={String(station.onsite_person_name || '—')} />
            <Spec label="On-site contact" value={String(station.onsite_contact || '—')} />
            <Spec label="Emergency contact" value={String(station.emergency_contact || '—')} />
          </div>
          <p style={{ marginTop: '12px', color: 'var(--muted)', display: 'flex', alignItems: 'center', gap: '6px' }}>
            <MapPin size={14} /> Coordinates are plotted automatically on the Analytics Network Map.
          </p>
        </Panel>
      )}

      {/* CHARGER TABS */}
      {isCharger && tab === 'Connectors & Live' && (
        <Panel title="Connectors & live status" subtitle={`${connectors.length} connector(s) · Availability: ${charger.availability || 'Operative'}`}>
          <div className="connector-grid">
            {connectors.map((c) => (
              <div className="connector-card" key={String(c.connector_no)}>
                <div className="connector-top">
                  <div>
                    <span className="connector-number">{String(c.connector_no)}</span>
                    <b>Connector {String(c.connector_no)}</b>
                  </div>
                  <Badge tone={toneForStatus(c.status)}>{String(c.status || 'Offline')}</Badge>
                </div>
                <div className="connector-power">
                  <span>{String(c.current_type || 'DC')} · {String(c.connector_type || 'CCS2')}</span>
                  <b>{c.power_kw != null ? `${Number(c.power_kw).toFixed(2)} kW live` : 'Idle'}</b>
                  <small>Max {String(c.max_power_kw || charger.power_kw)} kW · {String(c.availability || 'Operative')}</small>
                </div>
                <div className="connector-session">
                  {c.voltage_v != null || c.current_a != null
                    ? `${c.voltage_v ?? '—'} V · ${c.current_a ?? '—'} A${c.soc_percent != null ? ` · SoC ${c.soc_percent}%` : ''}`
                    : 'No live MeterValues yet'}
                </div>
                {c.error_code && c.error_code !== 'NoError' && (
                  <div style={{ color: '#ef4444', fontSize: '12px', marginTop: '4px' }}>
                    Error: {String(c.error_code)} {c.info ? `(${String(c.info)})` : ''}
                  </div>
                )}
                {c.active_transaction_id && (
                  <div style={{ fontSize: '12px', color: 'var(--accent)', marginTop: '4px' }}>
                    Active TX: {String(c.active_transaction_id)}
                  </div>
                )}
                <div className="connector-mac">
                  <span>{String(c.mac_address || 'No MAC')}</span>
                  <button
                    className="text-link"
                    onClick={() => {
                      setConnectorModal(c);
                      setConnectorForm({
                        connector_type: String(c.connector_type || 'CCS2'),
                        current_type: String(c.current_type || 'DC'),
                        max_power_kw: String(c.max_power_kw || charger.power_kw || 60),
                        mac_address: String(c.mac_address || ''),
                      });
                    }}
                  >
                    Edit
                  </button>
                </div>
              </div>
            ))}
          </div>
        </Panel>
      )}

      {isCharger && tab === 'Health & Telemetry' && (
        <div className="health-charts">
          <Panel title="Power delivery (kW)" subtitle="Historical MeterValues samples">
            {telemetry.length === 0 ? (
              <div className="muted-empty">No MeterValues telemetry recorded yet.</div>
            ) : (
              <div className="health-chart" style={{ height: '260px' }}>
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={telemetry}>
                    <CartesianGrid stroke="var(--border)" strokeDasharray="3 5" vertical={false} />
                    <XAxis dataKey="timestamp" tickFormatter={(v) => String(v).slice(11, 19)} tick={{ fill: 'var(--muted)', fontSize: 10 }} />
                    <YAxis tick={{ fill: 'var(--muted)', fontSize: 10 }} />
                    <Tooltip contentStyle={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8 }} />
                    <Line dataKey="power_kw" name="Power (kW)" stroke="#34d399" dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </Panel>
          <Panel title="Voltage & Current" subtitle="Electrical telemetry over time">
            {telemetry.length === 0 ? (
              <div className="muted-empty">No voltage/current telemetry recorded yet.</div>
            ) : (
              <div className="health-chart" style={{ height: '260px' }}>
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={telemetry}>
                    <CartesianGrid stroke="var(--border)" strokeDasharray="3 5" vertical={false} />
                    <XAxis dataKey="timestamp" tickFormatter={(v) => String(v).slice(11, 19)} tick={{ fill: 'var(--muted)', fontSize: 10 }} />
                    <YAxis tick={{ fill: 'var(--muted)', fontSize: 10 }} />
                    <Tooltip contentStyle={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8 }} />
                    <Line dataKey="voltage_v" name="Voltage (V)" stroke="#3b82f6" dot={false} />
                    <Line dataKey="current_a" name="Current (A)" stroke="#eab308" dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </Panel>
        </div>
      )}

      {isCharger && tab === 'OCPP 1.6 Ops' && (
        <>
          <Panel title="Remote control" subtitle="Commands wait for real charger confirmation.">
            <OcppConsole chargerId={title} showSelector={false} onCommandComplete={() => void load()} />
          </Panel>
          <Panel title="Recent remote commands" subtitle="Audit trail for this charger">
            <TableView
              columns={[
                { key: 'created_at', label: 'TIME', render: (v) => String(v || '').replace('T', ' ').slice(0, 19) },
                { key: 'action', label: 'ACTION' },
                { key: 'status', label: 'STATUS', render: (v) => <Badge tone={toneForStatus(v)}>{String(v)}</Badge> },
                { key: 'initiated_by', label: 'BY' },
                { key: 'duration_ms', label: 'LATENCY', render: (v) => (v != null ? `${v} ms` : '—') },
                { key: 'error_description', label: 'DETAIL' },
              ]}
              rows={commands}
              pageSize={10}
              empty="No remote commands sent to this charger yet."
            />
          </Panel>
        </>
      )}

      {isCharger && tab === 'Charger Logs' && (
        <Panel
          title="Persistent OCPP logs"
          subtitle={`${title} · ${filteredLogs.length} events`}
          action={
            <div className="toolbar-actions">
              <select className="control-select" value={logDirection} onChange={(e) => setLogDirection(e.target.value)}>
                <option value="">All Directions</option>
                <option value="received">Received</option>
                <option value="sent">Sent</option>
                <option value="system">System</option>
              </select>
              <select className="control-select" value={logLevel} onChange={(e) => setLogLevel(e.target.value)}>
                <option value="">All Levels</option>
                <option value="INFO">INFO</option>
                <option value="WARN">WARN</option>
                <option value="ERROR">ERROR</option>
              </select>
              <button className="button button-quiet" onClick={() => setPaused((p) => !p)}>{paused ? '▶ Resume' : 'Ⅱ Pause'}</button>
              <button className="button button-quiet" onClick={() => downloadCsv(filteredLogs, `${title}-logs.csv`)}><Download size={14} /> CSV</button>
              <button className="button button-quiet" onClick={() => downloadPdf(filteredLogs, `${title}-logs.pdf`)}>PDF</button>
            </div>
          }
        >
          <TableView
            columns={[
              { key: 'timestamp', label: 'TIME', render: (v) => String(v || '').replace('T', ' ').slice(0, 19) },
              { key: 'frame_type', label: 'FRAME', render: (v) => <Badge tone="blue">{String(v || 'EVENT')}</Badge> },
              { key: 'level', label: 'LEVEL', render: (v) => <Badge tone={v === 'ERROR' ? 'red' : v === 'WARN' ? 'amber' : 'neutral'}>{String(v)}</Badge> },
              { key: 'action', label: 'ACTION' },
              { key: 'direction', label: 'DIR' },
              { key: 'message_id', label: 'CORR ID', render: (v) => <code className="json-inline">{String(v || '').slice(0, 10) || '—'}</code> },
              { key: 'message', label: 'PAYLOAD', render: (v) => <code className="json-inline">{String(v || '').slice(0, 120)}</code> },
            ]}
            rows={filteredLogs}
            pageSize={15}
            empty="No logs recorded yet."
          />
        </Panel>
      )}

      {isCharger && tab === 'Recent Sessions' && (
        <Panel title="Charging sessions" subtitle={`Sessions on ${title}`} action={<button className="button button-quiet" onClick={() => downloadCsv(sessions, `${title}-sessions.csv`)}><Download size={14} /> CSV</button>}>
          <TableView columns={sessionColumns(stopSession)} rows={sessions} empty="No charging sessions yet." />
        </Panel>
      )}

      {isCharger && tab === 'Connection & Fault History' && (
        <div className="page-stack">
          <Panel title="Connection & reconnection history" subtitle="WebSocket lifecycle audit">
            <TableView
              columns={[
                { key: 'event_type', label: 'EVENT', render: (v) => <Badge tone={v === 'connected' || v === 'reconnected' ? 'green' : v === 'auth_failed' || v === 'rejected' ? 'red' : 'amber'}>{String(v)}</Badge> },
                { key: 'connected_at', label: 'CONNECTED', render: (v) => String(v || '').replace('T', ' ').slice(0, 19) },
                { key: 'disconnected_at', label: 'DISCONNECTED', render: (v) => (v ? String(v).replace('T', ' ').slice(0, 19) : 'Active') },
                { key: 'duration_seconds', label: 'DURATION', render: (v) => (v != null ? formatDuration(v) : '—') },
                { key: 'subprotocol', label: 'PROTO' },
                { key: 'remote_address', label: 'REMOTE' },
                { key: 'reason', label: 'REASON' },
              ]}
              rows={connections}
              pageSize={10}
              empty="No connection events recorded yet."
            />
          </Panel>
          <Panel title="Status & fault incidents" subtitle="Offline outages and OCPP fault notifications">
            <TableView
              columns={[
                { key: 'status', label: 'STATUS', render: (v) => <Badge tone={toneForStatus(v)}>{String(v)}</Badge> },
                { key: 'connector_no', label: 'CONN' },
                { key: 'error_code', label: 'ERROR CODE' },
                { key: 'info', label: 'INFO' },
                { key: 'started_at', label: 'STARTED', render: (v) => String(v || '').replace('T', ' ').slice(0, 19) },
                { key: 'duration', label: 'DURATION' },
                {
                  key: 'resolved',
                  label: 'STATE',
                  render: (v, row) =>
                    v ? (
                      <Badge tone="green">Resolved</Badge>
                    ) : (
                      <button className="button button-quiet table-action" onClick={() => void resolveIncident(Number(row.id))}>Resolve</button>
                    ),
                },
              ]}
              rows={incidents}
              pageSize={10}
              empty="No incidents recorded yet."
            />
          </Panel>
        </div>
      )}

      {isCharger && tab === 'Specifications & Config' && (
        <div className="page-stack">
          <Panel title="Charger specifications" subtitle="Identity reported via BootNotification and registration">
            <div className="spec-grid">
              <Spec label="Charger ID" value={title} copy />
              <Spec label="WebSocket URL" value={wsUrl} copy />
              <Spec label="Manufacturer" value={String(charger.manufacturer || '—')} />
              <Spec label="Model" value={String(charger.model || '—')} />
              <Spec label="Serial Number" value={String(charger.serial_number || charger.charge_point_serial_number || '—')} />
              <Spec label="Charge Box Serial" value={String(charger.charge_box_serial_number || '—')} />
              <Spec label="Firmware Version" value={String(charger.firmware_version || '—')} />
              <Spec label="OCPP Protocol" value={String(charger.subprotocol || charger.ocpp_protocol || 'ocpp1.6')} />
              <Spec label="Heartbeat Interval" value={`${charger.heartbeat_interval || 60} s`} />
              <Spec label="Power Capacity" value={`${charger.power_kw || 0} kW (${charger.power_type || 'DC'})`} />
              <Spec label="Assigned Tariff" value={charger.tariff ? `${charger.tariff.name} (₹${charger.tariff.selling_price}/kWh)` : 'None'} />
              <Spec label="Device Auth" value={charger.auth_enabled ? (charger.has_auth_secret ? 'Basic Auth Secret Set' : 'Registered ID Only') : 'Disabled'} />
              <Spec label="ICCID / IMSI" value={`${charger.iccid || '—'} / ${charger.imsi || '—'}`} />
              <Spec label="Meter Type / Serial" value={`${charger.meter_type || '—'} / ${charger.meter_serial_number || '—'}`} />
            </div>
          </Panel>
          <Panel title="Cached OCPP Configuration" subtitle="Populated when charger confirms GetConfiguration / ChangeConfiguration">
            {configEntries.length === 0 ? (
              <div className="muted-empty">No configuration keys reported yet. Run GetConfiguration in OCPP 1.6 Ops.</div>
            ) : (
              <TableView
                columns={[
                  { key: 'key', label: 'KEY' },
                  { key: 'value', label: 'VALUE' },
                  { key: 'readonly', label: 'READ ONLY', render: (v) => (v ? 'Yes' : 'No') },
                ]}
                rows={configEntries.map(([key, meta]) => ({ key, value: String(meta?.value ?? ''), readonly: Boolean(meta?.readonly) }))}
                pageSize={20}
              />
            )}
          </Panel>
        </div>
      )}

      {/* Edit Modal */}
      {editing && (
        <Modal
          title={`Edit ${isCharger ? 'Charger' : 'Station'}`}
          subtitle="Saved directly to the CSMS database."
          onClose={() => setEditing(false)}
          footer={
            <>
              <button className="button button-quiet" onClick={() => setEditing(false)}>Cancel</button>
              <button className="button button-primary" onClick={() => void saveEdit()}>Save changes</button>
            </>
          }
        >
          {isCharger ? (
            <div className="form-grid">
              <Field label="Manufacturer"><input value={editDraft.manufacturer || ''} onChange={(e) => setEditDraft({ ...editDraft, manufacturer: e.target.value })} /></Field>
              <Field label="Model"><input value={editDraft.model || ''} onChange={(e) => setEditDraft({ ...editDraft, model: e.target.value })} /></Field>
              <Field label="Serial Number"><input value={editDraft.serial_number || ''} onChange={(e) => setEditDraft({ ...editDraft, serial_number: e.target.value })} /></Field>
              <Field label="Power (kW)"><input type="number" step="any" value={editDraft.power_kw || ''} onChange={(e) => setEditDraft({ ...editDraft, power_kw: e.target.value })} /></Field>
              <Field label="Heartbeat Interval (s)"><input type="number" value={editDraft.heartbeat_interval || '60'} onChange={(e) => setEditDraft({ ...editDraft, heartbeat_interval: e.target.value })} /></Field>
              <Field label="Assigned Tariff">
                <select value={editDraft.tariff_id || ''} onChange={(e) => setEditDraft({ ...editDraft, tariff_id: e.target.value })}>
                  <option value="">None</option>
                  {tariffs.map((t) => <option key={String(t.id)} value={String(t.id)}>{String(t.name)} (₹{String(t.selling_price)}/kWh)</option>)}
                </select>
              </Field>
            </div>
          ) : (
            <div className="form-grid">
              <Field label="Station Name"><input value={editDraft.name || ''} onChange={(e) => setEditDraft({ ...editDraft, name: e.target.value })} /></Field>
              <Field label="Status"><select value={editDraft.status || 'Active'} onChange={(e) => setEditDraft({ ...editDraft, status: e.target.value })}><option>Active</option><option>Pending setup</option><option>Inactive</option></select></Field>
              <Field label="Address"><input value={editDraft.address || ''} onChange={(e) => setEditDraft({ ...editDraft, address: e.target.value })} /></Field>
              <Field label="City"><input value={editDraft.city || ''} onChange={(e) => setEditDraft({ ...editDraft, city: e.target.value })} /></Field>
              <Field label="Latitude"><input type="number" step="any" value={editDraft.latitude || ''} onChange={(e) => setEditDraft({ ...editDraft, latitude: e.target.value })} /></Field>
              <Field label="Longitude"><input type="number" step="any" value={editDraft.longitude || ''} onChange={(e) => setEditDraft({ ...editDraft, longitude: e.target.value })} /></Field>
              <Field label="On-site Contact"><input value={editDraft.onsite_contact || ''} onChange={(e) => setEditDraft({ ...editDraft, onsite_contact: e.target.value })} /></Field>
              <Field label="Operating Hours"><input value={editDraft.operating_hours || ''} onChange={(e) => setEditDraft({ ...editDraft, operating_hours: e.target.value })} /></Field>
            </div>
          )}
        </Modal>
      )}

      {/* Credentials Modal */}
      {credModal && (
        <Modal
          title="OCPP Device Authentication"
          subtitle={`Manage WebSocket access for ${title}`}
          onClose={() => setCredModal(false)}
          footer={
            <>
              <button className="button button-quiet" onClick={() => setCredModal(false)}>Cancel</button>
              <button className="button button-primary" onClick={() => void saveCredentials()}>Save credentials</button>
            </>
          }
        >
          <div className="form-grid">
            <label className="access-option">
              <input type="checkbox" checked={credForm.auth_enabled} onChange={(e) => setCredForm({ ...credForm, auth_enabled: e.target.checked })} />
              <span><b>Allow charger connections</b><small>Disable to immediately block this charger ID on /ws/ocpp.</small></span>
            </label>
            <Field label="New Basic Auth Secret (min 8 chars)" hint="Stored as an Argon2 hash. Never returned in plaintext.">
              <input type="password" value={credForm.secret} onChange={(e) => setCredForm({ ...credForm, secret: e.target.value, clear_secret: false })} placeholder="Leave blank to keep current secret" />
            </Field>
            <label className="access-option">
              <input type="checkbox" checked={credForm.clear_secret} onChange={(e) => setCredForm({ ...credForm, clear_secret: e.target.checked, secret: '' })} />
              <span><b>Clear existing secret</b><small>Reverts to registered-ID-only authentication (dev mode).</small></span>
            </label>
          </div>
        </Modal>
      )}

      {/* Connector Edit Modal */}
      {connectorModal && (
        <Modal
          title={`Edit Connector ${String(connectorModal.connector_no)}`}
          subtitle={title}
          onClose={() => setConnectorModal(null)}
          footer={
            <>
              <button className="button button-quiet" onClick={() => setConnectorModal(null)}>Cancel</button>
              <button className="button button-primary" onClick={() => void saveConnector()}>Save connector</button>
            </>
          }
        >
          <div className="form-grid">
            <Field label="Connector Type"><input value={connectorForm.connector_type} onChange={(e) => setConnectorForm({ ...connectorForm, connector_type: e.target.value })} /></Field>
            <Field label="Current Type"><select value={connectorForm.current_type} onChange={(e) => setConnectorForm({ ...connectorForm, current_type: e.target.value })}><option>DC</option><option>AC</option></select></Field>
            <Field label="Max Power (kW)"><input type="number" step="any" value={connectorForm.max_power_kw} onChange={(e) => setConnectorForm({ ...connectorForm, max_power_kw: e.target.value })} /></Field>
            <Field label="MAC Address"><input value={connectorForm.mac_address} onChange={(e) => setConnectorForm({ ...connectorForm, mac_address: e.target.value })} /></Field>
          </div>
        </Modal>
      )}

      {qrOpen && (
        <Modal title="Charger QR code" subtitle={`Scan to open ${title}`} onClose={() => setQrOpen(false)} footer={<><button className="button button-quiet" onClick={() => setQrOpen(false)}>Close</button><button className="button button-primary" onClick={() => window.print()}>Print sticker</button></>}>
          <div className="qr-preview">
            <div className="qr-box"><QRCodeSVG value={`${window.location.origin}/qr/${encodeURIComponent(title)}`} size={180} bgColor="#ffffff" fgColor="#0b111a" level="H" includeMargin /></div>
            <b>{title}</b>
            <code>{window.location.origin}/qr/{title}</code>
          </div>
        </Modal>
      )}
    </div>
  );
}

function sessionColumns(onStop: (id: string) => void) {
  return [
    { key: 'transaction_id', label: 'SESSION ID' },
    { key: 'ocpp_transaction_id', label: 'TX' },
    { key: 'started_at', label: 'STARTED', render: (v: unknown) => String(v || '').replace('T', ' ').slice(0, 19) },
    { key: 'connector_no', label: 'CONN' },
    { key: 'id_tag', label: 'ID TAG' },
    { key: 'energy_kwh', label: 'ENERGY', render: (v: unknown) => `${Number(v || 0).toFixed(3)} kWh` },
    { key: 'duration_seconds', label: 'DURATION', render: (v: unknown) => formatDuration(v) },
    { key: 'amount_inr', label: 'AMOUNT', render: (v: unknown) => formatRupees(v) },
    { key: 'status', label: 'STATUS', render: (v: unknown) => <Badge tone={toneForStatus(v)}>{String(v)}</Badge> },
    {
      key: 'actions',
      label: 'ACTION',
      render: (_v: unknown, row: Row) =>
        ['Charging', 'Stopping'].includes(String(row.status)) ? (
          <button className="button button-danger-quiet table-action" onClick={() => onStop(String(row.transaction_id))}>
            <Square size={12} /> Stop
          </button>
        ) : null,
    },
  ];
}

function Spec({ label, value, copy = false }: { label: string; value: string; copy?: boolean }) {
  return (
    <div className="spec-item">
      <small>{label}</small>
      <div>
        <b>{value}</b>
        {copy && <button className="icon-button" onClick={() => navigator.clipboard?.writeText(value)}><Clipboard size={13} /></button>}
      </div>
    </div>
  );
}
