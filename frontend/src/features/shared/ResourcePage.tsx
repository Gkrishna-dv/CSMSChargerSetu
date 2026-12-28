import { Fragment, useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { QRCodeSVG } from 'qrcode.react';
import { useNavigate } from 'react-router-dom';
import { Ban, CheckCircle2, Download, Edit2, Plus, RefreshCw, RotateCcw, Search, Send, ShieldCheck, Square, Trash2, Upload, Users } from 'lucide-react';
import { Line, LineChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { apiFetch, dataMode } from '../../core/api/client';
import { Badge, EmptyState, Field, Modal, PageHeading, Panel, TableView, downloadCsv } from '../../core/ui/controls';
import type { Row } from '../../data/types';
import { accessOptions } from '../../config/permissions.config';

const statusBadge = (value: unknown) => {
  const text = String(value ?? '');
  const low = text.toLowerCase();
  const tone =
    low.includes('online') || low === 'available' || low === 'active' || low === 'completed' || low === 'approved' || low === 'resolved' || low === 'accepted'
      ? 'green'
      : low.includes('offline') || low.includes('failed') || low === 'faulted' || low === 'blocked' || low === 'interrupted' || low === 'high'
        ? 'red'
        : low.includes('pending') || low.includes('starting') || low.includes('stopping') || low.includes('preparing') || low.includes('expired') || low === 'open'
          ? 'amber'
          : low.includes('charging') || low.includes('wallet')
            ? 'blue'
            : 'neutral';
  return <Badge tone={tone}>{text || '—'}</Badge>;
};

const formatRupees = (n: number) => `₹${Number(n || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const formatDuration = (sec: unknown) => {
  const s = Math.max(0, Number(sec || 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  if (h > 0) return `${h}h ${m}m`;
  if (m > 0) return `${m}m ${r}s`;
  return `${r}s`;
};

const formFields: Record<string, { name: string; label: string; placeholder?: string; type?: string; hint?: string; required?: boolean }[]> = {
  '/partners': [
    { name: 'organisation_name', label: 'Organisation name', placeholder: 'e.g. Green Volt Energy', required: true },
    { name: 'email', label: 'Email', placeholder: 'partner@company.com', type: 'email', required: true },
    { name: 'mobile', label: 'Mobile', placeholder: 'Mobile number' },
    { name: 'whatsapp_numbers', label: 'WhatsApp alert numbers (optional)', placeholder: '+91...', hint: 'Comma-separated numbers.' },
    { name: 'partner_type', label: 'Type', placeholder: 'Company / Individual / Franchise' },
    { name: 'revenue_share', label: 'Revenue Share %', placeholder: '30', type: 'number' },
    { name: 'beneficiary_name', label: 'Beneficiary name' },
    { name: 'account_number', label: 'Account number' },
    { name: 'ifsc', label: 'IFSC', placeholder: 'HDFC0001234' },
    { name: 'pan', label: 'PAN', placeholder: 'ABCDE1234F' },
    { name: 'gstin', label: 'GSTIN', placeholder: '15-digit GSTIN' },
  ],
  '/upi/tariffs': [
    { name: 'name', label: 'Tariff name', required: true, placeholder: 'Standard DC Tariff' },
    { name: 'selling_price', label: 'Selling price incl. GST (₹/kWh)', type: 'number', required: true, placeholder: '29.5' },
    { name: 'base_rate', label: 'Base rate (₹/kWh)', type: 'number', placeholder: '15' },
    { name: 'electricity_rate', label: 'Electricity rate (₹/kWh)', type: 'number', placeholder: '10' },
    { name: 'gst_percent', label: 'GST %', type: 'number', placeholder: '18' },
  ],
  '/rfid': [
    { name: 'name', label: 'Customer / Holder Name', required: true, placeholder: 'Full name' },
    { name: 'tag', label: 'RFID Tag (max 20 chars)', required: true, placeholder: 'e.g. RFID-1001' },
    { name: 'customer_ref', label: 'Customer ID / Reference', placeholder: 'e.g. CUST-001' },
    { name: 'parent_id_tag', label: 'Parent ID Tag (optional)', placeholder: 'Fleet parent tag' },
    { name: 'user_type', label: 'Type', placeholder: 'Individual / Fleet' },
    { name: 'phone', label: 'Phone', placeholder: 'Phone number' },
    { name: 'email', label: 'Email', type: 'email', placeholder: 'driver@example.com' },
    { name: 'company', label: 'Company', placeholder: 'Optional company' },
    { name: 'expiry_date', label: 'Expiry Date (optional)', type: 'date' },
  ],
  '/tickets': [
    { name: 'title', label: 'Ticket title', required: true },
    { name: 'charger', label: 'Charger ID', placeholder: 'Optional charger ID' },
    { name: 'priority', label: 'Priority', placeholder: 'Low / Medium / High' },
    { name: 'description', label: 'Description' },
  ],
  '/team': [
    { name: 'full_name', label: 'Full name', placeholder: 'Employee name', required: true },
    { name: 'username', label: 'Username', placeholder: 'letters, numbers, dots, underscores or hyphens', required: true },
    { name: 'password', label: 'Temporary password', type: 'password', placeholder: 'At least 12 characters', hint: 'The employee can sign in using this username and password.' },
  ],
};

const titles: Record<string, { title: string; subtitle: string; add?: string }> = {
  '/partners': { title: 'Partners', subtitle: 'Manage your revenue-sharing partners and access.', add: 'Add Partner' },
  '/stations': { title: 'Stations', subtitle: 'Charging locations, coordinates, and online hardware counts.', add: 'Add New Station' },
  '/chargers': { title: 'Chargers', subtitle: 'Manage chargers, connectors, credentials, and live OCPP status.', add: 'Add New Charger' },
  '/upi/sessions': { title: 'Charging Sessions', subtitle: 'Live MeterValues, energy calculation, remote stop, and interrupted session recovery.' },
  '/upi/tariffs': { title: 'Tariffs', subtitle: 'Pricing plans linked to chargers for session calculation.', add: 'Add Tariff' },
  '/rfid': { title: 'RFID Users', subtitle: 'Register tags, assign customers, authorize, block, and view mapped transactions.', add: 'Add RFID User' },
  '/tickets': { title: 'Tickets', subtitle: 'Maintenance work and charger faults.', add: 'New ticket' },
  '/whatsapp/templates': { title: 'WhatsApp Templates', subtitle: 'Meta templates, approval status, and message previews.' },
  '/whatsapp/send': { title: 'Send Message', subtitle: 'Compose a message to one or more mobile numbers.' },
  '/wallets': { title: 'Driver Wallets', subtitle: 'Prepaid balances and driver ledger.' },
  '/team': { title: 'Team & Roles', subtitle: 'Manage workspace members and server-enforced permissions.', add: 'Add member' },
  '/upi/schedules': { title: 'Tariff Schedules', subtitle: 'Plan time-based charging prices.' },
};

export default function ResourcePage({
  path,
  onDataChanged,
  onToast,
  liveTick = 0,
}: {
  path: string;
  extras?: Row[];
  onAdd?: (path: string, values: Row) => void;
  onDataChanged?: () => void;
  onToast: (msg: string) => void;
  liveTick?: number;
}) {
  const navigate = useNavigate();
  const [rows, setRows] = useState<Row[]>([]);
  const [stationsList, setStationsList] = useState<Row[]>([]);
  const [tariffsList, setTariffsList] = useState<Row[]>([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState('All Status');
  const [modal, setModal] = useState(false);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState<Record<string, string>>({});
  const [mode, setMode] = useState('All');
  const [teamTab, setTeamTab] = useState('Members');
  const [ticketTab, setTicketTab] = useState('Tickets');
  const [message, setMessage] = useState('');
  const [numbers, setNumbers] = useState('');
  const [stickerOpen, setStickerOpen] = useState(false);
  const [editingMember, setEditingMember] = useState<Row | null>(null);
  const [roles, setRoles] = useState<Row[]>([]);
  const [editingRole, setEditingRole] = useState<Row | null>(null);

  // Session inspection modal
  const [sessionDetail, setSessionDetail] = useState<{ session: Row; telemetry: Row[] } | null>(null);
  const [recoverTarget, setRecoverTarget] = useState<Row | null>(null);
  const [recoverForm, setRecoverForm] = useState({ meter_stop_wh: '', reason: 'OperatorRecovery' });

  // RFID inspection / authorization / block modals
  const [rfidAuthModal, setRfidAuthModal] = useState(false);
  const [rfidAuthTag, setRfidAuthTag] = useState('');
  const [rfidAuthResult, setRfidAuthResult] = useState<Record<string, unknown> | null>(null);
  const [rfidTxModal, setRfidTxModal] = useState<{ user: Row; transactions: Row[] } | null>(null);
  const [blockTarget, setBlockTarget] = useState<Row | null>(null);
  const [blockReason, setBlockReason] = useState('Blocked by operator');

  const info = titles[path] || { title: 'Network records', subtitle: 'Manage network data.' };

  const loadRows = useCallback(async () => {
    setLoadError('');
    if (path === '/upi/schedules' || path === '/whatsapp/send') {
      setRows([]);
      return;
    }
    if (dataMode === 'mock') {
      setRows([]);
      return;
    }

    setLoading(true);
    try {
      if (path === '/whatsapp/templates') {
        const items = await apiFetch<Row[]>('/whatsapp/templates');
        setRows(items);
        return;
      }
      if (path === '/wallets') {
        const items = await apiFetch<Row[]>('/wallets');
        setRows(items.map((w) => ({
          ...w,
          added: formatRupees(Number(w.added || 0)),
          spent: formatRupees(Number(w.spent || 0)),
          balance: formatRupees(Number(w.balance || 0)),
        })));
        return;
      }
      if (path === '/team') {
        if (teamTab === 'Members') {
          const items = await apiFetch<Row[]>('/auth/users');
          setRows(items.map((item) => ({ ...item, status: item.is_active ? 'Active' : 'Disabled' })));
        } else {
          const items = await apiFetch<Row[]>('/team/roles');
          setRoles(items);
          setRows(items);
        }
        return;
      }

      if (path === '/stations') {
        const items = await apiFetch<Row[]>('/stations');
        setRows(items);
      } else if (path === '/chargers') {
        const [items, stList, tfList] = await Promise.all([
          apiFetch<Row[]>('/chargers'),
          apiFetch<Row[]>('/stations').catch(() => []),
          apiFetch<Row[]>('/tariffs').catch(() => []),
        ]);
        setRows(items);
        setStationsList(stList);
        setTariffsList(tfList);
      } else if (path === '/upi/sessions') {
        const qs = new URLSearchParams();
        if (mode === 'Direct') qs.set('mode', 'direct');
        if (mode === 'OCPI Roaming') qs.set('mode', 'roaming');
        const items = await apiFetch<Row[]>(`/sessions?${qs.toString()}`);
        setRows(items);
      } else if (path === '/upi/tariffs') {
        setRows(await apiFetch<Row[]>('/tariffs'));
      } else if (path === '/rfid') {
        setRows(await apiFetch<Row[]>('/rfid'));
      } else if (path === '/partners') {
        setRows(await apiFetch<Row[]>('/partners'));
      } else if (path === '/tickets') {
        setRows(await apiFetch<Row[]>('/tickets'));
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to load records from server.';
      setLoadError(msg);
      setRows([]);
    } finally {
      setLoading(false);
    }
  }, [path, teamTab, mode]);

  useEffect(() => {
    void loadRows();
  }, [loadRows, liveTick]);

  const openCreateModal = () => {
    setEditingMember(null);
    setEditingRole(null);
    if (path === '/team' && teamTab === 'Members') {
      setForm({ permissions: JSON.stringify(accessOptions.map((o) => o.key)) });
    } else if (path === '/stations') {
      setForm({ country: 'India', timezone: 'Asia/Kolkata', status: 'Active' });
    } else if (path === '/chargers') {
      setForm({
        power_type: 'DC',
        connector_count: '2',
        power_kw: '60',
        station_id: stationsList[0]?.id ? String(stationsList[0].id) : '',
        heartbeat_interval: '60',
      });
    } else if (path === '/rfid') {
      setForm({ user_type: 'Individual', status: 'Active' });
    } else {
      setForm({});
    }
    setModal(true);
  };

  const openEditMember = (member: Row) => {
    setEditingMember(member);
    setForm({
      full_name: String(member.full_name || ''),
      username: String(member.username || ''),
      password: '',
      permissions: JSON.stringify(member.permissions || []),
    });
    setModal(true);
  };

  const create = async () => {
    setBusy(true);
    try {
      if (path === '/team' && teamTab === 'Members') {
        if (editingMember) {
          if (form.password && form.password.length < 12) {
            onToast('New passwords must contain at least 12 characters.');
            return;
          }
          const body = {
            full_name: form.full_name,
            username: form.username,
            ...(form.password ? { password: form.password } : {}),
            permissions: JSON.parse(form.permissions || '[]'),
          };
          await apiFetch<Row>(`/auth/users/${editingMember.id}`, { method: 'PATCH', body: JSON.stringify(body) });
          onToast('Employee account updated.');
        } else {
          if ((form.password || '').length < 12) {
            onToast('Temporary passwords must contain at least 12 characters.');
            return;
          }
          await apiFetch<Row>('/auth/users', {
            method: 'POST',
            body: JSON.stringify({
              full_name: form.full_name,
              username: form.username,
              password: form.password,
              permissions: JSON.parse(form.permissions || '[]'),
            }),
          });
          onToast('Workspace account created.');
        }
        setModal(false);
        setEditingMember(null);
        setForm({});
        await loadRows();
        return;
      }

      if (path === '/team' && teamTab === 'Roles') {
        if (editingRole) {
          await apiFetch(`/team/roles/${editingRole.id}`, {
            method: 'PUT',
            body: JSON.stringify({ name: form.name, permissions: [] }),
          });
          onToast('Role updated.');
        } else {
          await apiFetch('/team/roles', {
            method: 'POST',
            body: JSON.stringify({ name: form.name, permissions: [] }),
          });
          onToast('Role created.');
        }
        setModal(false);
        setEditingRole(null);
        await loadRows();
        return;
      }

      if (path === '/whatsapp/send') {
        if (!numbers.trim() || !message.trim()) {
          onToast('Enter at least one mobile number and a message.');
          return;
        }
        const res = await apiFetch<{ status: string; delivered_count: number; recipients: number }>('/whatsapp/send', {
          method: 'POST',
          body: JSON.stringify({ mobile_numbers: numbers, message }),
        });
        onToast(res.delivered_count > 0 ? `Delivered to ${res.delivered_count}/${res.recipients} via WhatsApp Business API.` : `Not delivered (${res.status}): configure Meta WhatsApp credentials.`);
        setMessage('');
        setNumbers('');
        return;
      }

      if (path === '/stations') {
        if (!form.name?.trim()) {
          onToast('Station name is required.');
          return;
        }
        await apiFetch('/stations', {
          method: 'POST',
          body: JSON.stringify({
            name: form.name.trim(),
            address: form.address || '',
            city: form.city || '',
            state: form.state || '',
            country: form.country || 'India',
            postal_code: form.postal_code || '',
            timezone: form.timezone || 'Asia/Kolkata',
            latitude: Number(form.latitude || 0),
            longitude: Number(form.longitude || 0),
            onsite_person_name: form.onsite_person_name || '',
            onsite_contact: form.onsite_contact || '',
            emergency_contact: form.emergency_contact || '',
            status: form.status || 'Active',
          }),
        });
        onToast('Station created.');
      } else if (path === '/chargers') {
        if (!form.charger_id?.trim() || !form.station_id || !form.power_kw) {
          onToast('Charger ID, Station, and Power Capacity are required.');
          return;
        }
        await apiFetch('/chargers', {
          method: 'POST',
          body: JSON.stringify({
            charger_id: form.charger_id.trim(),
            station_id: Number(form.station_id),
            tariff_id: form.tariff_id ? Number(form.tariff_id) : null,
            model: form.model || 'ChargeSetu',
            manufacturer: form.manufacturer || 'ChargerSetu',
            serial_number: form.serial_number || '',
            power_kw: Number(form.power_kw),
            power_type: form.power_type || 'DC',
            connector_count: Math.max(1, Number(form.connector_count || 1)),
            firmware_version: form.firmware_version || 'Not available',
            heartbeat_interval: Number(form.heartbeat_interval || 60),
            roaming_available: form.roaming_available === 'true',
            auth_secret: form.auth_secret?.trim() || null,
          }),
        });
        onToast('Charger registered.');
      } else if (path === '/upi/tariffs') {
        await apiFetch('/tariffs', {
          method: 'POST',
          body: JSON.stringify({
            name: form.name,
            selling_price: Number(form.selling_price || 0),
            base_rate: Number(form.base_rate || 0),
            electricity_rate: Number(form.electricity_rate || 0),
            gst_percent: Number(form.gst_percent || 18),
          }),
        });
        onToast('Tariff created.');
      } else if (path === '/rfid') {
        if (!form.name?.trim() || !form.tag?.trim()) {
          onToast('Name and RFID tag are required.');
          return;
        }
        await apiFetch('/rfid', {
          method: 'POST',
          body: JSON.stringify({
            name: form.name.trim(),
            tag: form.tag.trim(),
            parent_id_tag: form.parent_id_tag || '',
            customer_ref: form.customer_ref || '',
            user_type: form.user_type || 'Individual',
            phone: form.phone || '',
            email: form.email || '',
            company: form.company || '',
            expiry_date: form.expiry_date || '',
            status: 'Active',
          }),
        });
        onToast('RFID tag registered.');
      } else if (path === '/partners') {
        if (!form.organisation_name?.trim() || !form.email?.trim()) {
          onToast('Organisation name and email are required.');
          return;
        }
        await apiFetch('/partners', {
          method: 'POST',
          body: JSON.stringify({
            ...form,
            whatsapp_numbers: String(form.whatsapp_numbers || '').split(',').map((x) => x.trim()).filter(Boolean),
            revenue_share: Number(form.revenue_share || 30),
          }),
        });
        onToast('Partner created.');
      } else if (path === '/tickets') {
        await apiFetch('/tickets', { method: 'POST', body: JSON.stringify(form) });
        onToast('Ticket created.');
      }

      setModal(false);
      setForm({});
      await loadRows();
      onDataChanged?.();
    } catch (error) {
      onToast(error instanceof Error ? error.message : 'Request failed.');
    } finally {
      setBusy(false);
    }
  };

  const stopSession = async (sessionId: string) => {
    try {
      const res = await apiFetch<{ command_status: string; confirmed: boolean }>(`/sessions/${encodeURIComponent(sessionId)}/stop`, {
        method: 'POST',
      });
      onToast(res.confirmed ? `RemoteStopTransaction confirmed: ${res.command_status}` : `Stop not confirmed: ${res.command_status}`);
      await loadRows();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Remote stop failed.');
    }
  };

  const openSessionDetail = async (sessionId: string) => {
    try {
      const data = await apiFetch<{ session: Row; telemetry: Row[] }>(`/sessions/${encodeURIComponent(sessionId)}`);
      setSessionDetail(data);
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not load session details.');
    }
  };

  const confirmRecoverSession = async () => {
    if (!recoverTarget) return;
    setBusy(true);
    try {
      const body: Record<string, unknown> = { reason: recoverForm.reason || 'OperatorRecovery' };
      if (recoverForm.meter_stop_wh.trim()) body.meter_stop_wh = Number(recoverForm.meter_stop_wh);
      await apiFetch(`/sessions/${encodeURIComponent(String(recoverTarget.transaction_id))}/recover`, {
        method: 'POST',
        body: JSON.stringify(body),
      });
      onToast('Session recovered and finalized.');
      setRecoverTarget(null);
      await loadRows();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Recovery failed.');
    } finally {
      setBusy(false);
    }
  };

  const blockRfid = async () => {
    if (!blockTarget) return;
    try {
      await apiFetch(`/rfid/${blockTarget.id}/block`, { method: 'POST', body: JSON.stringify({ reason: blockReason }) });
      onToast(`RFID tag ${blockTarget.tag} blocked.`);
      setBlockTarget(null);
      await loadRows();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not block RFID tag.');
    }
  };

  const unblockRfid = async (user: Row) => {
    try {
      await apiFetch(`/rfid/${user.id}/unblock`, { method: 'POST' });
      onToast(`RFID tag ${user.tag} unblocked.`);
      await loadRows();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not unblock RFID tag.');
    }
  };

  const openRfidTransactions = async (user: Row) => {
    try {
      const tx = await apiFetch<Row[]>(`/rfid/${user.id}/transactions`);
      setRfidTxModal({ user, transactions: tx });
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not load RFID transactions.');
    }
  };

  const runRfidAuthorize = async () => {
    if (!rfidAuthTag.trim()) return;
    try {
      const res = await apiFetch<Record<string, unknown>>('/rfid/authorize', {
        method: 'POST',
        body: JSON.stringify({ id_tag: rfidAuthTag.trim() }),
      });
      setRfidAuthResult(res);
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Authorization check failed.');
    }
  };

  const deleteItem = async (url: string, label: string) => {
    if (!window.confirm(`Delete ${label}?`)) return;
    try {
      await apiFetch(url, { method: 'DELETE' });
      onToast(`${label} deleted.`);
      await loadRows();
      onDataChanged?.();
    } catch (err) {
      onToast(err instanceof Error ? err.message : `Could not delete ${label}.`);
    }
  };

  const activeRows = path === '/tickets' ? (ticketTab === 'Tickets' ? rows : rows.filter((r) => String(r.title).toLowerCase().includes('fault'))) : rows;
  const filtered = useMemo(
    () =>
      activeRows.filter(
        (row) =>
          Object.values(row).some((v) => String(v ?? '').toLowerCase().includes(query.toLowerCase())) &&
          (filter === 'All Status' || String(row.status ?? '').toLowerCase() === filter.toLowerCase()),
      ),
    [activeRows, query, filter],
  );

  const columns: { key: string; label: string; render?: (value: Row[string], row: Row) => ReactNode; align?: 'left' | 'right' }[] = columnsFor(path);
  if (path === '/team' && teamTab === 'Members') {
    columns.push({
      key: 'actions',
      label: 'ACTIONS',
      render: (_v, row) => (
        <button className="button button-quiet table-action" onClick={(e) => { e.stopPropagation(); openEditMember(row); }}>
          <Edit2 size={14} /> Edit
        </button>
      ),
    });
  }
  if (path === '/upi/sessions') {
    columns.push({
      key: 'actions',
      label: 'ACTIONS',
      render: (_v, row) => (
        <div style={{ display: 'flex', gap: '6px' }}>
          {['Charging', 'Stopping'].includes(String(row.status)) && (
            <button className="button button-danger-quiet table-action" onClick={(e) => { e.stopPropagation(); void stopSession(String(row.transaction_id)); }}>
              <Square size={12} /> Stop
            </button>
          )}
          {(String(row.status) === 'Interrupted' || Boolean(row.interrupted)) && (
            <button className="button button-quiet table-action" onClick={(e) => { e.stopPropagation(); setRecoverForm({ meter_stop_wh: String(row.latest_meter_wh || ''), reason: 'OperatorRecovery' }); setRecoverTarget(row); }}>
              <RotateCcw size={12} /> Recover
            </button>
          )}
        </div>
      ),
    });
  }
  if (path === '/rfid') {
    columns.push({
      key: 'actions',
      label: 'ACTIONS',
      render: (_v, row) => (
        <div style={{ display: 'flex', gap: '6px' }}>
          <button className="button button-quiet table-action" onClick={(e) => { e.stopPropagation(); void openRfidTransactions(row); }}>
            Sessions
          </button>
          {String(row.status).toLowerCase() === 'blocked' ? (
            <button className="button button-quiet table-action" onClick={(e) => { e.stopPropagation(); void unblockRfid(row); }}>
              <CheckCircle2 size={13} /> Unblock
            </button>
          ) : (
            <button className="button button-danger-quiet table-action" onClick={(e) => { e.stopPropagation(); setBlockReason('Blocked by operator'); setBlockTarget(row); }}>
              <Ban size={13} /> Block
            </button>
          )}
          <button className="icon-button" title="Delete tag" onClick={(e) => { e.stopPropagation(); void deleteItem(`/rfid/${row.id}`, `RFID ${row.tag}`); }}>
            <Trash2 size={13} />
          </button>
        </div>
      ),
    });
  }
  if (path === '/upi/tariffs') {
    columns.push({
      key: 'actions',
      label: 'ACTIONS',
      render: (_v, row) => (
        <button className="button button-danger-quiet table-action" onClick={(e) => { e.stopPropagation(); void deleteItem(`/tariffs/${row.id}`, `tariff ${row.name}`); }}>
          <Trash2 size={13} /> Delete
        </button>
      ),
    });
  }

  if (path === '/upi/schedules') {
    return (
      <div className="page-stack">
        <PageHeading title="Tariff Schedules" subtitle="Time-based pricing is not enabled in Step 2." />
        <div className="locked-screen">
          <div className="lock-mark">⌑</div>
          <Badge tone="amber">LOCKED MODULE</Badge>
          <h2>Advanced tariff schedules</h2>
          <p>Standard flat tariffs per kWh are active in Step 2 and linked directly to chargers.</p>
        </div>
      </div>
    );
  }

  if (path === '/whatsapp/send') {
    return (
      <div className="page-stack">
        <PageHeading title={info.title} subtitle={info.subtitle} />
        <div className="send-layout">
          <section className="panel send-composer">
            <div className="panel-head"><div><h3>Compose message</h3><p>Logs messages locally until Meta WhatsApp API is configured.</p></div><Badge tone="blue">DEMO SAFE</Badge></div>
            <label className="field"><span>Mobile Numbers</span><textarea rows={5} value={numbers} onChange={(e) => setNumbers(e.target.value)} /></label>
            <label className="field"><span>Message</span><textarea rows={8} value={message} onChange={(e) => setMessage(e.target.value)} /></label>
            <div className="composer-actions"><button className="button button-quiet" onClick={() => { setNumbers(''); setMessage(''); }}>Clear</button><button className="button button-primary" disabled={busy} onClick={() => void create()}><Send size={15} />Send Message</button></div>
          </section>
          <aside className="panel side-note"><span className="note-icon"><Upload size={18} /></span><h3>Message delivery</h3><div className="note-row"><span>Provider</span><b>Not configured</b></div></aside>
        </div>
      </div>
    );
  }

  const fields = path === '/team' && teamTab === 'Roles'
    ? [{ name: 'name', label: 'Role name', placeholder: 'e.g. Operations Manager', required: true }]
    : formFields[path] || [];

  return (
    <div className="page-stack">
      <PageHeading
        title={info.title}
        subtitle={info.subtitle}
        actions={
          <>
            {path === '/rfid' && (
              <button className="button button-quiet" onClick={() => { setRfidAuthResult(null); setRfidAuthTag(''); setRfidAuthModal(true); }}>
                <ShieldCheck size={15} /> Test Authorize
              </button>
            )}
            <button className="button button-quiet" onClick={() => void loadRows()} disabled={loading}>
              <RefreshCw size={14} /> Refresh
            </button>
            {info.add && (
              <button className="button button-primary" onClick={openCreateModal}>
                <Plus size={16} /> {info.add}
              </button>
            )}
          </>
        }
      />

      {loadError && (
        <div className="panel" style={{ padding: '12px 16px', borderColor: 'rgba(239,68,68,0.45)', background: 'rgba(239,68,68,0.08)', color: '#fca5a5' }}>
          Failed to load data from server: {loadError}
        </div>
      )}

      {(path === '/team' || path === '/tickets') && (
        <div className="page-tabs">
          {(path === '/team' ? ['Members', 'Roles'] : ['Tickets', 'Faults']).map((t) => (
            <button key={t} className={(path === '/team' ? teamTab : ticketTab) === t ? 'active' : ''} onClick={() => (path === '/team' ? setTeamTab(t) : setTicketTab(t))}>
              {t}
            </button>
          ))}
        </div>
      )}

      {path === '/upi/sessions' && (
        <div className="toggle-pills">
          {['All', 'Direct', 'OCPI Roaming'].map((m) => (
            <button key={m} className={mode === m ? 'active' : ''} onClick={() => setMode(m)}>{m}</button>
          ))}
          <span className="spacer" />
          <select className="control-select" value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option>All Status</option>
            <option>Charging</option>
            <option>Starting</option>
            <option>Stopping</option>
            <option>Completed</option>
            <option>Interrupted</option>
            <option>RemoteStartFailed</option>
          </select>
          <button className="button button-quiet" onClick={() => downloadCsv(filtered, 'charging-sessions.csv')}>
            <Download size={14} /> Export CSV
          </button>
        </div>
      )}

      {path !== '/upi/sessions' && (
        <div className="directory-toolbar">
          <label className="search-control">
            <Search size={16} />
            <input placeholder={`Filter ${info.title.toLowerCase()}...`} value={query} onChange={(e) => setQuery(e.target.value)} />
          </label>
          {!['/partners', '/team', '/whatsapp/templates'].includes(path) && (
            <select className="control-select" value={filter} onChange={(e) => setFilter(e.target.value)}>
              <option>All Status</option>
              {['Active', 'Online', 'Available', 'Charging', 'Faulted', 'Offline', 'Blocked', 'Expired', 'Completed', 'Resolved', 'Open'].map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          )}
          <span className="toolbar-spacer" />
          <button className="button button-quiet" onClick={() => downloadCsv(filtered, `${info.title.toLowerCase().replaceAll(' ', '-')}.csv`)}>
            <Download size={15} /> Export CSV
          </button>
          {path === '/chargers' && (
            <button className="button button-quiet" onClick={() => setStickerOpen(true)}>
              Print QR
            </button>
          )}
        </div>
      )}

      {path === '/team' && teamTab === 'Roles' ? (
        <div className="role-grid">
          {roles.map((r) => (
            <div className="role-card" key={String(r.id)}>
              <div className="role-card-top"><div className="role-icon"><Users size={16} /></div></div>
              <h3>{String(r.name)}</h3>
              <p>{Array.isArray(r.permissions) ? r.permissions.length : 0} permissions</p>
              <div className="role-actions">
                <button className="button button-quiet" onClick={() => { setEditingRole(r); setForm({ name: String(r.name) }); setModal(true); }}>Edit</button>
                <button className="button button-danger-quiet" onClick={() => void deleteItem(`/team/roles/${r.id}`, `role ${r.name}`)}>Delete</button>
              </div>
            </div>
          ))}
          <button className="role-card role-add" onClick={() => { setEditingRole(null); setForm({}); setModal(true); }}>
            <Plus size={20} /><span>New role</span>
          </button>
        </div>
      ) : filtered.length === 0 && !loading && ['/partners', '/rfid'].includes(path) ? (
        <Panel>
          <EmptyState
            icon={<Users size={22} />}
            title={`No ${info.title.toLowerCase()} yet`}
            description={`Create your first ${info.title.toLowerCase()} record in the CSMS database.`}
            action={info.add ? <button className="button button-primary" onClick={openCreateModal}><Plus size={15} />{info.add}</button> : undefined}
          />
        </Panel>
      ) : (
        <Panel className="data-panel">
          <TableView
            columns={columns}
            rows={filtered}
            empty={loading ? 'Loading records…' : 'No records found.'}
            pageSize={20}
            onRowClick={
              path === '/stations'
                ? (r) => navigate(`/stations/${r.id}`)
                : path === '/chargers'
                  ? (r) => navigate(`/chargers/${encodeURIComponent(String(r.charger_id || r.id))}`)
                  : path === '/upi/sessions'
                    ? (r) => void openSessionDetail(String(r.transaction_id))
                    : undefined
            }
          />
        </Panel>
      )}

      {/* Create / Edit Modal */}
      {modal && (
        <Modal
          title={path === '/team' && teamTab === 'Members' ? (editingMember ? 'Edit employee account' : 'Create workspace account') : info.add || 'Create'}
          subtitle="Saved directly to the ChargerSetu database."
          onClose={() => { setModal(false); setEditingMember(null); }}
          className={path === '/chargers' ? 'charger-modal' : path === '/stations' ? 'station-modal' : ''}
          footer={
            <>
              <button className="button button-quiet" onClick={() => setModal(false)}>Cancel</button>
              <button className="button button-primary" disabled={busy} onClick={() => void create()}>
                {busy ? 'Saving…' : editingMember ? 'Save changes' : 'Create'}
              </button>
            </>
          }
        >
          {path === '/stations' ? (
            <div className="form-grid">
              <Field label="Station Name *"><input value={form.name || ''} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="e.g. Ahmedabad Fast Hub" /></Field>
              <Field label="Status"><select value={form.status || 'Active'} onChange={(e) => setForm({ ...form, status: e.target.value })}><option>Active</option><option>Pending setup</option><option>Inactive</option></select></Field>
              <Field label="Address"><input value={form.address || ''} onChange={(e) => setForm({ ...form, address: e.target.value })} /></Field>
              <Field label="City"><input value={form.city || ''} onChange={(e) => setForm({ ...form, city: e.target.value })} /></Field>
              <Field label="State"><input value={form.state || ''} onChange={(e) => setForm({ ...form, state: e.target.value })} /></Field>
              <Field label="Postal Code"><input value={form.postal_code || ''} onChange={(e) => setForm({ ...form, postal_code: e.target.value })} /></Field>
              <Field label="Latitude"><input type="number" step="any" value={form.latitude || ''} onChange={(e) => setForm({ ...form, latitude: e.target.value })} placeholder="23.0225" /></Field>
              <Field label="Longitude"><input type="number" step="any" value={form.longitude || ''} onChange={(e) => setForm({ ...form, longitude: e.target.value })} placeholder="72.5714" /></Field>
              <Field label="On-Site Person"><input value={form.onsite_person_name || ''} onChange={(e) => setForm({ ...form, onsite_person_name: e.target.value })} /></Field>
              <Field label="On-Site Contact"><input value={form.onsite_contact || ''} onChange={(e) => setForm({ ...form, onsite_contact: e.target.value })} /></Field>
              <Field label="Emergency Contact"><input value={form.emergency_contact || ''} onChange={(e) => setForm({ ...form, emergency_contact: e.target.value })} /></Field>
              <Field label="Time zone"><input value={form.timezone || 'Asia/Kolkata'} onChange={(e) => setForm({ ...form, timezone: e.target.value })} /></Field>
            </div>
          ) : path === '/chargers' ? (
            <div className="form-grid">
              <Field label="Charger ID *"><input value={form.charger_id || ''} onChange={(e) => setForm({ ...form, charger_id: e.target.value })} placeholder="e.g. CS-DC-001" /></Field>
              <Field label="Station *">
                <select value={form.station_id || ''} onChange={(e) => setForm({ ...form, station_id: e.target.value })}>
                  <option value="">{stationsList.length ? 'Select Station' : 'Create a station first'}</option>
                  {stationsList.map((s) => (
                    <option key={String(s.id)} value={String(s.id)}>{String(s.name)} ({String(s.city || s.location || '—')})</option>
                  ))}
                </select>
              </Field>
              <Field label="Manufacturer"><input value={form.manufacturer || ''} onChange={(e) => setForm({ ...form, manufacturer: e.target.value })} placeholder="ChargerSetu" /></Field>
              <Field label="Model"><input value={form.model || ''} onChange={(e) => setForm({ ...form, model: e.target.value })} placeholder="DC-60kW" /></Field>
              <Field label="Serial Number"><input value={form.serial_number || ''} onChange={(e) => setForm({ ...form, serial_number: e.target.value })} /></Field>
              <Field label="Power Capacity (kW) *"><input type="number" step="any" value={form.power_kw || ''} onChange={(e) => setForm({ ...form, power_kw: e.target.value })} /></Field>
              <Field label="Power Type">
                <select value={form.power_type || 'DC'} onChange={(e) => setForm({ ...form, power_type: e.target.value })}><option>DC</option><option>AC</option></select>
              </Field>
              <Field label="Connector Count"><input type="number" min={1} max={12} value={form.connector_count || '2'} onChange={(e) => setForm({ ...form, connector_count: e.target.value })} /></Field>
              <Field label="Assigned Tariff (optional)">
                <select value={form.tariff_id || ''} onChange={(e) => setForm({ ...form, tariff_id: e.target.value })}>
                  <option value="">None</option>
                  {tariffsList.map((t) => (
                    <option key={String(t.id)} value={String(t.id)}>{String(t.name)} (₹{String(t.selling_price)}/kWh)</option>
                  ))}
                </select>
              </Field>
              <Field label="Heartbeat Interval (s)"><input type="number" value={form.heartbeat_interval || '60'} onChange={(e) => setForm({ ...form, heartbeat_interval: e.target.value })} /></Field>
              <Field label="Firmware Version"><input value={form.firmware_version || ''} onChange={(e) => setForm({ ...form, firmware_version: e.target.value })} placeholder="1.0.0" /></Field>
              <Field label="OCPP Basic Auth Secret (optional)" hint="If set, charger must authenticate with HTTP Basic Auth (username = Charger ID).">
                <input type="password" value={form.auth_secret || ''} onChange={(e) => setForm({ ...form, auth_secret: e.target.value })} placeholder="Leave empty for ID-only dev access" />
              </Field>
            </div>
          ) : (
            <div className="form-grid">
              {fields.map((field) => (
                <Field key={field.name} label={editingMember && field.name === 'password' ? 'New password (optional)' : `${field.label}${field.required ? ' *' : ''}`} hint={field.hint}>
                  <input
                    type={field.type || 'text'}
                    autoComplete={field.name === 'password' ? 'new-password' : undefined}
                    placeholder={editingMember && field.name === 'password' ? 'Leave blank to keep current password' : field.placeholder}
                    value={form[field.name] || ''}
                    onChange={(e) => setForm({ ...form, [field.name]: e.target.value })}
                  />
                </Field>
              ))}
            </div>
          )}

          {path === '/team' && teamTab === 'Members' && (
            <div className="access-assignment">
              <div className="access-assignment-head"><b>Website & API access</b><small>Enforced on the backend server.</small></div>
              <div className="access-options">
                {accessOptions.map((option) => {
                  const selected = JSON.parse(form.permissions || '[]').includes(option.key);
                  return (
                    <label className="access-option" key={option.key}>
                      <input
                        type="checkbox"
                        checked={selected}
                        onChange={(e) => {
                          const current = JSON.parse(form.permissions || '[]') as string[];
                          const next = e.target.checked ? [...current, option.key] : current.filter((k) => k !== option.key);
                          setForm({ ...form, permissions: JSON.stringify(next) });
                        }}
                      />
                      <span><b>{option.label}</b><small>{option.description}</small></span>
                    </label>
                  );
                })}
              </div>
            </div>
          )}
        </Modal>
      )}

      {/* Session Detail Modal */}
      {sessionDetail && (
        <Modal
          title={`Session ${String(sessionDetail.session.transaction_id)}`}
          subtitle={`${String(sessionDetail.session.charger_id)} · Connector ${String(sessionDetail.session.connector_no)} · ${String(sessionDetail.session.status)}`}
          onClose={() => setSessionDetail(null)}
          footer={
            <>
              <button className="button button-quiet" onClick={() => setSessionDetail(null)}>Close</button>
              {['Charging', 'Stopping'].includes(String(sessionDetail.session.status)) && (
                <button className="button button-danger-quiet" onClick={() => { void stopSession(String(sessionDetail.session.transaction_id)); setSessionDetail(null); }}>
                  <Square size={14} /> Remote Stop
                </button>
              )}
            </>
          }
        >
          <div className="spec-grid">
            <Fragment>
              <div className="spec-item"><small>OCPP TX ID</small><b>{String(sessionDetail.session.ocpp_transaction_id ?? '—')}</b></div>
              <div className="spec-item"><small>ID Tag</small><b>{String(sessionDetail.session.id_tag || '—')}</b></div>
              <div className="spec-item"><small>Energy Delivered</small><b>{Number(sessionDetail.session.energy_kwh || 0).toFixed(3)} kWh</b></div>
              <div className="spec-item"><small>Amount</small><b>{formatRupees(Number(sessionDetail.session.amount_inr || 0))}</b></div>
              <div className="spec-item"><small>Duration</small><b>{formatDuration(sessionDetail.session.duration_seconds)}</b></div>
              <div className="spec-item"><small>Meter Start / Stop (Wh)</small><b>{String(sessionDetail.session.meter_start_wh ?? 0)} / {String(sessionDetail.session.meter_stop_wh ?? 'Live')}</b></div>
              <div className="spec-item"><small>Peak Power</small><b>{Number(sessionDetail.session.peak_kw || 0).toFixed(2)} kW</b></div>
              <div className="spec-item"><small>Stop Reason</small><b>{String(sessionDetail.session.stop_reason || '—')}</b></div>
            </Fragment>
          </div>
          {sessionDetail.telemetry.length > 0 && (
            <div style={{ height: '210px', marginTop: '16px' }}>
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={sessionDetail.telemetry}>
                  <CartesianGrid stroke="var(--border)" strokeDasharray="3 5" vertical={false} />
                  <XAxis dataKey="timestamp" tickFormatter={(v) => String(v).slice(11, 19)} tick={{ fill: 'var(--muted)', fontSize: 10 }} />
                  <YAxis tick={{ fill: 'var(--muted)', fontSize: 10 }} />
                  <Tooltip contentStyle={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8 }} />
                  <Line dataKey="power_kw" name="Power (kW)" stroke="#34d399" dot={false} />
                  <Line dataKey="soc_percent" name="SoC (%)" stroke="#3b82f6" dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </Modal>
      )}

      {/* Recover Interrupted Session Modal */}
      {recoverTarget && (
        <Modal
          title="Recover interrupted session"
          subtitle={`Session ${String(recoverTarget.transaction_id)} on ${String(recoverTarget.charger_id)}`}
          onClose={() => setRecoverTarget(null)}
          footer={
            <>
              <button className="button button-quiet" onClick={() => setRecoverTarget(null)}>Cancel</button>
              <button className="button button-primary" disabled={busy} onClick={() => void confirmRecoverSession()}>Finalize Session</button>
            </>
          }
        >
          <div className="form-grid">
            <Field label="Final Meter Reading (Wh)" hint={`Last recorded: ${String(recoverTarget.latest_meter_wh || 0)} Wh`}>
              <input type="number" value={recoverForm.meter_stop_wh} onChange={(e) => setRecoverForm({ ...recoverForm, meter_stop_wh: e.target.value })} />
            </Field>
            <Field label="Recovery Reason">
              <input value={recoverForm.reason} onChange={(e) => setRecoverForm({ ...recoverForm, reason: e.target.value })} />
            </Field>
          </div>
        </Modal>
      )}

      {/* RFID Block Modal */}
      {blockTarget && (
        <Modal
          title={`Block RFID tag ${String(blockTarget.tag)}`}
          subtitle={String(blockTarget.name)}
          onClose={() => setBlockTarget(null)}
          footer={
            <>
              <button className="button button-quiet" onClick={() => setBlockTarget(null)}>Cancel</button>
              <button className="button button-primary" onClick={() => void blockRfid()}>Confirm Block</button>
            </>
          }
        >
          <Field label="Reason">
            <input value={blockReason} onChange={(e) => setBlockReason(e.target.value)} />
          </Field>
        </Modal>
      )}

      {/* RFID Authorize Tester Modal */}
      {rfidAuthModal && (
        <Modal
          title="Test RFID Authorization"
          subtitle="Runs the exact CSMS authorization logic used by OCPP Authorize."
          onClose={() => setRfidAuthModal(false)}
          footer={
            <>
              <button className="button button-quiet" onClick={() => setRfidAuthModal(false)}>Close</button>
              <button className="button button-primary" onClick={() => void runRfidAuthorize()}>Check Tag</button>
            </>
          }
        >
          <Field label="ID Tag">
            <input value={rfidAuthTag} onChange={(e) => setRfidAuthTag(e.target.value)} placeholder="e.g. RFID-1001" />
          </Field>
          {rfidAuthResult && <pre className="json-code" style={{ marginTop: '12px' }}>{JSON.stringify(rfidAuthResult, null, 2)}</pre>}
        </Modal>
      )}

      {/* RFID Transaction Mapping Modal */}
      {rfidTxModal && (
        <Modal
          title={`Transactions · ${String(rfidTxModal.user.name)}`}
          subtitle={`Tag: ${String(rfidTxModal.user.tag)}`}
          onClose={() => setRfidTxModal(null)}
        >
          <TableView
            columns={[
              { key: 'transaction_id', label: 'SESSION ID' },
              { key: 'charger_id', label: 'CHARGER' },
              { key: 'started_at', label: 'STARTED', render: (v) => String(v || '').replace('T', ' ').slice(0, 19) },
              { key: 'energy_kwh', label: 'ENERGY', render: (v) => `${Number(v || 0).toFixed(3)} kWh` },
              { key: 'amount_inr', label: 'AMOUNT', render: (v) => formatRupees(Number(v || 0)) },
              { key: 'status', label: 'STATUS', render: (v) => statusBadge(v) },
            ]}
            rows={rfidTxModal.transactions}
            pageSize={10}
            empty="No sessions mapped to this RFID tag yet."
          />
        </Modal>
      )}

      {stickerOpen && (
        <Modal title="Printable charger stickers" subtitle="Branded QR cards for charger machines" onClose={() => setStickerOpen(false)} footer={<><button className="button button-quiet" onClick={() => setStickerOpen(false)}>Close</button><button className="button button-primary" onClick={() => window.print()}>Print stickers</button></>}>
          <div className="qr-sticker-grid">
            {filtered.map((r, i) => {
              const id = String(r.charger_id || r.id || `charger-${i + 1}`);
              const qrUrl = `${window.location.origin}/qr/${encodeURIComponent(id)}`;
              return (
                <div key={id} className="qr-sticker-card">
                  <img src="/chargersetu-logo.png" alt="ChargerSetu logo" />
                  <h3>Charger Setu</h3>
                  <div className="qr-sticker-divider" />
                  <QRCodeSVG value={qrUrl} size={168} bgColor="#ffffff" fgColor="#050505" level="H" includeMargin />
                  <b>{id}</b>
                  <span>Scan to start charging</span>
                  <code>{qrUrl}</code>
                </div>
              );
            })}
          </div>
        </Modal>
      )}
    </div>
  );
}

function columnsFor(path: string): { key: string; label: string; render?: (value: Row[string], row: Row) => ReactNode; align?: 'left' | 'right' }[] {
  const badge = (key: string, label?: string) => ({ key, label: label || key.replaceAll('_', ' ').toUpperCase(), render: (v: unknown) => statusBadge(v) });
  if (path === '/partners') return [{ key: 'organisation_name', label: 'ORGANISATION' }, { key: 'email', label: 'EMAIL' }, { key: 'mobile', label: 'MOBILE' }, { key: 'type', label: 'TYPE' }, { key: 'revenue_share', label: 'SHARE', render: (v) => `${v}%` }];
  if (path === '/stations') return [{ key: 'name', label: 'STATION' }, { key: 'online_chargers', label: 'ONLINE', render: (_v, r) => `${r.online_chargers ?? 0}/${r.chargers ?? 0}` }, { key: 'connectors', label: 'CONNS' }, { key: 'energy', label: 'ENERGY', render: (v) => `${Number(v || 0).toFixed(2)} kWh` }, badge('status'), { key: 'location', label: 'CITY' }, { key: 'revenue', label: 'REVENUE', align: 'right', render: (v) => formatRupees(Number(v || 0)) }];
  if (path === '/chargers') return [{ key: 'charger_id', label: 'CHARGER' }, badge('status'), { key: 'station', label: 'STATION' }, { key: 'power', label: 'POWER' }, { key: 'connectors', label: 'CONNS' }, { key: 'last_heartbeat', label: 'LAST HEARTBEAT', render: (v) => (v ? String(v).replace('T', ' ').slice(0, 19) : '—') }, { key: 'total_energy_kwh', label: 'ENERGY', render: (v) => `${Number(v || 0).toFixed(2)} kWh` }, { key: 'fault_code', label: 'FAULT', render: (v) => (v && v !== 'NoError' ? <Badge tone="red">{String(v)}</Badge> : '—') }];
  if (path === '/upi/sessions') return [{ key: 'transaction_id', label: 'SESSION ID' }, { key: 'ocpp_transaction_id', label: 'TX' }, { key: 'started_at', label: 'STARTED', render: (v) => String(v || '').replace('T', ' ').slice(0, 19) }, { key: 'charger_id', label: 'CHARGER' }, { key: 'connector_no', label: 'CONN' }, { key: 'id_tag', label: 'ID TAG' }, { key: 'energy_kwh', label: 'ENERGY', render: (v) => `${Number(v || 0).toFixed(3)} kWh` }, { key: 'duration_seconds', label: 'DURATION', render: (v) => formatDuration(v) }, { key: 'amount_inr', label: 'AMOUNT', align: 'right', render: (v) => formatRupees(Number(v || 0)) }, badge('status')];
  if (path === '/upi/tariffs') return [{ key: 'name', label: 'TARIFF' }, { key: 'selling_price', label: 'SELLING (₹/kWh)' }, { key: 'base_rate', label: 'BASE RATE' }, { key: 'electricity_rate', label: 'ELEC RATE' }, { key: 'gst_percent', label: 'GST %' }, { key: 'chargers', label: 'CHARGERS' }];
  if (path === '/rfid') return [{ key: 'name', label: 'HOLDER' }, { key: 'tag', label: 'RFID TAG' }, { key: 'customer_ref', label: 'CUSTOMER REF' }, { key: 'user_type', label: 'TYPE' }, { key: 'phone', label: 'PHONE' }, badge('status'), { key: 'sessions_count', label: 'SESSIONS' }, { key: 'total_energy_kwh', label: 'ENERGY', render: (v) => `${Number(v || 0).toFixed(2)} kWh` }, { key: 'outstanding', label: 'DUES', render: (v) => formatRupees(Number(v || 0)) }];
  if (path === '/tickets') return [{ key: 'id', label: '#' }, { key: 'title', label: 'TICKET / FAULT' }, { key: 'charger', label: 'CHARGER' }, badge('priority'), badge('status'), { key: 'assignee', label: 'ASSIGNEE' }, { key: 'updated_at', label: 'UPDATED' }];
  if (path === '/whatsapp/templates') return [{ key: 'name', label: 'TEMPLATE' }, badge('category'), badge('status'), { key: 'body_preview', label: 'BODY PREVIEW' }];
  if (path === '/wallets') return [{ key: 'name', label: 'DRIVER' }, { key: 'company', label: 'COMPANY' }, { key: 'added', label: 'ADDED' }, { key: 'spent', label: 'SPENT' }, { key: 'balance', label: 'BALANCE' }, { key: 'sessions', label: 'SESSIONS' }];
  if (path === '/team') return [{ key: 'full_name', label: 'EMPLOYEE' }, { key: 'username', label: 'USERNAME' }, { key: 'role', label: 'ROLE' }, badge('status')];
  return [{ key: 'name', label: 'NAME' }, badge('status')];
}
