import { useCallback, useEffect, useMemo, useState } from 'react';
import { AlertTriangle, CheckCircle2, Download, Plus, Search, Trash2, Wrench } from 'lucide-react';
import { apiFetch, dataMode } from '../../core/api/client';
import { Field, Modal } from '../../core/ui/controls';
import type { Row } from '../../data/types';

type TicketRecord = {
  id: number;
  title: string;
  charger: string;
  priority: string;
  status: string;
  assignee: string;
  site_visit: string;
  description: string;
  updated_at: string;
  complaint_id: string;
  customer_name: string;
  customer_phone: string;
  customer_email: string;
  issue_category: string;
  complaint_date: string;
  remarks: string;
  is_service_request: boolean;
};

type FaultRecord = {
  id: number;
  charger_id: string;
  connector_no: number;
  status: string;
  error_code: string;
  vendor_error_code: string;
  info: string;
  started_at: string;
  ended_at: string;
  duration: string;
  resolved: boolean;
};

type SubTab = 'tickets' | 'faults' | 'service_requests';

const TICKET_STATUSES = [
  'All',
  'Open',
  'Assigned',
  'In progress',
  'On hold',
  'Waiting for parts',
  'Resolved',
  'Closed',
  'Cancelled',
] as const;

const SR_STATUSES = ['All', 'Open', 'In progress', 'Resolved', 'Closed'] as const;

const PRIORITIES = ['Low', 'Medium', 'High', 'Critical'] as const;

function priorityBadgeStyle(priority: string): React.CSSProperties {
  const p = (priority || '').toLowerCase();
  if (p === 'critical') return { background: 'rgba(239,68,68,0.18)', color: '#f87171', border: '1px solid rgba(239,68,68,0.35)' };
  if (p === 'high') return { background: 'rgba(245,158,11,0.18)', color: '#fbbf24', border: '1px solid rgba(245,158,11,0.35)' };
  if (p === 'medium') return { background: 'rgba(56,189,248,0.16)', color: '#38bdf8', border: '1px solid rgba(56,189,248,0.32)' };
  return { background: 'rgba(148,163,184,0.16)', color: '#cbd5e1', border: '1px solid rgba(148,163,184,0.3)' };
}

function statusBadgeStyle(status: string): React.CSSProperties {
  const s = (status || '').toLowerCase();
  if (s === 'resolved' || s === 'closed') return { background: 'rgba(34,197,94,0.18)', color: '#4ade80', border: '1px solid rgba(34,197,94,0.35)' };
  if (s === 'open' || s === 'faulted') return { background: 'rgba(239,68,68,0.18)', color: '#f87171', border: '1px solid rgba(239,68,68,0.35)' };
  if (s === 'in progress' || s === 'assigned') return { background: 'rgba(56,189,248,0.16)', color: '#38bdf8', border: '1px solid rgba(56,189,248,0.32)' };
  if (s === 'on hold' || s === 'waiting for parts') return { background: 'rgba(245,158,11,0.18)', color: '#fbbf24', border: '1px solid rgba(245,158,11,0.35)' };
  return { background: 'rgba(148,163,184,0.16)', color: '#cbd5e1', border: '1px solid rgba(148,163,184,0.3)' };
}

function formatRaisedDate(raw: string): string {
  if (!raw) return '—';
  const d = new Date(raw);
  if (Number.isNaN(d.getTime())) return raw;
  return d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
}

export default function TicketsPage({
  chargers = [],
  onToast,
  liveTick = 0,
}: {
  chargers?: Row[];
  onToast: (msg: string) => void;
  liveTick?: number;
}) {
  const [tab, setTab] = useState<SubTab>('tickets');
  const [allTickets, setAllTickets] = useState<TicketRecord[]>([]);
  const [faults, setFaults] = useState<FaultRecord[]>([]);
  const [loading, setLoading] = useState(false);

  // Tickets tab filters
  const [ticketStatus, setTicketStatus] = useState<string>('All');
  const [searchText, setSearchText] = useState('');
  const [priorityFilter, setPriorityFilter] = useState('');
  const [assigneeFilter, setAssigneeFilter] = useState('');
  const [chargerFilter, setChargerFilter] = useState('');
  const [siteVisitFilter, setSiteVisitFilter] = useState('');
  const [selectedIds, setSelectedIds] = useState<number[]>([]);

  // Faults tab filters
  const [faultFilter, setFaultFilter] = useState<'all' | 'active' | 'resolved'>('active');
  const [faultSearch, setFaultSearch] = useState('');

  // Service requests tab filters
  const [srStatus, setSrStatus] = useState<string>('Open');

  // Modals
  const [createOpen, setCreateOpen] = useState(false);
  const [createMode, setCreateMode] = useState<'ticket' | 'service_request'>('ticket');
  const [editing, setEditing] = useState<TicketRecord | null>(null);
  const [busy, setBusy] = useState(false);

  const [form, setForm] = useState({
    title: '',
    charger: '—',
    priority: 'Medium',
    status: 'Open',
    assignee: '—',
    site_visit: 'No',
    description: '',
    customer_name: '',
    customer_phone: '',
    customer_email: '',
    issue_category: 'Balance refund',
    remarks: '',
  });

  const loadData = useCallback(async () => {
    if (dataMode === 'mock') return;
    setLoading(true);
    try {
      const [tRes, fRes] = await Promise.all([
        apiFetch<TicketRecord[]>('/tickets').catch(() => []),
        apiFetch<FaultRecord[]>('/monitoring/faults?limit=200').catch(() => []),
      ]);
      setAllTickets(tRes);
      setFaults(fRes);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData, liveTick]);

  const maintenanceTickets = useMemo(() => allTickets.filter((t) => !t.is_service_request), [allTickets]);
  const serviceRequests = useMemo(() => allTickets.filter((t) => t.is_service_request), [allTickets]);
  const openServiceRequestsCount = useMemo(
    () => serviceRequests.filter((r) => !['resolved', 'closed', 'cancelled'].includes((r.status || '').toLowerCase())).length,
    [serviceRequests]
  );
  const activeFaultsCount = useMemo(() => faults.filter((f) => !f.resolved).length, [faults]);

  const ticketStatusCounts = useMemo(() => {
    const map: Record<string, number> = { All: maintenanceTickets.length };
    TICKET_STATUSES.forEach((st) => {
      if (st !== 'All') {
        map[st] = maintenanceTickets.filter((t) => (t.status || '').toLowerCase() === st.toLowerCase()).length;
      }
    });
    return map;
  }, [maintenanceTickets]);

  const assignees = useMemo(() => {
    const s = new Set<string>();
    allTickets.forEach((t) => {
      if (t.assignee && t.assignee !== '—') s.add(t.assignee);
    });
    return Array.from(s).sort();
  }, [allTickets]);

  const filteredTickets = useMemo(() => {
    const q = searchText.trim().toLowerCase();
    return maintenanceTickets.filter((t) => {
      if (ticketStatus !== 'All' && (t.status || '').toLowerCase() !== ticketStatus.toLowerCase()) return false;
      if (priorityFilter && (t.priority || '').toLowerCase() !== priorityFilter.toLowerCase()) return false;
      if (assigneeFilter === '__unassigned__' && t.assignee && t.assignee !== '—') return false;
      if (assigneeFilter && assigneeFilter !== '__unassigned__' && t.assignee !== assigneeFilter) return false;
      if (chargerFilter && t.charger !== chargerFilter) return false;
      if (siteVisitFilter && (t.site_visit || 'No').toLowerCase() !== siteVisitFilter.toLowerCase()) return false;
      if (q && !`${t.title} ${t.description} ${t.charger} #${t.id}`.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [maintenanceTickets, ticketStatus, priorityFilter, assigneeFilter, chargerFilter, siteVisitFilter, searchText]);

  const filteredServiceRequests = useMemo(() => {
    return serviceRequests.filter((r) => {
      if (srStatus !== 'All' && (r.status || '').toLowerCase() !== srStatus.toLowerCase()) return false;
      return true;
    });
  }, [serviceRequests, srStatus]);

  const filteredFaults = useMemo(() => {
    const q = faultSearch.trim().toLowerCase();
    return faults.filter((f) => {
      if (faultFilter === 'active' && f.resolved) return false;
      if (faultFilter === 'resolved' && !f.resolved) return false;
      if (q && !`${f.charger_id} ${f.error_code} ${f.info}`.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [faults, faultFilter, faultSearch]);

  const openCreateModal = (mode: 'ticket' | 'service_request' = 'ticket') => {
    setCreateMode(mode);
    setForm({
      title: '',
      charger: '—',
      priority: 'Medium',
      status: 'Open',
      assignee: '—',
      site_visit: 'No',
      description: '',
      customer_name: '',
      customer_phone: '',
      customer_email: '',
      issue_category: 'Balance refund',
      remarks: '',
    });
    setCreateOpen(true);
  };

  const openEditModal = (t: TicketRecord) => {
    setEditing(t);
    setForm({
      title: t.title,
      charger: t.charger || '—',
      priority: t.priority || 'Medium',
      status: t.status || 'Open',
      assignee: t.assignee || '—',
      site_visit: t.site_visit || 'No',
      description: t.description || '',
      customer_name: t.customer_name || '',
      customer_phone: t.customer_phone || '',
      customer_email: t.customer_email || '',
      issue_category: t.issue_category || '',
      remarks: t.remarks || '',
    });
  };

  const submitCreate = async () => {
    const isSr = createMode === 'service_request';
    if (!isSr && !form.title.trim()) {
      onToast('Please enter a ticket title.');
      return;
    }
    if (isSr && (!form.customer_name.trim() || !form.description.trim())) {
      onToast('Please enter customer name and message.');
      return;
    }
    setBusy(true);
    try {
      await apiFetch('/tickets', {
        method: 'POST',
        body: JSON.stringify(
          isSr
            ? {
                title: `${form.issue_category || 'Support'} — ${form.customer_name.trim()}`,
                charger: form.charger || '—',
                priority: form.priority,
                status: form.status,
                assignee: form.assignee || '—',
                description: form.description.trim(),
                customer_name: form.customer_name.trim(),
                customer_phone: form.customer_phone.trim(),
                customer_email: form.customer_email.trim(),
                issue_category: form.issue_category.trim() || 'Other',
                remarks: form.remarks.trim(),
              }
            : {
                title: form.title.trim(),
                charger: form.charger || '—',
                priority: form.priority,
                status: form.status,
                assignee: form.assignee || '—',
                site_visit: form.site_visit,
                description: form.description.trim(),
                remarks: form.remarks.trim(),
              }
        ),
      });
      setCreateOpen(false);
      onToast(isSr ? 'Service request created.' : 'Maintenance ticket created.');
      await loadData();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Failed to create ticket.');
    } finally {
      setBusy(false);
    }
  };

  const submitEdit = async () => {
    if (!editing) return;
    setBusy(true);
    try {
      await apiFetch(`/tickets/${editing.id}`, {
        method: 'PATCH',
        body: JSON.stringify({
          title: form.title.trim() || editing.title,
          charger: form.charger || '—',
          priority: form.priority,
          status: form.status,
          assignee: form.assignee || '—',
          site_visit: form.site_visit,
          description: form.description,
          issue_category: form.issue_category,
          remarks: form.remarks,
        }),
      });
      setEditing(null);
      onToast(`Updated #${editing.id}.`);
      await loadData();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Failed to update ticket.');
    } finally {
      setBusy(false);
    }
  };

  const removeTicket = async (id: number) => {
    setBusy(true);
    try {
      await apiFetch(`/tickets/${id}`, { method: 'DELETE' });
      setEditing(null);
      setSelectedIds((prev) => prev.filter((x) => x !== id));
      onToast(`Deleted ticket #${id}.`);
      await loadData();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not delete ticket.');
    } finally {
      setBusy(false);
    }
  };

  const bulkUpdateStatus = async (nextStatus: string) => {
    if (selectedIds.length === 0) return;
    setBusy(true);
    try {
      await Promise.all(
        selectedIds.map((id) =>
          apiFetch(`/tickets/${id}`, {
            method: 'PATCH',
            body: JSON.stringify({ status: nextStatus }),
          })
        )
      );
      onToast(`Marked ${selectedIds.length} ticket(s) as ${nextStatus}.`);
      setSelectedIds([]);
      await loadData();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Bulk update failed.');
    } finally {
      setBusy(false);
    }
  };

  const createTicketFromFault = async (f: FaultRecord) => {
    setBusy(true);
    try {
      await apiFetch('/tickets', {
        method: 'POST',
        body: JSON.stringify({
          title: `Fault: ${f.error_code || 'Faulted'} on ${f.charger_id}`,
          charger: f.charger_id,
          priority: 'High',
          status: 'Open',
          site_visit: 'No',
          description: `OCPP Fault Incident #${f.id} on ${f.charger_id} (Connector ${f.connector_no}). ${f.info || ''}`.trim(),
        }),
      });
      onToast(`Created maintenance ticket for ${f.charger_id}.`);
      setTab('tickets');
      await loadData();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not create ticket from fault.');
    } finally {
      setBusy(false);
    }
  };

  const resolveFaultIncident = async (f: FaultRecord) => {
    setBusy(true);
    try {
      await apiFetch(`/monitoring/faults/${f.id}/resolve`, { method: 'POST' });
      onToast(`Resolved fault #${f.id} on ${f.charger_id}.`);
      await loadData();
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not resolve fault.');
    } finally {
      setBusy(false);
    }
  };

  const exportCsv = () => {
    if (tab === 'service_requests') {
      const headers = ['#', 'Customer', 'Type', 'Status', 'Message', 'Assignee', 'Raised'];
      const lines = [
        headers.join(','),
        ...filteredServiceRequests.map((r) =>
          [
            `#${r.id}`,
            `"${(r.customer_name || '').replace(/"/g, '""')}"`,
            `"${(r.issue_category || 'Other').replace(/"/g, '""')}"`,
            r.status,
            `"${(r.description || r.title || '').replace(/"/g, '""')}"`,
            `"${(r.assignee || '—').replace(/"/g, '""')}"`,
            formatRaisedDate(r.complaint_date || r.updated_at),
          ].join(',')
        ),
      ];
      downloadBlob(lines.join('\n'), 'chargersetu-service-requests.csv');
      return;
    }

    const rowsToExport =
      selectedIds.length > 0 ? filteredTickets.filter((t) => selectedIds.includes(t.id)) : filteredTickets;
    const headers = ['#', 'Title', 'Charger', 'Priority', 'Status', 'Assignee', 'Site Visit', 'Updated'];
    const lines = [
      headers.join(','),
      ...rowsToExport.map((t) =>
        [
          `#${t.id}`,
          `"${(t.title || '').replace(/"/g, '""')}"`,
          `"${(t.charger || '—').replace(/"/g, '""')}"`,
          t.priority,
          t.status,
          `"${(t.assignee || '—').replace(/"/g, '""')}"`,
          t.site_visit || 'No',
          t.updated_at || '',
        ].join(',')
      ),
    ];
    downloadBlob(lines.join('\n'), 'chargersetu-maintenance-tickets.csv');
  };

  const downloadBlob = (content: string, filename: string) => {
    const blob = new Blob([content], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  const allSelected =
    filteredTickets.length > 0 && filteredTickets.every((t) => selectedIds.includes(t.id));

  const pillBtn = (active: boolean): React.CSSProperties => ({
    border: active ? '1px solid #499d73' : '1px solid var(--border)',
    background: active ? '#499d73' : 'transparent',
    color: active ? '#ffffff' : 'var(--text)',
    borderRadius: '999px',
    padding: '6px 13px',
    fontSize: '12.5px',
    fontWeight: active ? 600 : 500,
    cursor: 'pointer',
    display: 'inline-flex',
    alignItems: 'center',
    gap: '6px',
    whiteSpace: 'nowrap',
  });

  const subTabStyle = (active: boolean): React.CSSProperties => ({
    background: 'transparent',
    border: 'none',
    borderBottom: active ? '2px solid #499d73' : '2px solid transparent',
    color: active ? 'var(--text)' : 'var(--muted)',
    fontWeight: active ? 600 : 500,
    fontSize: '13.5px',
    padding: '10px 18px',
    cursor: 'pointer',
    marginBottom: '-1px',
  });

  const selectStyle: React.CSSProperties = {
    background: 'var(--surface, #111827)',
    color: 'var(--text)',
    border: '1px solid var(--border)',
    borderRadius: '8px',
    padding: '8px 12px',
    fontSize: '13px',
    minWidth: '140px',
  };

  return (
    <div className="page-stack" style={{ gap: '16px' }}>
      {/* Header */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          <h1 style={{ margin: 0, fontSize: '20px', fontWeight: 700 }}>Maintenance Tickets</h1>
          <p style={{ margin: '4px 0 0', fontSize: '13px', color: 'var(--muted)' }}>
            Your team&apos;s own work: installation, maintenance and faults. Need help from the ChargerSetu Support team?{' '}
            <button
              type="button"
              onClick={() => setTab('service_requests')}
              style={{ background: 'none', border: 'none', color: '#499d73', padding: 0, cursor: 'pointer', fontSize: '13px', fontWeight: 500 }}
            >
              Help &amp; Support →
            </button>
          </p>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <button
            type="button"
            className="button button-quiet"
            onClick={exportCsv}
            style={{ border: '1px solid var(--border)', padding: '8px 14px', fontSize: '13px', fontWeight: 600 }}
          >
            <Download size={14} /> Export CSV
          </button>
          <button
            type="button"
            className="button button-primary"
            onClick={() => openCreateModal(tab === 'service_requests' ? 'service_request' : 'ticket')}
            style={{ padding: '8px 15px', fontSize: '13px', fontWeight: 600 }}
          >
            <Plus size={15} /> {tab === 'service_requests' ? 'New request' : 'New ticket'}
          </button>
        </div>
      </div>

      {/* Underline Sub-tabs */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '4px', borderBottom: '1px solid var(--border)' }}>
        <button type="button" style={subTabStyle(tab === 'tickets')} onClick={() => setTab('tickets')}>
          Tickets
        </button>
        <button type="button" style={subTabStyle(tab === 'faults')} onClick={() => setTab('faults')}>
          Faults{activeFaultsCount > 0 ? ` (${activeFaultsCount})` : ''}
        </button>
        <button type="button" style={subTabStyle(tab === 'service_requests')} onClick={() => setTab('service_requests')}>
          Service Requests ({openServiceRequestsCount || serviceRequests.length})
        </button>
      </div>

      {/* TAB 1: TICKETS */}
      {tab === 'tickets' && (
        <>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', alignItems: 'center' }}>
            {TICKET_STATUSES.map((st) => (
              <button key={st} type="button" style={pillBtn(ticketStatus === st)} onClick={() => setTicketStatus(st)}>
                <span>{st}</span>
                <span style={{ opacity: ticketStatus === st ? 0.95 : 0.7, fontWeight: 700 }}>{ticketStatusCounts[st] ?? 0}</span>
              </button>
            ))}
          </div>

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '10px', alignItems: 'center' }}>
            <div style={{ position: 'relative', flex: '1 1 280px' }}>
              <Search size={14} style={{ position: 'absolute', left: '12px', top: '50%', transform: 'translateY(-50%)', color: 'var(--muted)' }} />
              <input
                value={searchText}
                onChange={(e) => setSearchText(e.target.value)}
                placeholder="Search title or description..."
                style={{
                  ...selectStyle,
                  width: '100%',
                  paddingLeft: '34px',
                  boxSizing: 'border-box',
                }}
              />
            </div>

            <select aria-label="Filter by priority" style={selectStyle} value={priorityFilter} onChange={(e) => setPriorityFilter(e.target.value)}>
              <option value="">Any priority</option>
              {PRIORITIES.map((p) => (
                <option key={p} value={p}>{p}</option>
              ))}
            </select>

            <select aria-label="Filter by assignee" style={selectStyle} value={assigneeFilter} onChange={(e) => setAssigneeFilter(e.target.value)}>
              <option value="">Anyone assigned</option>
              <option value="__unassigned__">Unassigned</option>
              {assignees.map((a) => (
                <option key={a} value={a}>{a}</option>
              ))}
            </select>

            <select aria-label="Filter by charger" style={selectStyle} value={chargerFilter} onChange={(e) => setChargerFilter(e.target.value)}>
              <option value="">Any charger</option>
              {chargers.map((c) => (
                <option key={String(c.charger_id)} value={String(c.charger_id)}>{String(c.charger_id)}</option>
              ))}
            </select>

            <select aria-label="Filter by site visit" style={selectStyle} value={siteVisitFilter} onChange={(e) => setSiteVisitFilter(e.target.value)}>
              <option value="">Any site visit</option>
              <option value="Yes">Site visit: Yes</option>
              <option value="No">Site visit: No</option>
            </select>
          </div>

          {selectedIds.length > 0 && (
            <div className="panel" style={{ padding: '10px 14px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '10px' }}>
              <span style={{ fontSize: '13px', fontWeight: 600 }}>{selectedIds.length} ticket(s) selected</span>
              <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                <button type="button" className="button button-quiet" disabled={busy} onClick={() => void bulkUpdateStatus('In progress')}>Mark In progress</button>
                <button type="button" className="button button-quiet" disabled={busy} onClick={() => void bulkUpdateStatus('Resolved')}>Mark Resolved</button>
                <button type="button" className="button button-quiet" onClick={() => setSelectedIds([])}>Clear</button>
              </div>
            </div>
          )}

          <section className="panel" style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid var(--border)', color: 'var(--muted)', fontSize: '11.5px', letterSpacing: '0.04em' }}>
                  <th style={{ width: '36px', padding: '12px 14px', textAlign: 'center' }}>
                    <input
                      type="checkbox"
                      aria-label="Select all tickets"
                      checked={allSelected}
                      onChange={(e) => setSelectedIds(e.target.checked ? filteredTickets.map((t) => t.id) : [])}
                    />
                  </th>
                  <th style={{ padding: '12px 10px', textAlign: 'left', width: '64px' }}>#</th>
                  <th style={{ padding: '12px 12px', textAlign: 'left' }}>TITLE</th>
                  <th style={{ padding: '12px 12px', textAlign: 'left' }}>CHARGER</th>
                  <th style={{ padding: '12px 12px', textAlign: 'left' }}>PRIORITY</th>
                  <th style={{ padding: '12px 12px', textAlign: 'left' }}>STATUS</th>
                  <th style={{ padding: '12px 12px', textAlign: 'left' }}>ASSIGNEE</th>
                  <th style={{ padding: '12px 14px', textAlign: 'left' }}>UPDATED</th>
                </tr>
              </thead>
              <tbody>
                {loading && filteredTickets.length === 0 ? (
                  <tr><td colSpan={8} style={{ padding: '24px', textAlign: 'center', color: 'var(--muted)' }}>Loading tickets…</td></tr>
                ) : filteredTickets.length === 0 ? (
                  <tr>
                    <td colSpan={8} style={{ padding: '28px', textAlign: 'center', color: 'var(--muted)' }}>
                      No maintenance tickets match the current filters.
                    </td>
                  </tr>
                ) : (
                  filteredTickets.map((t) => {
                    const checked = selectedIds.includes(t.id);
                    return (
                      <tr
                        key={t.id}
                        style={{ borderBottom: '1px solid var(--border)', cursor: 'pointer' }}
                        onClick={() => openEditModal(t)}
                      >
                        <td style={{ padding: '13px 14px', textAlign: 'center' }} onClick={(e) => e.stopPropagation()}>
                          <input
                            type="checkbox"
                            aria-label={`Select ticket #${t.id}`}
                            checked={checked}
                            onChange={(e) =>
                              setSelectedIds((prev) => (e.target.checked ? [...prev, t.id] : prev.filter((x) => x !== t.id)))
                            }
                          />
                        </td>
                        <td style={{ padding: '13px 10px', color: 'var(--muted)', fontWeight: 500 }}>#{t.id}</td>
                        <td style={{ padding: '13px 12px', fontWeight: 600 }}>{t.title}</td>
                        <td style={{ padding: '13px 12px', color: 'var(--muted)' }}>{t.charger || '—'}</td>
                        <td style={{ padding: '13px 12px' }}>
                          <span style={{ ...priorityBadgeStyle(t.priority), padding: '3px 10px', borderRadius: '999px', fontSize: '11.5px', fontWeight: 600 }}>
                            {t.priority}
                          </span>
                        </td>
                        <td style={{ padding: '13px 12px' }}>
                          <span style={{ ...statusBadgeStyle(t.status), padding: '3px 10px', borderRadius: '999px', fontSize: '11.5px', fontWeight: 600 }}>
                            {t.status}
                          </span>
                        </td>
                        <td style={{ padding: '13px 12px', color: 'var(--muted)' }}>{t.assignee || '—'}</td>
                        <td style={{ padding: '13px 14px', color: 'var(--muted)', whiteSpace: 'nowrap' }}>{t.updated_at || '—'}</td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </section>
        </>
      )}

      {/* TAB 2: FAULTS */}
      {tab === 'faults' && (
        <>
          <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '10px' }}>
            <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
              <button type="button" style={pillBtn(faultFilter === 'all')} onClick={() => setFaultFilter('all')}>
                All <b>{faults.length}</b>
              </button>
              <button type="button" style={pillBtn(faultFilter === 'active')} onClick={() => setFaultFilter('active')}>
                Active <b>{activeFaultsCount}</b>
              </button>
              <button type="button" style={pillBtn(faultFilter === 'resolved')} onClick={() => setFaultFilter('resolved')}>
                Resolved <b>{faults.length - activeFaultsCount}</b>
              </button>
            </div>
            <div style={{ position: 'relative', minWidth: '240px' }}>
              <Search size={14} style={{ position: 'absolute', left: '12px', top: '50%', transform: 'translateY(-50%)', color: 'var(--muted)' }} />
              <input
                value={faultSearch}
                onChange={(e) => setFaultSearch(e.target.value)}
                placeholder="Filter by charger or error code..."
                style={{ ...selectStyle, width: '100%', paddingLeft: '34px', boxSizing: 'border-box' }}
              />
            </div>
          </div>

          <section className="panel" style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid var(--border)', color: 'var(--muted)', fontSize: '11.5px', letterSpacing: '0.04em' }}>
                  <th style={{ padding: '12px 14px', textAlign: 'left' }}>#</th>
                  <th style={{ padding: '12px 12px', textAlign: 'left' }}>CHARGER</th>
                  <th style={{ padding: '12px 12px', textAlign: 'left' }}>CONNECTOR</th>
                  <th style={{ padding: '12px 12px', textAlign: 'left' }}>ERROR CODE</th>
                  <th style={{ padding: '12px 12px', textAlign: 'left' }}>DETAILS</th>
                  <th style={{ padding: '12px 12px', textAlign: 'left' }}>STATUS</th>
                  <th style={{ padding: '12px 12px', textAlign: 'left' }}>STARTED</th>
                  <th style={{ padding: '12px 14px', textAlign: 'right' }}>ACTIONS</th>
                </tr>
              </thead>
              <tbody>
                {filteredFaults.length === 0 ? (
                  <tr>
                    <td colSpan={8} style={{ padding: '28px', textAlign: 'center', color: 'var(--muted)' }}>
                      No OCPP charger faults found for this filter.
                    </td>
                  </tr>
                ) : (
                  filteredFaults.map((f) => (
                    <tr key={f.id} style={{ borderBottom: '1px solid var(--border)' }}>
                      <td style={{ padding: '13px 14px', color: 'var(--muted)' }}>#{f.id}</td>
                      <td style={{ padding: '13px 12px', fontWeight: 600 }}>{f.charger_id}</td>
                      <td style={{ padding: '13px 12px' }}>Conn {f.connector_no}</td>
                      <td style={{ padding: '13px 12px' }}>
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', color: f.resolved ? 'var(--text)' : '#f87171', fontWeight: 600 }}>
                          {!f.resolved && <AlertTriangle size={13} />}
                          {f.error_code || 'Faulted'}
                        </span>
                      </td>
                      <td style={{ padding: '13px 12px', color: 'var(--muted)' }}>{f.info || f.vendor_error_code || '—'}</td>
                      <td style={{ padding: '13px 12px' }}>
                        <span style={{ ...statusBadgeStyle(f.resolved ? 'Resolved' : 'Faulted'), padding: '3px 10px', borderRadius: '999px', fontSize: '11.5px', fontWeight: 600 }}>
                          {f.resolved ? 'Resolved' : 'Faulted'}
                        </span>
                      </td>
                      <td style={{ padding: '13px 12px', color: 'var(--muted)', whiteSpace: 'nowrap' }}>{formatRaisedDate(f.started_at)}</td>
                      <td style={{ padding: '13px 14px', textAlign: 'right', whiteSpace: 'nowrap' }}>
                        <div style={{ display: 'inline-flex', gap: '8px' }}>
                          <button type="button" className="button button-quiet" disabled={busy} onClick={() => void createTicketFromFault(f)} style={{ padding: '5px 10px', fontSize: '12px' }}>
                            <Wrench size={12} /> Create Ticket
                          </button>
                          {!f.resolved && (
                            <button type="button" className="button button-primary" disabled={busy} onClick={() => void resolveFaultIncident(f)} style={{ padding: '5px 10px', fontSize: '12px' }}>
                              <CheckCircle2 size={12} /> Resolve
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </section>
        </>
      )}

      {/* TAB 3: SERVICE REQUESTS */}
      {tab === 'service_requests' && (
        <>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', alignItems: 'center' }}>
            {SR_STATUSES.map((st) => (
              <button key={st} type="button" style={pillBtn(srStatus === st)} onClick={() => setSrStatus(st)}>
                {st}
              </button>
            ))}
          </div>

          <section className="panel" style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid var(--border)', color: 'var(--muted)', fontSize: '11.5px', letterSpacing: '0.04em' }}>
                  <th style={{ padding: '12px 16px', textAlign: 'left', width: '70px' }}>#</th>
                  <th style={{ padding: '12px 14px', textAlign: 'center' }}>CUSTOMER</th>
                  <th style={{ padding: '12px 14px', textAlign: 'center' }}>TYPE</th>
                  <th style={{ padding: '12px 14px', textAlign: 'center' }}>STATUS</th>
                  <th style={{ padding: '12px 14px', textAlign: 'center' }}>MESSAGE</th>
                  <th style={{ padding: '12px 14px', textAlign: 'center' }}>ASSIGNEE</th>
                  <th style={{ padding: '12px 16px', textAlign: 'right' }}>RAISED</th>
                </tr>
              </thead>
              <tbody>
                {filteredServiceRequests.length === 0 ? (
                  <tr>
                    <td colSpan={7} style={{ padding: '28px', textAlign: 'center', color: 'var(--muted)' }}>
                      No customer service requests found for status &ldquo;{srStatus}&rdquo;. Customer QR complaints and refund requests appear here automatically.
                    </td>
                  </tr>
                ) : (
                  filteredServiceRequests.map((r) => {
                    const msg = r.description || r.title || '—';
                    return (
                      <tr
                        key={r.id}
                        style={{ borderBottom: '1px solid var(--border)', cursor: 'pointer' }}
                        onClick={() => openEditModal(r)}
                      >
                        <td style={{ padding: '14px 16px', color: 'var(--muted)', fontWeight: 500 }}>#{r.id}</td>
                        <td style={{ padding: '14px 14px', textAlign: 'center', fontWeight: 500 }}>{r.customer_name || 'Customer'}</td>
                        <td style={{ padding: '14px 14px', textAlign: 'center' }}>{r.issue_category || 'Other'}</td>
                        <td style={{ padding: '14px 14px', textAlign: 'center' }}>
                          <span style={{ ...statusBadgeStyle(r.status), padding: '3px 10px', borderRadius: '999px', fontSize: '11.5px', fontWeight: 600 }}>
                            {r.status}
                          </span>
                        </td>
                        <td style={{ padding: '14px 14px', textAlign: 'center', maxWidth: '380px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {msg}
                        </td>
                        <td style={{ padding: '14px 14px', textAlign: 'center', color: 'var(--muted)' }}>{r.assignee || '—'}</td>
                        <td style={{ padding: '14px 16px', textAlign: 'right', color: 'var(--muted)', whiteSpace: 'nowrap' }}>
                          {formatRaisedDate(r.complaint_date || r.updated_at)}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </section>
        </>
      )}

      {/* Create Modal */}
      {createOpen && (
        <Modal
          title={createMode === 'service_request' ? 'New Service Request' : 'New Maintenance Ticket'}
          subtitle={createMode === 'service_request' ? 'Log a customer refund, balance, or charger support request.' : 'Track installation, preventive maintenance, or fault repairs.'}
          onClose={() => setCreateOpen(false)}
          footer={
            <>
              <button className="button button-quiet" onClick={() => setCreateOpen(false)}>Cancel</button>
              <button className="button button-primary" disabled={busy} onClick={() => void submitCreate()}>
                {busy ? 'Creating…' : createMode === 'service_request' ? 'Create request' : 'Create ticket'}
              </button>
            </>
          }
        >
          <div className="form-grid">
            {createMode === 'service_request' ? (
              <>
                <Field label="Customer Name *"><input value={form.customer_name} onChange={(e) => setForm({ ...form, customer_name: e.target.value })} placeholder="e.g. Ankit" /></Field>
                <Field label="Request Type">
                  <select value={form.issue_category} onChange={(e) => setForm({ ...form, issue_category: e.target.value })}>
                    <option value="Balance refund">Balance refund</option>
                    <option value="Refund">Refund</option>
                    <option value="Charger">Charger</option>
                    <option value="Billing">Billing</option>
                    <option value="Other">Other</option>
                  </select>
                </Field>
                <Field label="Customer Phone"><input value={form.customer_phone} onChange={(e) => setForm({ ...form, customer_phone: e.target.value })} placeholder="+91…" /></Field>
                <Field label="Customer Email"><input value={form.customer_email} onChange={(e) => setForm({ ...form, customer_email: e.target.value })} placeholder="customer@example.com" /></Field>
                <Field label="Charger">
                  <select value={form.charger} onChange={(e) => setForm({ ...form, charger: e.target.value })}>
                    <option value="—">—</option>
                    {chargers.map((c) => (
                      <option key={String(c.charger_id)} value={String(c.charger_id)}>{String(c.charger_id)}</option>
                    ))}
                  </select>
                </Field>
                <Field label="Assignee"><input value={form.assignee === '—' ? '' : form.assignee} onChange={(e) => setForm({ ...form, assignee: e.target.value || '—' })} placeholder="Optional assignee" /></Field>
                <Field label="Message *"><textarea rows={3} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} placeholder="Customer request or issue details…" /></Field>
              </>
            ) : (
              <>
                <Field label="Title *"><input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder="e.g. Fault: UnderVoltage on CS-01" /></Field>
                <Field label="Charger">
                  <select value={form.charger} onChange={(e) => setForm({ ...form, charger: e.target.value })}>
                    <option value="—">—</option>
                    {chargers.map((c) => (
                      <option key={String(c.charger_id)} value={String(c.charger_id)}>{String(c.charger_id)}</option>
                    ))}
                  </select>
                </Field>
                <Field label="Priority">
                  <select value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })}>
                    {PRIORITIES.map((p) => <option key={p} value={p}>{p}</option>)}
                  </select>
                </Field>
                <Field label="Status">
                  <select value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
                    {TICKET_STATUSES.filter((s) => s !== 'All').map((s) => <option key={s} value={s}>{s}</option>)}
                  </select>
                </Field>
                <Field label="Assignee"><input value={form.assignee === '—' ? '' : form.assignee} onChange={(e) => setForm({ ...form, assignee: e.target.value || '—' })} placeholder="Technician or operator name" /></Field>
                <Field label="Site Visit Required">
                  <select value={form.site_visit} onChange={(e) => setForm({ ...form, site_visit: e.target.value })}>
                    <option value="No">No</option>
                    <option value="Yes">Yes</option>
                  </select>
                </Field>
                <Field label="Description"><textarea rows={3} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} placeholder="Describe symptoms, parts needed, or action plan…" /></Field>
              </>
            )}
          </div>
        </Modal>
      )}

      {/* Edit / Inspect Modal */}
      {editing && (
        <Modal
          title={`${editing.is_service_request ? 'Service Request' : 'Ticket'} #${editing.id}`}
          subtitle={editing.complaint_id ? `Complaint Ref: ${editing.complaint_id}` : `Last updated ${editing.updated_at || '—'}`}
          onClose={() => setEditing(null)}
          footer={
            <div style={{ display: 'flex', justifyContent: 'space-between', width: '100%', gap: '10px' }}>
              <button className="button button-quiet" style={{ color: '#ef4444' }} disabled={busy} onClick={() => void removeTicket(editing.id)}>
                <Trash2 size={14} /> Delete
              </button>
              <div style={{ display: 'flex', gap: '8px' }}>
                <button className="button button-quiet" onClick={() => setEditing(null)}>Cancel</button>
                <button className="button button-primary" disabled={busy} onClick={() => void submitEdit()}>
                  {busy ? 'Saving…' : 'Save changes'}
                </button>
              </div>
            </div>
          }
        >
          <div className="form-grid">
            {editing.is_service_request && (
              <div className="panel" style={{ padding: '10px 12px', gridColumn: '1 / -1', fontSize: '12.5px', display: 'grid', gap: '4px' }}>
                <div><b>Customer:</b> {editing.customer_name || '—'}</div>
                {editing.customer_phone && <div><b>Phone:</b> {editing.customer_phone}</div>}
                {editing.customer_email && <div><b>Email:</b> {editing.customer_email}</div>}
                {editing.charger && editing.charger !== '—' && <div><b>Charger:</b> {editing.charger}</div>}
              </div>
            )}
            {!editing.is_service_request && (
              <Field label="Title"><input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></Field>
            )}
            {editing.is_service_request && (
              <Field label="Type"><input value={form.issue_category} onChange={(e) => setForm({ ...form, issue_category: e.target.value })} /></Field>
            )}
            <Field label="Status">
              <select value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
                {TICKET_STATUSES.filter((s) => s !== 'All').map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </Field>
            {!editing.is_service_request && (
              <Field label="Priority">
                <select value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })}>
                  {PRIORITIES.map((p) => <option key={p} value={p}>{p}</option>)}
                </select>
              </Field>
            )}
            <Field label="Assignee"><input value={form.assignee === '—' ? '' : form.assignee} onChange={(e) => setForm({ ...form, assignee: e.target.value || '—' })} placeholder="Unassigned" /></Field>
            {!editing.is_service_request && (
              <Field label="Site Visit">
                <select value={form.site_visit} onChange={(e) => setForm({ ...form, site_visit: e.target.value })}>
                  <option value="No">No</option>
                  <option value="Yes">Yes</option>
                </select>
              </Field>
            )}
            <Field label={editing.is_service_request ? 'Message' : 'Description'}>
              <textarea rows={3} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
            </Field>
            <Field label="Internal Remarks">
              <textarea rows={2} value={form.remarks} onChange={(e) => setForm({ ...form, remarks: e.target.value })} placeholder="Add resolution notes or tracking info…" />
            </Field>
          </div>
        </Modal>
      )}
    </div>
  );
}
