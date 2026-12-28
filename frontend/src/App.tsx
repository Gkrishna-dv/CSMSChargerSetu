import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from 'react';
import { Link, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { Activity, AlertTriangle, ArrowRight, ArrowUpRight, Bolt, ChevronDown, ChevronLeft, ChevronRight, Command, HelpCircle, LogOut, Moon, Plus, Search, Sun, X } from 'lucide-react';
import { navigation } from './config/navigation.config';
import { hasPermission, routePermissions, type PermissionKey } from './config/permissions.config';
import { appConfig } from './config/app.config';
import { apiBase, apiFetch, dataMode } from './core/api/client';
import { useLiveEvents, type LiveEvent } from './core/api/useLiveEvents';
import { routeTitles } from './core/layout/routes';
import { Badge, Field, Modal } from './core/ui/controls';
import type { Row } from './data/types';
import { AuthProvider, useAuth } from './auth/AuthProvider';
import AnalyticsPage from './features/analytics/AnalyticsPage';
import AnalyticsReportPage from './features/analytics/AnalyticsReportPage';
import ResourcePage from './features/shared/ResourcePage';
import DetailPage from './features/shared/DetailPage';
import SettingsPage from './features/settings/SettingsPage';
import OcppPage from './features/ocpp/OcppPage';
import TicketsPage from './features/tickets/TicketsPage';
import RfidUsersPage from './features/rfid/RfidUsersPage';
import PowerAllocationPage from './features/upgrade/PowerAllocationPage';
import EvDatabasePage from './features/upgrade/EvDatabasePage';
import CompatibilityPage from './features/upgrade/CompatibilityPage';
import FirmwarePage from './features/upgrade/FirmwarePage';
import CapabilitiesPage from './features/upgrade/CapabilitiesPage';
import HardwareHistoryPage from './features/upgrade/HardwareHistoryPage';
import PaymentsPage from './features/business/PaymentsPage';
import CustomersPage from './features/business/CustomersPage';
import BillingInvoicesPage from './features/business/BillingInvoicesPage';
import PartnersSettlementsPage from './features/business/PartnersSettlementsPage';
import OcpiRoamingPage from './features/business/OcpiRoamingPage';
import PaymentFlow from './features/public/PaymentFlow';

type FaultItem = {
  id: number;
  charger_id: string;
  connector_no: number;
  status: string;
  error_code: string;
  info: string;
  started_at: string;
};

function DashboardApp() {
  const [theme, setTheme] = useState<'dark' | 'light'>(() => (localStorage.getItem('csms.theme') === 'light' ? 'light' : 'dark'));
  const [collapsed, setCollapsed] = useState(false);
  const [assistant, setAssistant] = useState(false);
  const [palette, setPalette] = useState(false);
  const [paletteText, setPaletteText] = useState('');
  const [toast, setToast] = useState('');
  const [stations, setStations] = useState<Row[]>([]);
  const [chargers, setChargers] = useState<Row[]>([]);
  const [partnerCount, setPartnerCount] = useState(0);
  const [openFaults, setOpenFaults] = useState<FaultItem[]>([]);
  const [alertsOpen, setAlertsOpen] = useState(false);
  const [liveTick, setLiveTick] = useState(0);

  const location = useLocation();
  const navigate = useNavigate();
  const { user, logout, updateUser } = useAuth();
  const [accountModal, setAccountModal] = useState(false);
  const [accountBusy, setAccountBusy] = useState(false);
  const [accountForm, setAccountForm] = useState({ username: user.username, password: '' });

  const tell = useCallback((message: string) => {
    setToast(message);
    window.setTimeout(() => setToast(''), 3400);
  }, []);

  const refreshNetwork = useCallback(async () => {
    if (dataMode === 'mock') return;
    try {
      const [st, ch, mon] = await Promise.all([
        apiFetch<Row[]>('/stations').catch(() => []),
        apiFetch<Row[]>('/chargers').catch(() => []),
        apiFetch<{ open_faults?: FaultItem[] }>('/monitoring/overview').catch(() => ({ open_faults: [] })),
      ]);
      setStations(st);
      setChargers(ch);
      setOpenFaults(mon.open_faults || []);
      apiFetch<Row[]>('/partners').then((p) => setPartnerCount(p.length)).catch(() => undefined);
    } catch {
      // ignore transient refresh failure
    }
  }, []);

  useEffect(() => {
    void refreshNetwork();
  }, [refreshNetwork]);

  const handleLiveEvent = useCallback((event: LiveEvent) => {
    if (event.type === 'fault_detected') {
      tell(`Fault on ${event.chargerId || 'charger'} (Conn ${event.connectorNo ?? 0}): ${event.errorCode || 'Faulted'}`);
    } else if (event.type === 'charger_connected') {
      tell(`${event.chargerId} connected`);
    } else if (event.type === 'charger_disconnected') {
      tell(`${event.chargerId} disconnected`);
    }
    if (event.type !== 'connected') {
      setLiveTick((t) => t + 1);
      if (['charger_connected', 'charger_disconnected', 'status_notification', 'fault_detected', 'fault_resolved', 'session_started', 'session_stopped', 'boot_notification'].includes(event.type)) {
        void refreshNetwork();
      }
    }
  }, [refreshNetwork, tell]);

  const wsConnected = useLiveEvents(handleLiveEvent);

  const saveAdminAccount = async () => {
    if (accountForm.password && accountForm.password.length < 12) {
      tell('New passwords must contain at least 12 characters.');
      return;
    }
    setAccountBusy(true);
    try {
      const updated = await apiFetch<typeof user>('/auth/me', {
        method: 'PATCH',
        body: JSON.stringify({ username: accountForm.username, ...(accountForm.password ? { password: accountForm.password } : {}) }),
      });
      updateUser(updated);
      setAccountModal(false);
      setAccountForm({ username: updated.username, password: '' });
      tell('Account updated successfully.');
    } catch (error) {
      tell(error instanceof Error ? error.message : 'Could not update login.');
    } finally {
      setAccountBusy(false);
    }
  };

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem('csms.theme', theme);
  }, [theme]);

  useEffect(() => {
    const handle = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPalette(true);
      }
      if (e.key === 'Escape') {
        setPalette(false);
        setAssistant(false);
        setAlertsOpen(false);
      }
    };
    window.addEventListener('keydown', handle);
    return () => window.removeEventListener('keydown', handle);
  }, []);

  const canAccess = (permission: PermissionKey) => hasPermission(user.role, user.permissions, permission);
  const visibleNavigation = navigation.filter((item) => {
    if (item.label === 'AI Assistant') return canAccess('analytics.read');
    if (item.locked) return true;
    if (item.children) return item.children.some((child) => child.locked || !routePermissions[child.path] || canAccess(routePermissions[child.path]));
    return !routePermissions[item.path] || canAccess(routePermissions[item.path]);
  });

  const allRoutes = useMemo(() => Object.entries(routeTitles).map(([path, title]) => ({ path, title })), []);
  const filteredRoutes = allRoutes.filter((r) => `${r.title} ${r.path}`.toLowerCase().includes(paletteText.toLowerCase()));
  const chooseRoute = (path: string) => {
    setPalette(false);
    setPaletteText('');
    if (path === '/assistant') {
      setAssistant(true);
      return;
    }
    navigate(path);
  };

  return (
    <div className={`app-shell ${collapsed ? 'sidebar-collapsed' : ''}`}>
      <aside className="sidebar">
        <div className="brand-lockup">
          <BrandMark />
          <div className="brand-text"><b>CHARGERSETU</b><span>NETWORK OPERATIONS</span></div>
          <button className="collapse-btn" onClick={() => setCollapsed(!collapsed)} aria-label="Collapse sidebar">
            {collapsed ? <ChevronRight size={16} /> : <ChevronLeft size={16} />}
          </button>
        </div>
        <div className="sidebar-scroll">
          <div className="nav-caption">WORKSPACE</div>
          <nav className="side-nav">
            {visibleNavigation.map((item) => {
              const Icon = item.icon!;
              const active = location.pathname === item.path || Boolean(item.children?.some((c) => c.path === location.pathname)) || location.pathname.startsWith(`${item.path}/`);
              const expanded = Boolean(item.children && active);
              if (item.label === 'AI Assistant') {
                return <button className={`nav-item ${assistant ? 'active' : ''}`} key={item.label} onClick={() => setAssistant(true)} title={item.label}><Icon size={17} /><span>{item.label}</span><span className="nav-spark">✦</span></button>;
              }
              if (item.locked) {
                return <button className="nav-item locked-nav" key={item.label} onClick={() => tell(`${item.label} is locked for this account.`)} title={item.label}><Icon size={17} /><span>{item.label}</span><span className="lock-glyph">⌑</span></button>;
              }
              if (item.children) {
                return (
                  <div className="nav-group" key={item.label}>
                    <button className={`nav-item ${active ? 'active' : ''}`} onClick={() => navigate(item.path)} title={item.label}><Icon size={17} /><span>{item.label}</span><ChevronDown size={14} className={expanded ? 'expanded' : ''} /></button>
                    {expanded && (
                      <div className="nav-children">
                        {item.children.filter((child) => child.locked || !routePermissions[child.path] || canAccess(routePermissions[child.path])).map((child) => (
                          <button key={child.path} className={`nav-child ${location.pathname === child.path ? 'active' : ''} ${child.locked ? 'locked' : ''}`} onClick={() => (child.locked ? tell(`${child.label} is locked.`) : navigate(child.path))}>
                            {child.label}{child.locked && <span>⌑</span>}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                );
              }
              return <Link key={item.path} to={item.path} className={`nav-item ${active ? 'active' : ''}`} title={item.label}><Icon size={17} /><span>{item.label}</span></Link>;
            })}
          </nav>
          <div className="nav-caption nav-caption-lower">ACCOUNT</div>
          <button className="nav-item" onClick={() => tell('Help center is available to workspace accounts.')}><HelpCircle size={17} /><span>Help center</span><ArrowUpRight size={13} /></button>
        </div>
        <div className="sidebar-footer">
          <button className="theme-toggle" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>
            <span className="theme-icon">{theme === 'dark' ? <Sun size={16} /> : <Moon size={16} />}</span>
            <span>{theme === 'dark' ? 'Light Mode' : 'Dark Mode'}</span>
            <span className="theme-toggle-track"><i /></span>
          </button>
          <button className="logout-button" onClick={() => void logout()}><LogOut size={16} /><span>Logout</span></button>
          <div className="version-row"><span>ChargerSetu</span><Badge tone="neutral">{appConfig.version}</Badge></div>
        </div>
      </aside>

      <div className="workspace">
        <header className="topbar">
          <div className="topbar-left">
            <div className="mobile-brand"><BrandMark /><b>CHARGERSETU</b></div>
            <button className="global-search" onClick={() => setPalette(true)}>
              <Search size={16} />
              <span>Search chargers, stations, sessions...</span>
              <kbd><Command size={11} /> K</kbd>
            </button>
          </div>
          <div className="topbar-right" style={{ position: 'relative' }}>
            <Badge tone={wsConnected ? 'green' : 'neutral'}>{wsConnected ? 'LIVE STREAM' : 'SYNCING'}</Badge>
            <button className="top-icon" onClick={() => setAlertsOpen((v) => !v)} aria-label="Fault notifications">
              {openFaults.length > 0 && <span className="notice-dot" />}
              <Activity size={17} />
            </button>
            {alertsOpen && (
              <div className="panel" style={{ position: 'absolute', top: '48px', right: '48px', width: '320px', maxHeight: '380px', overflowY: 'auto', zIndex: 60, padding: '12px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
                  <b>Fault Notifications ({openFaults.length})</b>
                  <button className="icon-button" onClick={() => setAlertsOpen(false)}><X size={14} /></button>
                </div>
                {openFaults.length === 0 ? (
                  <div style={{ color: 'var(--muted)', fontSize: '13px', padding: '12px 0' }}>No active charger faults reported.</div>
                ) : (
                  openFaults.map((f) => (
                    <button
                      key={f.id}
                      type="button"
                      className="panel"
                      style={{ width: '100%', textAlign: 'left', padding: '10px', marginBottom: '8px', cursor: 'pointer', borderColor: 'rgba(239,68,68,0.4)' }}
                      onClick={() => { setAlertsOpen(false); navigate(`/chargers/${encodeURIComponent(f.charger_id)}`); }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px', color: '#ef4444', fontWeight: 600, fontSize: '13px' }}>
                        <AlertTriangle size={14} /> {f.charger_id} · Conn {f.connector_no}
                      </div>
                      <div style={{ fontSize: '12px', marginTop: '4px' }}>{f.error_code} {f.info ? `· ${f.info}` : ''}</div>
                    </button>
                  ))
                )}
              </div>
            )}
            <button
              className="profile-badge"
              onClick={() => { if (user.role === 'admin') { setAccountForm({ username: user.username, password: '' }); setAccountModal(true); } }}
              title={user.role === 'admin' ? 'Edit admin login' : undefined}
            >
              <div className="profile-avatar">{user.full_name.split(/\s+/).map((p) => p[0]).join('').slice(0, 2).toUpperCase()}</div>
              <div><b>{user.full_name}</b><span>{user.role === 'admin' ? 'Admin account' : 'Network account'}</span></div>
              <ChevronDown size={14} />
            </button>
          </div>
        </header>

        <main className="main-content">
          <Routes>
            <Route path="/" element={<Navigate to="/overview" replace />} />
            <Route path="/overview" element={<AccessRoute permission="analytics.read"><AnalyticsPage partnerCount={partnerCount} stations={stations} chargers={chargers} liveTick={liveTick} /></AccessRoute>} />
            <Route path="/analytics" element={<AccessRoute permission="analytics.read"><AnalyticsReportPage stations={stations} chargers={chargers} liveTick={liveTick} /></AccessRoute>} />
            <Route path="/partners" element={<AccessRoute permission="partners.manage"><ResourcePage path="/partners" onDataChanged={() => void refreshNetwork()} onToast={tell} /></AccessRoute>} />
            <Route path="/stations" element={<AccessRoute permission="stations.manage"><ResourcePage path="/stations" onDataChanged={() => void refreshNetwork()} onToast={tell} liveTick={liveTick} /></AccessRoute>} />
            <Route path="/stations/:id" element={<AccessRoute permission="stations.manage"><DetailPage onToast={tell} liveTick={liveTick} onDataChanged={() => void refreshNetwork()} /></AccessRoute>} />
            <Route path="/chargers" element={<AccessRoute permission="chargers.manage"><ResourcePage path="/chargers" onDataChanged={() => void refreshNetwork()} onToast={tell} liveTick={liveTick} /></AccessRoute>} />
            <Route path="/chargers/:id" element={<AccessRoute permission="chargers.manage"><DetailPage onToast={tell} liveTick={liveTick} onDataChanged={() => void refreshNetwork()} /></AccessRoute>} />
            <Route path="/sessions" element={<Navigate to="/upi/sessions" replace />} />
            <Route path="/upi/sessions" element={<AccessRoute permission="sessions.read"><ResourcePage path="/upi/sessions" onToast={tell} liveTick={liveTick} /></AccessRoute>} />
            <Route path="/upi/tariffs" element={<AccessRoute permission="tariffs.manage"><ResourcePage path="/upi/tariffs" onToast={tell} /></AccessRoute>} />
            <Route path="/upi/schedules" element={<AccessRoute permission="tariffs.manage"><BillingInvoicesPage onToast={tell} /></AccessRoute>} />
            <Route path="/business/payments" element={<AccessRoute permission="sessions.read"><PaymentsPage onToast={tell} /></AccessRoute>} />
            <Route path="/business/settlements" element={<AccessRoute permission="partners.manage"><PartnersSettlementsPage onToast={tell} /></AccessRoute>} />
            <Route path="/business/ocpi" element={<AccessRoute permission="partners.manage"><OcpiRoamingPage onToast={tell} /></AccessRoute>} />
            <Route path="/customers" element={<AccessRoute permission="sessions.read"><CustomersPage onToast={tell} /></AccessRoute>} />
            <Route path="/rfid" element={<AccessRoute permission="sessions.read"><RfidUsersPage onToast={tell} liveTick={liveTick} /></AccessRoute>} />
            <Route path="/ocpp" element={<AccessRoute permission="ocpp.operate"><OcppPage chargers={chargers} onToast={tell} liveTick={liveTick} /></AccessRoute>} />
            <Route path="/upgrade/power-allocation" element={<AccessRoute permission="chargers.manage"><PowerAllocationPage chargers={chargers} onToast={tell} /></AccessRoute>} />
            <Route path="/upgrade/ev-database" element={<AccessRoute permission="chargers.manage"><EvDatabasePage onToast={tell} /></AccessRoute>} />
            <Route path="/upgrade/compatibility" element={<AccessRoute permission="chargers.manage"><CompatibilityPage chargers={chargers} onToast={tell} /></AccessRoute>} />
            <Route path="/upgrade/firmware" element={<AccessRoute permission="chargers.manage"><FirmwarePage chargers={chargers} onToast={tell} liveTick={liveTick} /></AccessRoute>} />
            <Route path="/upgrade/capabilities" element={<AccessRoute permission="chargers.manage"><CapabilitiesPage chargers={chargers} onToast={tell} /></AccessRoute>} />
            <Route path="/upgrade/hardware-history" element={<AccessRoute permission="chargers.manage"><HardwareHistoryPage chargers={chargers} onToast={tell} /></AccessRoute>} />
            <Route path="/tickets" element={<AccessRoute permission="tickets.manage"><TicketsPage chargers={chargers} onToast={tell} liveTick={liveTick} /></AccessRoute>} />
            <Route path="/whatsapp/templates" element={<AccessRoute permission="whatsapp.send"><ResourcePage path="/whatsapp/templates" onToast={tell} /></AccessRoute>} />
            <Route path="/whatsapp/send" element={<AccessRoute permission="whatsapp.send"><ResourcePage path="/whatsapp/send" onToast={tell} /></AccessRoute>} />
            <Route path="/wallets" element={<AccessRoute permission="wallets.read"><ResourcePage path="/wallets" onToast={tell} /></AccessRoute>} />
            <Route path="/team" element={<AccessRoute permission="team.manage"><ResourcePage path="/team" onToast={tell} /></AccessRoute>} />
            <Route path="/settings" element={<AccessRoute permission="settings.manage"><SettingsPage onToast={tell} /></AccessRoute>} />
            <Route path="*" element={<Navigate to="/overview" replace />} />
          </Routes>
        </main>
      </div>

      <button className="assistant-fab" onClick={() => setAssistant(true)} aria-label="Open AI assistant"><span>✦</span></button>
      {assistant && <AssistantDrawer onClose={() => setAssistant(false)} />}
      {accountModal && (
        <Modal
          title="Edit admin login"
          subtitle="Only the administrator can change this workspace login."
          onClose={() => setAccountModal(false)}
          footer={<><button className="button button-quiet" onClick={() => setAccountModal(false)}>Cancel</button><button className="button button-primary" disabled={accountBusy} onClick={() => void saveAdminAccount()}>{accountBusy ? 'Saving…' : 'Save changes'}</button></>}
        >
          <div className="form-grid">
            <Field label="Username" hint="3–40 letters, numbers, dots, underscores, or hyphens."><input value={accountForm.username} onChange={(e) => setAccountForm({ ...accountForm, username: e.target.value })} autoComplete="username" /></Field>
            <Field label="New password (optional)" hint="Leave blank to keep the current password. Minimum 12 characters."><input type="password" value={accountForm.password} onChange={(e) => setAccountForm({ ...accountForm, password: e.target.value })} autoComplete="new-password" placeholder="Leave blank to keep current password" /></Field>
          </div>
        </Modal>
      )}
      {palette && (
        <div className="palette-scrim" onMouseDown={(e) => e.target === e.currentTarget && setPalette(false)}>
          <section className="command-palette">
            <div className="palette-search"><Search size={18} /><input autoFocus placeholder="Jump to a page or search network..." value={paletteText} onChange={(e) => setPaletteText(e.target.value)} /><kbd>ESC</kbd><button className="icon-button" onClick={() => setPalette(false)}><X size={17} /></button></div>
            <div className="palette-caption">QUICK JUMP</div>
            <div className="palette-results">
              {filteredRoutes.slice(0, 9).map((r, i) => (
                <button key={r.path} onClick={() => chooseRoute(r.path)}>
                  <span className="palette-result-icon">{i === 0 ? <Activity size={16} /> : <ArrowRight size={15} />}</span>
                  <span><b>{r.title}</b><small>{r.path}</small></span><kbd>↵</kbd>
                </button>
              ))}
              {filteredRoutes.length === 0 && <div className="palette-empty">No routes match “{paletteText}”.</div>}
            </div>
            <footer><span>↑↓ Navigate</span><span>↵ Open</span><span>ESC Close</span></footer>
          </section>
        </div>
      )}
      {toast && <div className="toast"><span className="toast-icon"><Bolt size={15} /></span>{toast}</div>}
    </div>
  );
}

function AccessRoute({ permission, children }: { permission: PermissionKey; children: ReactNode }) {
  const { user } = useAuth();
  return hasPermission(user.role, user.permissions, permission) ? <>{children}</> : <Navigate to="/overview" replace />;
}

export default function App() {
  const location = useLocation();
  if (location.pathname.startsWith('/qr/')) {
    const chargerId = decodeURIComponent(location.pathname.slice('/qr/'.length).split('/')[0] || '');
    return <QrLandingPage id={chargerId} />;
  }
  return <AuthProvider><DashboardApp /></AuthProvider>;
}

function QrLandingPage({ id }: { id: string }) {
  const [charger, setCharger] = useState<{ charger_id: string; status: string; power_kw: number; model: string; manufacturer?: string; serial_number?: string; roaming_available?: boolean; whatsapp_business_number?: string; connectors?: Array<{ connector_no: number; status?: string; connector_type?: string; max_power_kw?: number }> } | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [formOpen, setFormOpen] = useState(false);
  const [sent, setSent] = useState('');
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({ customer_name: '', customer_phone: '', customer_email: '', charger_serial_number: '', charger_type: '', charger_details: '', issue_category: '', issue_description: '', complaint_date: new Date().toISOString().slice(0, 10), repeat_issue: 'No', remarks: '', attachment_type: 'Upload From Device', attachment_link: '' });
  const [attachment, setAttachment] = useState<File | null>(null);
  useEffect(() => {
    let active = true;
    setLoading(true);
    void apiFetch<{ charger: typeof charger }>(`/public/chargers/${encodeURIComponent(id)}`)
      .then((result) => {
        if (active) {
          setCharger(result.charger);
          setForm((current) => ({ ...current, charger_serial_number: result.charger?.serial_number || '' }));
        }
      })
      .catch((cause) => { if (active) setError(cause instanceof Error ? cause.message : 'This charger could not be found.'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [id]);
  const update = (key: string, value: string) => setForm((current) => ({ ...current, [key]: value }));
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setSent('');
    try {
      const body = new FormData();
      Object.entries(form).forEach(([key, value]) => body.append(key, value));
      body.append('charger_id', id);
      if (attachment) body.append('attachment', attachment);
      const response = await fetch(`${apiBase}/public/complaints`, { method: 'POST', body });
      if (!response.ok) {
        const detail = await response.json().catch(() => ({}));
        throw new Error(detail.detail || 'Could not submit complaint.');
      }
      const result = (await response.json()) as { complaint_id: string };
      setSent(result.complaint_id);
      setFormOpen(false);
    } catch (cause) {
      setSent(`ERROR: ${cause instanceof Error ? cause.message : 'Could not submit complaint.'}`);
    } finally {
      setBusy(false);
    }
  };
  return (
    <main className="qr-page">
      <section className="qr-card">
        <div className="qr-brand"><BrandMark /><div><b>CHARGERSETU</b><span>EV CHARGING NETWORK</span></div></div>
        {loading ? <div className="qr-state">Loading charger details…</div> : error ? <div className="qr-state qr-error"><h1>Charger unavailable</h1><p>{error}</p></div> : charger ? (
          <>
            <div className="qr-status-line"><span className="qr-live-dot" /> {charger.status || 'Available'}</div>
            <h1>{charger.model || 'Electric Vehicle Charger'}</h1>
            <p className="qr-id">Charger ID: {charger.charger_id}</p>
            <div className="qr-details"><div><span>Power</span><b>{charger.power_kw || 0} kW</b></div><div><span>Manufacturer</span><b>{charger.manufacturer || 'ChargerSetu'}</b></div></div>
            <PaymentFlow chargerId={id} chargerName={charger.model || 'Electric Vehicle Charger'} whatsappNumber={charger.whatsapp_business_number || ''} roamingAvailable={Boolean(charger.roaming_available)} connectors={charger.connectors || []} />
            {sent && !sent.startsWith('ERROR:') ? <div className="qr-success"><b>Complaint submitted</b><strong>{sent}</strong></div> : sent.startsWith('ERROR:') && <div className="qr-form-error">{sent.slice(7)}</div>}
            <button className="qr-primary" onClick={() => setFormOpen(true)}>Report a problem</button>
            {formOpen && (
              <form className="qr-complaint-form" onSubmit={submit}>
                <div className="qr-form-heading"><h2>Submit complaint</h2><button type="button" className="qr-close" onClick={() => setFormOpen(false)}>×</button></div>
                <div className="qr-form-grid">
                  <label>Customer Name *<input required value={form.customer_name} onChange={(e) => update('customer_name', e.target.value)} /></label>
                  <label>Phone *<input required type="tel" value={form.customer_phone} onChange={(e) => update('customer_phone', e.target.value)} /></label>
                  <label>Email *<input required type="email" value={form.customer_email} onChange={(e) => update('customer_email', e.target.value)} /></label>
                  <label>Issue Category *<input required value={form.issue_category} onChange={(e) => update('issue_category', e.target.value)} /></label>
                  <label>Description *<textarea required rows={3} value={form.issue_description} onChange={(e) => update('issue_description', e.target.value)} /></label>
                  <label>Attachment<input type="file" onChange={(e) => setAttachment(e.target.files?.[0] || null)} /></label>
                </div>
                <button className="qr-primary" disabled={busy}>{busy ? 'Sending…' : 'Send complaint'}</button>
              </form>
            )}
          </>
        ) : null}
      </section>
    </main>
  );
}

function BrandMark() {
  return <div className="brand-mark"><img src="/chargersetu-logo.png" alt="ChargerSetu" /></div>;
}

function AssistantDrawer({ onClose }: { onClose: () => void }) {
  const [messages, setMessages] = useState<{ role: 'assistant' | 'user'; text: string }[]>([{ role: 'assistant', text: 'Ask about your chargers, stations, transactions, or revenue.' }]);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const send = async (text = input) => {
    if (!text.trim() || busy) return;
    const prompt = text.trim();
    setInput('');
    setMessages((m) => [...m, { role: 'user', text: prompt }]);
    setBusy(true);
    let answer = 'Unable to query live metrics.';
    try {
      const result = await apiFetch<{ answer: string }>('/ai/chat', { method: 'POST', body: JSON.stringify({ message: prompt }) });
      answer = result.answer;
    } catch {
      answer = 'Backend metrics unavailable.';
    }
    setMessages((m) => [...m, { role: 'assistant', text: answer }]);
    setBusy(false);
  };
  return (
    <>
      <div className="drawer-scrim" onClick={onClose} />
      <aside className="assistant-drawer">
        <header><div className="assistant-title"><span className="assistant-star">✦</span><div><b>AI Assistant</b><small>Live DB metrics</small></div></div><div className="assistant-head-actions"><button className="icon-button" onClick={() => setMessages([{ role: 'assistant', text: 'New chat started.' }])}><Plus size={16} /></button><button className="icon-button" onClick={onClose}><X size={17} /></button></div></header>
        <div className="assistant-messages">{messages.map((m, i) => <div key={i} className={`chat-message ${m.role}`}><span className="chat-avatar">{m.role === 'assistant' ? '✦' : 'CS'}</span><div>{m.text}</div></div>)}</div>
        <div className="assistant-suggestions">{['How many chargers are offline?', 'Show revenue', 'Total energy delivered'].map((s) => <button key={s} onClick={() => void send(s)}>{s}<ArrowRight size={12} /></button>)}</div>
        <form className="assistant-input" onSubmit={(e) => { e.preventDefault(); void send(); }}><textarea rows={2} placeholder="Ask your network..." value={input} onChange={(e) => setInput(e.target.value)} /><button className="button button-primary" disabled={!input.trim() || busy}><ArrowRight size={16} /></button></form>
      </aside>
    </>
  );
}
