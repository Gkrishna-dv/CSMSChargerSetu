import { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, Play, RefreshCw, Upload, XCircle } from 'lucide-react';
import { apiFetch, dataMode } from '../../core/api/client';
import { Badge, Field, PageHeading, Panel, TableView } from '../../core/ui/controls';
import type { Row } from '../../data/types';

export default function FirmwarePage({
  chargers = [],
  onToast,
  liveTick = 0,
}: {
  chargers?: Row[];
  onToast: (msg: string) => void;
  liveTick?: number;
}) {
  const [files, setFiles] = useState<Row[]>([]);
  const [jobs, setJobs] = useState<Row[]>([]);
  const [chargerId, setChargerId] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [form, setForm] = useState({
    manufacturer: '',
    charger_model: '',
    hardware_version: '',
    firmware_version: '',
    expected_sha256: '',
    source_url: '',
    notes: '',
    is_authorized: true,
  });
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!chargerId && chargers.length > 0) {
      setChargerId(String(chargers[0].charger_id || chargers[0].id || ''));
    }
  }, [chargerId, chargers]);

  const load = useCallback(async () => {
    if (dataMode === 'mock') return;
    try {
      const [f, j] = await Promise.all([
        apiFetch<Row[]>('/upgrade/firmware-files'),
        apiFetch<Row[]>('/upgrade/firmware-jobs'),
      ]);
      setFiles(f);
      setJobs(j);
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not load firmware records.');
    }
  }, [onToast]);

  useEffect(() => {
    void load();
  }, [load, liveTick]);

  const uploadFirmware = async () => {
    if (!chargerId || !file) {
      onToast('Select a charger and a firmware file.');
      return;
    }
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append('file', file);
      fd.append('manufacturer', form.manufacturer);
      fd.append('charger_model', form.charger_model);
      fd.append('hardware_version', form.hardware_version);
      fd.append('firmware_version', form.firmware_version);
      fd.append('expected_sha256', form.expected_sha256);
      fd.append('source_url', form.source_url);
      fd.append('is_authorized', String(form.is_authorized));
      fd.append('notes', form.notes);

      const res = await fetch(`/api/v1/upgrade/chargers/${encodeURIComponent(chargerId)}/firmware-files`, {
        method: 'POST',
        body: fd,
        credentials: 'include',
      });
      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        throw new Error(errBody.detail || `Upload failed (${res.status})`);
      }
      setFile(null);
      onToast('Firmware validated and stored.');
      await load();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Upload failed.');
    } finally {
      setBusy(false);
    }
  };

  const scheduleJob = async (fwId: number, targetCharger: string) => {
    try {
      await apiFetch(`/upgrade/chargers/${encodeURIComponent(targetCharger)}/firmware-jobs`, {
        method: 'POST',
        body: JSON.stringify({ firmware_file_id: fwId }),
      });
      onToast('Firmware deployment job created (pending admin approval).');
      await load();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not schedule firmware job.');
    }
  };

  const reviewJob = async (jobId: number, approved: boolean) => {
    try {
      const res = await apiFetch<{ state: string; ocpp_result?: { status?: string } }>(`/upgrade/firmware-jobs/${jobId}/approve`, {
        method: 'POST',
        body: JSON.stringify({ approved, note: approved ? 'Approved for deployment' : 'Rejected by admin' }),
      });
      onToast(`Job ${res.state}${res.ocpp_result?.status ? ` (OCPP: ${res.ocpp_result.status})` : ''}`);
      await load();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Job action failed.');
    }
  };

  return (
    <div className="page-stack">
      <PageHeading
        title="Firmware Management"
        subtitle="Authorized firmware storage, SHA-256 integrity validation, approval workflow, and OCPP UpdateFirmware tracking."
        actions={<button className="button button-quiet" onClick={() => void load()}><RefreshCw size={14} /> Refresh</button>}
      />

      <Panel title="Upload & Validate Firmware Package" subtitle="Files are stored securely on the server with SHA-256 verification.">
        <div className="form-grid">
          <Field label="Target Charger *">
            <select value={chargerId} onChange={(e) => setChargerId(e.target.value)}>
              <option value="">{chargers.length ? 'Select Charger' : 'No chargers'}</option>
              {chargers.map((c) => {
                const id = String(c.charger_id || c.id);
                return <option key={id} value={id}>{id}</option>;
              })}
            </select>
          </Field>
          <Field label="Firmware File * (.bin, .fw, .img, .zip, .tar.gz)">
            <input type="file" onChange={(e) => setFile(e.target.files?.[0] || null)} />
          </Field>
          <Field label="Manufacturer"><input value={form.manufacturer} onChange={(e) => setForm({ ...form, manufacturer: e.target.value })} /></Field>
          <Field label="Charger Model"><input value={form.charger_model} onChange={(e) => setForm({ ...form, charger_model: e.target.value })} /></Field>
          <Field label="Hardware Version"><input value={form.hardware_version} onChange={(e) => setForm({ ...form, hardware_version: e.target.value })} placeholder="e.g. HW-v2.1" /></Field>
          <Field label="Firmware Version"><input value={form.firmware_version} onChange={(e) => setForm({ ...form, firmware_version: e.target.value })} placeholder="e.g. 3.4.0" /></Field>
          <Field label="Expected SHA-256 (optional)"><input value={form.expected_sha256} onChange={(e) => setForm({ ...form, expected_sha256: e.target.value })} placeholder="64-char hex digest" /></Field>
          <Field label="Authorized Source URL"><input value={form.source_url} onChange={(e) => setForm({ ...form, source_url: e.target.value })} placeholder="https://vendor.example/fw" /></Field>
          <label className="access-option">
            <input type="checkbox" checked={form.is_authorized} onChange={(e) => setForm({ ...form, is_authorized: e.target.checked })} />
            <span><b>Authorized Vendor Firmware</b><small>Only authorized packages can be scheduled for UpdateFirmware.</small></span>
          </label>
        </div>
        <div className="execute-row" style={{ marginTop: '12px' }}>
          <span>Requires capability `firmware_update_supported` and zero active charging sessions before dispatch.</span>
          <button className="button button-primary" disabled={busy || !file || !chargerId} onClick={() => void uploadFirmware()}>
            <Upload size={14} /> {busy ? 'Validating…' : 'Upload & Verify'}
          </button>
        </div>
      </Panel>

      <Panel title="Stored Firmware Packages">
        <TableView
          columns={[
            { key: 'id', label: '#' },
            { key: 'charger_id', label: 'CHARGER' },
            { key: 'filename', label: 'FILENAME' },
            { key: 'firmware_version', label: 'FW VER' },
            { key: 'hardware_version', label: 'HW VER' },
            { key: 'sha256_checksum', label: 'SHA-256', render: (v) => <code className="json-inline">{String(v || '').slice(0, 14)}…</code> },
            { key: 'is_authorized', label: 'AUTH', render: (v) => <Badge tone={v ? 'green' : 'red'}>{v ? 'Authorized' : 'Unverified'}</Badge> },
            { key: 'status', label: 'STATUS' },
            {
              key: 'actions',
              label: 'DEPLOY',
              render: (_v, r) => (
                <button className="button button-quiet table-action" onClick={() => void scheduleJob(Number(r.id), String(r.charger_id))}>
                  <Play size={12} /> Create Job
                </button>
              ),
            },
          ]}
          rows={files}
          empty="No firmware files uploaded yet."
        />
      </Panel>

      <Panel title="Deployment Jobs & Status Notifications" subtitle="Success is confirmed only after FirmwareStatusNotification('Installed').">
        <TableView
          columns={[
            { key: 'id', label: 'JOB #' },
            { key: 'charger_id', label: 'CHARGER' },
            { key: 'firmware_file_id', label: 'FW #' },
            {
              key: 'state',
              label: 'STATE',
              render: (v) => (
                <Badge tone={v === 'completed' ? 'green' : v === 'failed' || v === 'rejected' ? 'red' : v === 'sent' || v === 'downloading' || v === 'installing' ? 'blue' : 'amber'}>
                  {String(v)}
                </Badge>
              ),
            },
            { key: 'last_status', label: 'OCPP STATUS' },
            { key: 'error_detail', label: 'DETAIL' },
            {
              key: 'actions',
              label: 'APPROVAL',
              render: (_v, r) =>
                r.state === 'pending_approval' ? (
                  <div style={{ display: 'flex', gap: '6px' }}>
                    <button className="button button-quiet table-action" onClick={() => void reviewJob(Number(r.id), true)}>
                      <CheckCircle2 size={13} /> Approve & Send
                    </button>
                    <button className="button button-danger-quiet table-action" onClick={() => void reviewJob(Number(r.id), false)}>
                      <XCircle size={13} /> Reject
                    </button>
                  </div>
                ) : null,
            },
          ]}
          rows={jobs}
          empty="No firmware deployment jobs yet."
        />
      </Panel>
    </div>
  );
}
