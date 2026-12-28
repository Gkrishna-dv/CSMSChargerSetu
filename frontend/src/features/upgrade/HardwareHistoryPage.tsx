import { useCallback, useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { apiFetch, dataMode } from '../../core/api/client';
import { Badge, PageHeading, Panel, TableView } from '../../core/ui/controls';
import type { Row } from '../../data/types';

export default function HardwareHistoryPage({
  chargers = [],
  onToast,
}: {
  chargers?: Row[];
  onToast: (msg: string) => void;
}) {
  const [chargerId, setChargerId] = useState('');
  const [data, setData] = useState<{ power_allocations: Row[]; firmware_jobs: Row[]; incidents: Row[] }>({
    power_allocations: [],
    firmware_jobs: [],
    incidents: [],
  });

  const load = useCallback(async () => {
    if (dataMode === 'mock') return;
    try {
      const qs = chargerId ? `?charger_id=${encodeURIComponent(chargerId)}` : '';
      const res = await apiFetch<typeof data>(`/upgrade/hardware-history${qs}`);
      setData(res);
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not load hardware history.');
    }
  }, [chargerId, onToast]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="page-stack">
      <PageHeading
        title="Hardware History"
        subtitle="Audit trail of power allocations, firmware deployments, and hardware fault/status incidents."
        actions={
          <>
            <label className="inline-label">
              <span>Charger</span>
              <select value={chargerId} onChange={(e) => setChargerId(e.target.value)}>
                <option value="">All Chargers</option>
                {chargers.map((c) => {
                  const id = String(c.charger_id || c.id);
                  return <option key={id} value={id}>{id}</option>;
                })}
              </select>
            </label>
            <button className="button button-quiet" onClick={() => void load()}><RefreshCw size={14} /> Refresh</button>
          </>
        }
      />

      <Panel title="Power Allocation History">
        <TableView
          columns={[
            { key: 'created_at', label: 'TIME', render: (v) => String(v || '').replace('T', ' ').slice(0, 19) },
            { key: 'charger_id', label: 'CHARGER' },
            { key: 'connector_no', label: 'CONN' },
            { key: 'requested_kw', label: 'REQ (kW)' },
            { key: 'allocated_kw', label: 'ALLOC (kW)' },
            { key: 'safety_state', label: 'SAFETY', render: (v) => <Badge tone={v === 'safe' ? 'green' : 'red'}>{String(v)}</Badge> },
            { key: 'profile_status', label: 'OCPP PROFILE' },
          ]}
          rows={data.power_allocations}
          pageSize={10}
          empty="No power allocation history yet."
        />
      </Panel>

      <Panel title="Firmware Deployment History">
        <TableView
          columns={[
            { key: 'id', label: 'JOB #' },
            { key: 'charger_id', label: 'CHARGER' },
            { key: 'firmware_file_id', label: 'FW #' },
            { key: 'state', label: 'STATE', render: (v) => <Badge tone={v === 'completed' ? 'green' : v === 'failed' ? 'red' : 'blue'}>{String(v)}</Badge> },
            { key: 'last_status', label: 'LAST STATUS' },
            { key: 'started_at', label: 'STARTED', render: (v) => String(v || '').replace('T', ' ').slice(0, 19) },
            { key: 'completed_at', label: 'COMPLETED', render: (v) => String(v || '').replace('T', ' ').slice(0, 19) },
          ]}
          rows={data.firmware_jobs}
          pageSize={10}
          empty="No firmware deployment history yet."
        />
      </Panel>

      <Panel title="Hardware Fault & Status Incidents">
        <TableView
          columns={[
            { key: 'charger_id', label: 'CHARGER' },
            { key: 'connector_no', label: 'CONN' },
            { key: 'status', label: 'STATUS', render: (v) => <Badge tone={v === 'Faulted' ? 'red' : 'amber'}>{String(v)}</Badge> },
            { key: 'error_code', label: 'ERROR' },
            { key: 'started_at', label: 'STARTED', render: (v) => String(v || '').replace('T', ' ').slice(0, 19) },
            { key: 'duration', label: 'DURATION' },
            { key: 'resolved', label: 'RESOLVED', render: (v) => <Badge tone={v ? 'green' : 'red'}>{v ? 'Yes' : 'Open'}</Badge> },
          ]}
          rows={data.incidents}
          pageSize={10}
          empty="No hardware incidents recorded yet."
        />
      </Panel>
    </div>
  );
}
