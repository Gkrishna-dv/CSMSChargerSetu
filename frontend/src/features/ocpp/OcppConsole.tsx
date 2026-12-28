import { useEffect, useMemo, useState } from 'react';
import { Send, Trash2, X } from 'lucide-react';
import { apiFetch, dataMode } from '../../core/api/client';
import { OCPP_CATEGORIES, ocppCommands, type OcppCommandSpec } from '../../config/ocpp.config';
import { Badge, Field } from '../../core/ui/controls';
import type { Row } from '../../data/types';

type CommandResult = {
  status: string;
  message_id?: string;
  confirmed?: boolean;
  duration_ms?: number;
  error_code?: string;
  response?: unknown;
  detail?: string;
  live?: boolean;
};

type OperationEntry = {
  uid: string;
  timestamp: string;
  chargerId: string;
  label: string;
  action: string;
  requestFrame: unknown;
  result: CommandResult;
};

export default function OcppConsole({
  chargerId = '',
  chargers = [],
  onChargerChange,
  onCommandComplete,
  showSelector = true,
}: {
  chargerId?: string;
  chargers?: Row[];
  onChargerChange?: (id: string) => void;
  onCommandComplete?: (result: CommandResult) => void;
  showSelector?: boolean;
}) {
  const [selectedCharger, setSelectedCharger] = useState(chargerId);
  const [activeOp, setActiveOp] = useState<OcppCommandSpec | null>(null);
  const [payload, setPayload] = useState<Record<string, string>>({});
  const [search, setSearch] = useState('');
  const [busy, setBusy] = useState(false);
  const [history, setHistory] = useState<OperationEntry[]>([]);

  useEffect(() => {
    setSelectedCharger(chargerId);
  }, [chargerId]);

  const selectOperation = (op: OcppCommandSpec) => {
    setActiveOp(op);
    const defaults: Record<string, string> = {};
    for (const f of op.fields) {
      if (f.defaultValue !== undefined) defaults[f.name] = f.defaultValue;
    }
    setPayload(defaults);
  };

  const buildPayload = (op: OcppCommandSpec): { body: Record<string, unknown>; error?: string } => {
    const body: Record<string, unknown> = { ...(op.presetPayload || {}) };
    for (const field of op.fields) {
      const raw = (payload[field.name] ?? '').trim();
      if (!raw) {
        if (field.required) return { body, error: `${field.label} is required.` };
        continue;
      }
      if (field.type === 'number') {
        const num = Number(raw);
        if (!Number.isFinite(num)) return { body, error: `${field.label} must be a valid number.` };
        body[field.name] = num;
      } else if (field.type === 'json') {
        try {
          body[field.name] = JSON.parse(raw);
        } catch {
          return { body, error: `${field.label} must be valid JSON.` };
        }
      } else if (op.action === 'GetConfiguration' && field.name === 'key') {
        body.key = raw.split(',').map((k) => k.trim()).filter(Boolean);
      } else {
        body[field.name] = raw;
      }
    }
    return { body };
  };

  const sendOperation = async () => {
    if (!activeOp) return;
    if (!selectedCharger) {
      const errRes: CommandResult = {
        status: 'NoChargerSelected',
        confirmed: false,
        detail: 'Please select a charger from the dropdown before sending.',
      };
      setHistory((cur) => [
        {
          uid: `${Date.now()}-${Math.random()}`,
          timestamp: new Date().toLocaleTimeString(),
          chargerId: '—',
          label: activeOp.label,
          action: activeOp.action,
          requestFrame: [2, '<none>', activeOp.action, {}],
          result: errRes,
        },
        ...cur,
      ]);
      return;
    }

    const { body, error } = buildPayload(activeOp);
    if (error) {
      const errRes: CommandResult = { status: 'ValidationError', confirmed: false, detail: error };
      setHistory((cur) => [
        {
          uid: `${Date.now()}-${Math.random()}`,
          timestamp: new Date().toLocaleTimeString(),
          chargerId: selectedCharger,
          label: activeOp.label,
          action: activeOp.action,
          requestFrame: [2, '<validation-failed>', activeOp.action, body],
          result: errRes,
        },
        ...cur,
      ]);
      return;
    }

    setBusy(true);
    let res: CommandResult;
    try {
      if (dataMode === 'mock') {
        res = { status: 'NotConnected', confirmed: false, detail: 'Mock mode: no physical charger command was sent.' };
      } else {
        res = await apiFetch<CommandResult>('/ocpp/execute', {
          method: 'POST',
          body: JSON.stringify({ charger_id: selectedCharger, action: activeOp.action, payload: body }),
        });
        onCommandComplete?.(res);
      }
    } catch (e) {
      res = {
        status: 'RequestError',
        confirmed: false,
        detail: e instanceof Error ? e.message : 'API unavailable; no command was confirmed.',
      };
    } finally {
      setBusy(false);
    }

    setHistory((cur) => [
      {
        uid: `${Date.now()}-${Math.random()}`,
        timestamp: new Date().toLocaleTimeString(),
        chargerId: selectedCharger,
        label: activeOp.label,
        action: activeOp.action,
        requestFrame: [2, res.message_id || '<auto-uuid>', activeOp.action, body],
        result: res,
      },
      ...cur,
    ]);
  };

  const groupedCommands = useMemo(() => {
    const q = search.trim().toLowerCase();
    return OCPP_CATEGORIES.map((category) => ({
      category,
      items: ocppCommands.filter(
        (c) =>
          c.category === category &&
          (!q || c.label.toLowerCase().includes(q) || c.action.toLowerCase().includes(q) || c.category.toLowerCase().includes(q))
      ),
    })).filter((g) => g.items.length > 0);
  }, [search]);

  const toneForStatus = (status?: string) => {
    if (!status) return 'neutral';
    if (['Accepted', 'Unlocked', 'Scheduled', 'OK', 'RebootRequired'].includes(status)) return 'green';
    if (['CallError', 'Rejected', 'UnlockFailed', 'Timeout', 'NotConnected', 'ValidationError', 'RequestError', 'NoChargerSelected'].includes(status)) return 'red';
    return 'amber';
  };

  const selectStyle: React.CSSProperties = {
    background: 'var(--surface, #111827)',
    color: 'var(--text)',
    border: '1px solid var(--border)',
    borderRadius: '8px',
    padding: '9px 14px',
    fontSize: '13.5px',
    minWidth: '240px',
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
      {/* Top Select Charger Dropdown matching screenshot */}
      {showSelector && (
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '10px' }}>
          <select
            aria-label="Select Charger"
            style={selectStyle}
            value={selectedCharger}
            onChange={(e) => {
              setSelectedCharger(e.target.value);
              onChargerChange?.(e.target.value);
            }}
          >
            <option value="">Select Charger</option>
            {chargers.map((c) => {
              const cid = String(c.charger_id || c.id);
              const up = Boolean(c.live_connected || c.is_online);
              return (
                <option key={cid} value={cid}>
                  {cid} ({up ? 'Online' : 'Offline'})
                </option>
              );
            })}
          </select>

          {history.length > 0 && (
            <button
              type="button"
              className="button button-quiet"
              onClick={() => setHistory([])}
              style={{ fontSize: '12.5px', padding: '6px 12px' }}
            >
              <Trash2 size={13} /> Clear history
            </button>
          )}
        </div>
      )}

      {/* Two-column Operations Workbench matching screenshot */}
      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(230px, 265px) 1fr', gap: '16px', alignItems: 'start' }}>
        {/* Left Categorized Operations Sidebar */}
        <aside
          className="panel"
          style={{
            borderRadius: '10px',
            overflow: 'hidden',
            display: 'flex',
            flexDirection: 'column',
            maxHeight: '560px',
          }}
        >
          <div style={{ padding: '10px', borderBottom: '1px solid var(--border)' }}>
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search operations..."
              style={{
                width: '100%',
                boxSizing: 'border-box',
                background: 'transparent',
                border: 'none',
                outline: 'none',
                color: 'var(--text)',
                fontSize: '13px',
                padding: '4px 6px',
              }}
            />
          </div>

          <div style={{ overflowY: 'auto', flex: 1 }}>
            {groupedCommands.map((group) => (
              <div key={group.category}>
                <div
                  style={{
                    padding: '8px 14px',
                    fontSize: '11px',
                    fontWeight: 700,
                    letterSpacing: '0.06em',
                    color: 'var(--muted)',
                    background: 'rgba(148, 163, 184, 0.08)',
                    borderBottom: '1px solid var(--border)',
                    borderTop: '1px solid var(--border)',
                  }}
                >
                  {group.category}
                </div>
                {group.items.map((op) => {
                  const isActive = activeOp?.id === op.id;
                  return (
                    <button
                      key={op.id}
                      type="button"
                      onClick={() => selectOperation(op)}
                      style={{
                        width: '100%',
                        textAlign: 'left',
                        background: isActive ? 'rgba(73, 157, 115, 0.16)' : 'transparent',
                        color: isActive ? '#6ee7b7' : 'var(--text)',
                        border: 'none',
                        borderLeft: isActive ? '2px solid #499d73' : '2px solid transparent',
                        padding: '10px 14px',
                        fontSize: '13px',
                        fontWeight: isActive ? 600 : 400,
                        cursor: 'pointer',
                        display: 'block',
                      }}
                    >
                      {op.label}
                    </button>
                  );
                })}
              </div>
            ))}
            {groupedCommands.length === 0 && (
              <div style={{ padding: '20px 14px', fontSize: '12.5px', color: 'var(--muted)', textAlign: 'center' }}>
                No matching operations.
              </div>
            )}
          </div>
        </aside>

        {/* Right Side: Composer + Side-by-Side Request/Response Feed */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '14px', minWidth: 0 }}>
          {activeOp && (
            <section className="panel" style={{ padding: '16px 18px', borderRadius: '10px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '10px', marginBottom: '12px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                  <b style={{ fontSize: '14.5px' }}>{activeOp.label}</b>
                  <Badge tone="blue">{activeOp.action}</Badge>
                  <Badge tone="neutral">{activeOp.category}</Badge>
                </div>
                <button type="button" className="icon-button" aria-label="Close composer" onClick={() => setActiveOp(null)}>
                  <X size={15} />
                </button>
              </div>

              {activeOp.fields.length > 0 ? (
                <div className="form-grid" style={{ marginBottom: '14px' }}>
                  {activeOp.fields.map((f) => (
                    <Field key={f.name} label={`${f.label}${f.required ? ' *' : ''}`} hint={f.hint}>
                      {f.type === 'select' ? (
                        <select value={payload[f.name] ?? ''} onChange={(e) => setPayload({ ...payload, [f.name]: e.target.value })}>
                          {f.options?.map((opt) => (
                            <option key={opt} value={opt}>{opt || '— Any —'}</option>
                          ))}
                        </select>
                      ) : f.type === 'json' ? (
                        <textarea
                          rows={3}
                          value={payload[f.name] ?? ''}
                          onChange={(e) => setPayload({ ...payload, [f.name]: e.target.value })}
                          placeholder={f.placeholder}
                        />
                      ) : (
                        <input
                          type={f.type === 'number' ? 'number' : 'text'}
                          value={payload[f.name] ?? ''}
                          onChange={(e) => setPayload({ ...payload, [f.name]: e.target.value })}
                          placeholder={f.placeholder}
                        />
                      )}
                    </Field>
                  ))}
                </div>
              ) : (
                <div style={{ fontSize: '12.5px', color: 'var(--muted)', marginBottom: '12px' }}>
                  This OCPP 1.6J command takes no payload parameters.
                </div>
              )}

              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
                <span style={{ fontSize: '12px', color: 'var(--muted)' }}>
                  Waits for actual charger CALLRESULT/CALLERROR over WebSocket before confirming.
                </span>
                <button
                  type="button"
                  className="button button-primary"
                  disabled={busy}
                  onClick={() => void sendOperation()}
                  style={{ padding: '8px 16px', fontSize: '13px', fontWeight: 600 }}
                >
                  <Send size={13} /> {busy ? 'Sending…' : 'Send'}
                </button>
              </div>
            </section>
          )}

          {/* Empty State matching screenshot exactly */}
          {history.length === 0 ? (
            <section
              className="panel"
              style={{
                borderRadius: '10px',
                minHeight: activeOp ? '220px' : '320px',
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                justifyContent: 'center',
                textAlign: 'center',
                padding: '40px 24px',
                gap: '6px',
              }}
            >
              <div style={{ fontSize: '15px', fontWeight: 600, color: 'var(--text)' }}>No operations yet</div>
              <div style={{ fontSize: '13px', color: 'var(--muted)' }}>
                Select an operation from the left panel and click Send.
              </div>
              <div style={{ fontSize: '13px', color: 'var(--muted)' }}>
                Each operation will show the OCPP request sent and the charger&apos;s response side by side.
              </div>
            </section>
          ) : (
            history.map((entry) => (
              <section key={entry.uid} className="panel" style={{ borderRadius: '10px', padding: '14px 16px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', marginBottom: '10px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                    <b>{entry.label}</b>
                    <span style={{ fontSize: '12px', color: 'var(--muted)' }}>{entry.action}</span>
                    <Badge tone="neutral">{entry.chargerId}</Badge>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    {entry.result.duration_ms !== undefined && (
                      <span style={{ fontSize: '12px', color: 'var(--muted)' }}>{entry.result.duration_ms} ms</span>
                    )}
                    <Badge tone={toneForStatus(entry.result.status)}>{entry.result.status}</Badge>
                    <span style={{ fontSize: '11.5px', color: 'var(--muted)' }}>{entry.timestamp}</span>
                  </div>
                </div>

                {/* Side-by-side OCPP Request Sent & Charger Response */}
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: '12px' }}>
                  <div style={{ background: 'rgba(15,23,42,0.55)', border: '1px solid var(--border)', borderRadius: '8px', padding: '10px 12px', minWidth: 0 }}>
                    <div style={{ fontSize: '11px', fontWeight: 700, color: 'var(--muted)', marginBottom: '6px', letterSpacing: '0.04em' }}>
                      OCPP REQUEST SENT (CALL [2])
                    </div>
                    <pre style={{ margin: 0, fontSize: '12px', overflowX: 'auto', whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
                      {JSON.stringify(entry.requestFrame, null, 2)}
                    </pre>
                  </div>

                  <div style={{ background: 'rgba(15,23,42,0.55)', border: '1px solid var(--border)', borderRadius: '8px', padding: '10px 12px', minWidth: 0 }}>
                    <div style={{ fontSize: '11px', fontWeight: 700, color: 'var(--muted)', marginBottom: '6px', letterSpacing: '0.04em' }}>
                      CHARGER RESPONSE ({entry.result.confirmed ? 'DEVICE CONFIRMED' : 'UNCONFIRMED / ERROR'})
                    </div>
                    <pre style={{ margin: 0, fontSize: '12px', overflowX: 'auto', whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
                      {JSON.stringify(entry.result, null, 2)}
                    </pre>
                  </div>
                </div>
              </section>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
