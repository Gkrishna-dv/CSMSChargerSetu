import { useCallback, useEffect, useState } from 'react';
import { Download, RefreshCw, Square, Upload } from 'lucide-react';
import { apiFetch, dataMode } from '../../core/api/client';
import { Badge, Panel, TableView, downloadCsv, downloadPdf } from '../../core/ui/controls';
import OcppConsole from './OcppConsole';
import type { Row } from '../../data/types';

type ConnectedRow = {
  charger_id: string;
  connection_id: string;
  connected_at: string;
  uptime_seconds: number;
  remote_address: string;
  subprotocol: string;
  auth_method: string;
  last_heartbeat: string;
};

type OcppSubTab = 'Charger Logs' | 'OCPP Operations' | 'Transaction Logs' | 'Firmware & Diagnostics';

const TABS: OcppSubTab[] = ['Charger Logs', 'OCPP Operations', 'Transaction Logs', 'Firmware & Diagnostics'];

export default function OcppPage({
  onToast,
  chargers = [],
  liveTick = 0,
}: {
  onToast: (msg: string) => void;
  chargers?: Row[];
  liveTick?: number;
}) {
  const [charger, setCharger] = useState('');
  const [tab, setTab] = useState<OcppSubTab>('OCPP Operations');
  const [logs, setLogs] = useState<Row[]>([]);
  const [sessions, setSessions] = useState<Row[]>([]);
  const [connected, setConnected] = useState<ConnectedRow[]>([]);
  const [direction, setDirection] = useState('');
  const [level, setLevel] = useState('');
  const [search, setSearch] = useState('');
  const [paused, setPaused] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [notes, setNotes] = useState('');
  const [firmwareFiles, setFirmwareFiles] = useState<Row[]>([]);
  const [busy, setBusy] = useState(false);

  const loadAll = useCallback(async () => {
    if (dataMode === 'mock') return;
    try {
      const qs = new URLSearchParams();
      if (charger) qs.set('charger_id', charger);
      if (direction) qs.set('direction', direction);
      if (level) qs.set('level', level);
      if (search.trim()) qs.set('search', search.trim());
      qs.set('limit', '200');

      const sesQs = new URLSearchParams();
      if (charger) sesQs.set('charger_id', charger);
      sesQs.set('limit', '100');

      const [connData, logData, sesData] = await Promise.all([
        apiFetch<ConnectedRow[]>('/ocpp/connected').catch(() => []),
        apiFetch<Row[]>(`/ocpp/logs?${qs.toString()}`).catch(() => []),
        apiFetch<Row[]>(`/sessions?${sesQs.toString()}`).catch(() => []),
      ]);
      setConnected(connData);
      if (!paused) setLogs(logData);
      setSessions(sesData);
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Unable to load OCPP data.');
    }
  }, [charger, direction, level, search, paused, onToast]);

  useEffect(() => {
    void loadAll();
  }, [loadAll, liveTick]);

  const stopSession = async (sessionId: string) => {
    setBusy(true);
    try {
      const res = await apiFetch<{ command_status: string; confirmed: boolean }>(`/sessions/${encodeURIComponent(sessionId)}/stop`, {
        method: 'POST',
      });
      onToast(res.confirmed ? `RemoteStopTransaction confirmed: ${res.command_status}` : `Stop not confirmed: ${res.command_status}`);
      await loadAll();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not stop session.');
    } finally {
      setBusy(false);
    }
  };

  const uploadFirmware = async () => {
    if (!file || !charger) {
      onToast('Select a charger and firmware file first.');
      return;
    }
    const fd = new FormData();
    fd.append('file', file);
    fd.append('notes', notes);
    try {
      const res = await fetch(`/api/v1/chargers/${encodeURIComponent(charger)}/firmware`, {
        method: 'POST',
        body: fd,
        credentials: 'include',
      });
      if (!res.ok) throw new Error('Firmware upload failed.');
      const saved = (await res.json()) as Row;
      setFirmwareFiles((cur) => [saved, ...cur]);
      setFile(null);
      setNotes('');
      onToast('Firmware metadata recorded.');
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Upload failed.');
    }
  };

  const tabStyle = (active: boolean): React.CSSProperties => ({
    background: 'transparent',
    border: 'none',
    borderBottom: active ? '2px solid #499d73' : '2px solid transparent',
    color: active ? '#6ee7b7' : 'var(--muted)',
    fontWeight: active ? 600 : 500,
    fontSize: '13.5px',
    padding: '10px 18px',
    cursor: 'pointer',
    marginBottom: '-1px',
    whiteSpace: 'nowrap',
  });

  const enrichedChargers = chargers
    .map((row) => {
      const id = String(row.charger_id || row.id || '');
      const live = connected.some((c) => c.charger_id === id) || Boolean(row.is_online);
      return { ...row, charger_id: id, live_connected: live } as Row & { charger_id: string; live_connected: boolean };
    })
    .filter((c) => c.charger_id.length > 0);

  return (
    <div className="page-stack" style={{ gap: '16px' }}>
      {/* Clean Header matching screenshot */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <h1 style={{ margin: 0, fontSize: '20px', fontWeight: 700 }}>OCPP 1.6</h1>
          <Badge tone={connected.length > 0 ? 'green' : 'neutral'}>{connected.length} online</Badge>
        </div>
        <button type="button" className="button button-quiet" onClick={() => void loadAll()} style={{ padding: '6px 12px', fontSize: '12.5px' }}>
          <RefreshCw size={13} /> Refresh
        </button>
      </div>

      {/* 4 Underline Tabs matching screenshot */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '4px', borderBottom: '1px solid var(--border)', overflowX: 'auto' }}>
        {TABS.map((value) => (
          <button key={value} type="button" style={tabStyle(tab === value)} onClick={() => setTab(value)}>
            {value}
          </button>
        ))}
      </div>

      {tab === 'OCPP Operations' && (
        <OcppConsole
          chargerId={charger}
          chargers={enrichedChargers}
          onChargerChange={setCharger}
          onCommandComplete={() => void loadAll()}
        />
      )}

      {tab === 'Charger Logs' && (
        <Panel
          title="Persistent OCPP logs"
          subtitle={`${charger || 'All chargers'} · Correlation IDs, CALL / CALLRESULT / CALLERROR`}
          action={
            <div className="toolbar-actions">
              <select className="control-select" value={charger} onChange={(e) => setCharger(e.target.value)}>
                <option value="">All Chargers</option>
                {enrichedChargers.map((c) => (
                  <option key={String(c.charger_id)} value={String(c.charger_id)}>
                    {String(c.charger_id)} ({c.live_connected ? 'Online' : 'Offline'})
                  </option>
                ))}
              </select>
              <input
                className="control-select"
                placeholder="Search action / msg / ID..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
              <select className="control-select" value={direction} onChange={(e) => setDirection(e.target.value)}>
                <option value="">All Directions</option>
                <option value="received">Received</option>
                <option value="sent">Sent</option>
                <option value="system">System</option>
              </select>
              <select className="control-select" value={level} onChange={(e) => setLevel(e.target.value)}>
                <option value="">All Levels</option>
                <option value="INFO">INFO</option>
                <option value="WARN">WARN</option>
                <option value="ERROR">ERROR</option>
              </select>
              <button className="button button-quiet" onClick={() => setPaused((p) => !p)}>
                {paused ? '▶ Resume' : 'Ⅱ Pause'}
              </button>
              <button className="button button-quiet" onClick={() => downloadCsv(logs, 'ocpp-logs.csv')}>
                <Download size={14} /> CSV
              </button>
              <button className="button button-quiet" onClick={() => downloadPdf(logs, 'ocpp-logs.pdf')}>
                PDF
              </button>
            </div>
          }
        >
          <div className="log-stream-state">
            <i className={`live-dot ${paused ? 'paused' : ''}`} />
            {paused ? 'Live refresh paused' : `${logs.length} persistent log entries loaded`}
          </div>
          <TableView
            columns={[
              { key: 'timestamp', label: 'TIME', render: (v) => String(v || '').replace('T', ' ').slice(0, 19) },
              { key: 'charger_id', label: 'CHARGER' },
              { key: 'frame_type', label: 'FRAME', render: (v) => <Badge tone={v === 'CALLERROR' ? 'red' : v === 'CALLRESULT' ? 'green' : 'blue'}>{String(v || 'EVENT')}</Badge> },
              { key: 'level', label: 'LEVEL', render: (v) => <Badge tone={v === 'ERROR' ? 'red' : v === 'WARN' ? 'amber' : 'neutral'}>{String(v)}</Badge> },
              { key: 'action', label: 'ACTION' },
              { key: 'direction', label: 'DIR' },
              { key: 'message_id', label: 'CORR ID', render: (v) => <code className="json-inline">{String(v || '').slice(0, 10) || '—'}</code> },
              { key: 'status', label: 'STATUS' },
              { key: 'duration_ms', label: 'MS', align: 'right', render: (v) => (v !== null && v !== undefined && v !== '' ? `${v} ms` : '—') },
              { key: 'message', label: 'PAYLOAD', render: (v) => <code className="json-inline">{String(v || '').slice(0, 110)}</code> },
            ]}
            rows={logs}
            pageSize={15}
            empty="No OCPP events recorded yet. Connect a charger to stream live protocol logs."
          />
        </Panel>
      )}

      {tab === 'Transaction Logs' && (
        <Panel
          title="Transaction logs"
          subtitle={`${charger || 'All chargers'} · Charging transactions`}
          action={
            <button className="button button-quiet" onClick={() => downloadCsv(sessions, 'ocpp-transactions.csv')}>
              <Download size={14} /> Export CSV
            </button>
          }
        >
          <TableView
            columns={[
              { key: 'transaction_id', label: 'SESSION ID' },
              { key: 'ocpp_transaction_id', label: 'OCPP TX' },
              { key: 'started_at', label: 'STARTED', render: (v) => String(v || '').replace('T', ' ').slice(0, 19) },
              { key: 'charger_id', label: 'CHARGER' },
              { key: 'connector_no', label: 'CONN' },
              { key: 'id_tag', label: 'ID TAG' },
              { key: 'energy_kwh', label: 'ENERGY', render: (v) => `${Number(v || 0).toFixed(3)} kWh` },
              { key: 'duration_seconds', label: 'DURATION', render: (v) => `${Math.floor(Number(v || 0) / 60)}m ${Number(v || 0) % 60}s` },
              {
                key: 'status',
                label: 'STATUS',
                render: (v) => {
                  const s = String(v || '');
                  return <Badge tone={s === 'Completed' ? 'green' : s === 'Charging' ? 'blue' : s === 'Interrupted' ? 'red' : 'amber'}>{s}</Badge>;
                },
              },
              {
                key: 'actions',
                label: 'ACTION',
                render: (_v, row) =>
                  ['Charging', 'Stopping'].includes(String(row.status)) ? (
                    <button className="button button-danger-quiet" disabled={busy} onClick={(e) => { e.stopPropagation(); void stopSession(String(row.transaction_id)); }}>
                      <Square size={12} /> Stop
                    </button>
                  ) : null,
              },
            ]}
            rows={sessions}
            empty="No transactions yet."
          />
        </Panel>
      )}

      {tab === 'Firmware & Diagnostics' && (
        <div className="firmware-grid">
          <Panel title="Upload firmware" subtitle="Add firmware package metadata for a charger.">
            <label className="field">
              <span>Target Charger</span>
              <select value={charger} onChange={(e) => setCharger(e.target.value)}>
                <option value="">Select Charger</option>
                {enrichedChargers.map((c) => (
                  <option key={String(c.charger_id)} value={String(c.charger_id)}>
                    {String(c.charger_id)}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Choose File</span>
              <input type="file" onChange={(event) => setFile(event.target.files?.[0] || null)} />
            </label>
            <label className="field">
              <span>Notes (optional)</span>
              <textarea rows={3} value={notes} onChange={(event) => setNotes(event.target.value)} placeholder="Release notes or deployment instructions" />
            </label>
            <button className="button button-primary" disabled={!file || !charger} onClick={() => void uploadFirmware()}>
              <Upload size={15} /> Upload
            </button>
          </Panel>
          <Panel title="Firmware files" subtitle="Uploaded firmware records">
            {firmwareFiles.length === 0 ? (
              <div className="muted-empty">No firmware files uploaded in this session.</div>
            ) : (
              firmwareFiles.map((fw, index) => (
                <div key={`${fw.filename}-${index}`} className="firmware-row">
                  <div>
                    <b>{String(fw.filename)}</b>
                    <small>{String(fw.notes || 'Uploaded')}</small>
                  </div>
                  <Badge tone="blue">{String(fw.status || 'Uploaded')}</Badge>
                </div>
              ))
            )}
          </Panel>
        </div>
      )}
    </div>
  );
}
