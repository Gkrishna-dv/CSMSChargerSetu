import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, Globe2, Plus, RefreshCw } from 'lucide-react';
import { apiFetch, dataMode } from '../../core/api/client';
import { Badge, Field, Modal, PageHeading, Panel, TableView } from '../../core/ui/controls';
import type { Row } from '../../data/types';

export default function OcpiRoamingPage({ onToast }: { onToast: (msg: string) => void }) {
  const [status, setStatus] = useState<Record<string, any> | null>(null);
  const [partners, setPartners] = useState<Row[]>([]);
  const [locations, setLocations] = useState<Row[]>([]);
  const [tokens, setTokens] = useState<Row[]>([]);
  const [cdrs, setCdrs] = useState<Row[]>([]);
  const [modal, setModal] = useState(false);
  const [form, setForm] = useState({ name: '', role: 'EMSP', country_code: 'IN', party_id: '', versions_url: '' });
  const [issuedToken, setIssuedToken] = useState('');

  const load = useCallback(async () => {
    if (dataMode === 'mock') return;
    try {
      const [st, p, l, t, c] = await Promise.all([
        apiFetch<Record<string, any>>('/ocpi/status'),
        apiFetch<Row[]>('/ocpi/partners'),
        apiFetch<Row[]>('/ocpi/locations'),
        apiFetch<Row[]>('/ocpi/tokens'),
        apiFetch<Row[]>('/ocpi/cdrs'),
      ]);
      setStatus(st);
      setPartners(p);
      setLocations(l);
      setTokens(t);
      setCdrs(c);
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Unable to load OCPI roaming data.');
    }
  }, [onToast]);

  useEffect(() => { void load(); }, [load]);

  const registerPartner = async () => {
    try {
      const res = await apiFetch<{ credentials_token: string }>('/ocpi/partners', { method: 'POST', body: JSON.stringify(form) });
      setIssuedToken(res.credentials_token);
      setModal(false);
      onToast('OCPI partner registered. Complete interoperability tests before going live.');
      await load();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Failed to register OCPI partner.');
    }
  };

  return (
    <div className="page-stack">
      <PageHeading
        title="OCPI 2.2.1 Roaming Architecture"
        subtitle={`Party ${status?.country_code || 'IN'}*${status?.party_id || 'CST'} · Decoupled from OCPP 1.6J`}
        actions={
          <>
            <button className="button button-quiet" onClick={() => void load()}><RefreshCw size={14} /> Refresh</button>
            <button className="button button-primary" onClick={() => setModal(true)}><Plus size={14} /> Register OCPI Partner</button>
          </>
        }
      />

      <div
        className="panel"
        style={{
          padding: '12px 16px',
          borderColor: status?.operational ? 'rgba(34,197,94,0.45)' : 'rgba(234,179,8,0.45)',
          background: status?.operational ? 'rgba(34,197,94,0.08)' : 'rgba(234,179,8,0.08)',
          display: 'flex',
          alignItems: 'center',
          gap: '10px',
        }}
      >
        {status?.operational ? <CheckCircle2 size={18} color="#22c55e" /> : <AlertTriangle size={18} color="#eab308" />}
        <span>{status?.notice || 'Roaming is NOT operational until interoperability tests are verified.'}</span>
      </div>

      {issuedToken && (
        <Panel title="One-Time OCPI Credentials Token" subtitle="Copy now; this token is stored hashed and will not be shown again.">
          <code className="json-inline">{issuedToken}</code>
        </Panel>
      )}

      <Panel title="OCPI Partners (CPO / eMSP)">
        <TableView
          columns={[
            { key: 'name', label: 'NAME' },
            { key: 'role', label: 'ROLE', render: (v) => <Badge tone="blue"><Globe2 size={11} /> {String(v)}</Badge> },
            { key: 'party_id', label: 'PARTY', render: (_v, r) => `${r.country_code}*${r.party_id}` },
            { key: 'status', label: 'STATUS', render: (v) => <Badge tone={v === 'REGISTERED' ? 'green' : 'amber'}>{String(v)}</Badge> },
            { key: 'interoperability_verified', label: 'INTEROP', render: (v) => <Badge tone={v ? 'green' : 'red'}>{v ? 'Verified' : 'Unverified'}</Badge> },
            { key: 'interoperability_note', label: 'NOTE' },
          ]}
          rows={partners}
          empty="No OCPI partners configured."
        />
      </Panel>

      <Panel title={`Published OCPI Locations (${locations.length})`}>
        <TableView
          columns={[
            { key: 'id', label: 'LOCATION ID' },
            { key: 'name', label: 'NAME' },
            { key: 'city', label: 'CITY' },
            { key: 'publish', label: 'PUBLISHED', render: (v) => <Badge tone={v ? 'green' : 'neutral'}>{v ? 'Yes' : 'No'}</Badge> },
          ]}
          rows={locations}
          empty="No stations available to publish."
        />
      </Panel>

      <Panel title={`OCPI Tokens (${tokens.length}) & CDRs (${cdrs.length})`}>
        <TableView
          columns={[
            { key: 'cdr_id', label: 'CDR ID' },
            { key: 'party_id', label: 'PARTY' },
            { key: 'token_uid', label: 'TOKEN' },
            { key: 'total_energy_kwh', label: 'ENERGY (kWh)' },
            { key: 'total_cost_incl_vat', label: 'TOTAL (₹)' },
          ]}
          rows={cdrs}
          empty="No OCPI Charge Detail Records yet."
        />
      </Panel>

      {modal && (
        <Modal
          title="Register OCPI 2.2.1 Partner"
          onClose={() => setModal(false)}
          footer={<><button className="button button-quiet" onClick={() => setModal(false)}>Cancel</button><button className="button button-primary" onClick={() => void registerPartner()}>Register</button></>}
        >
          <div className="form-grid">
            <Field label="Partner Name *"><input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <Field label="Role"><select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}><option>EMSP</option><option>CPO</option></select></Field>
            <Field label="Country Code (2-letter)"><input value={form.country_code} onChange={(e) => setForm({ ...form, country_code: e.target.value })} /></Field>
            <Field label="Party ID (3-char) *"><input value={form.party_id} onChange={(e) => setForm({ ...form, party_id: e.target.value })} placeholder="e.g. EMP" /></Field>
            <Field label="Versions URL"><input value={form.versions_url} onChange={(e) => setForm({ ...form, versions_url: e.target.value })} placeholder="https://partner.example/ocpi/versions" /></Field>
          </div>
        </Modal>
      )}
    </div>
  );
}
