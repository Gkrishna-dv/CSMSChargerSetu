import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Activity, AlertTriangle, BatteryCharging, Bolt, Building2, CircleDollarSign, Clock3, Gauge, Radio, Signal, Zap } from 'lucide-react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Badge, MetricCard, PageHeading, Panel, TableView } from '../../core/ui/controls';
import type { Row } from '../../data/types';
import NetworkMap from './NetworkMap';
import { apiFetch, dataMode } from '../../core/api/client';

type Summary = {
  liveCharging: number;
  interruptedSessions: number;
  uptime: number;
  utilization: number;
  avgDuration: number;
  energy: number;
  revenue: number;
  directRevenue: number;
  roamingRevenue: number;
  roamingSessions: number;
  sessions: number;
  stations: number;
  chargers: number;
  onlineChargers: number;
  offlineChargers: number;
  connectors: number;
  connectorBreakdown: Record<string, number>;
  openFaults: number;
  partners: number;
  ticketsTotal: number;
  ticketsOpen: number;
};

const emptySummary: Summary = {
  liveCharging: 0, interruptedSessions: 0, uptime: 0, utilization: 0, avgDuration: 0,
  energy: 0, revenue: 0, directRevenue: 0, roamingRevenue: 0, roamingSessions: 0,
  sessions: 0, stations: 0, chargers: 0, onlineChargers: 0, offlineChargers: 0,
  connectors: 0, connectorBreakdown: {}, openFaults: 0, partners: 0, ticketsTotal: 0, ticketsOpen: 0,
};

export default function AnalyticsPage({
  partnerCount = 0,
  stations = [],
  chargers = [],
  liveTick = 0,
}: {
  partnerCount?: number;
  stations?: Row[];
  chargers?: Row[];
  liveTick?: number;
}) {
  const navigate = useNavigate();
  const [full, setFull] = useState(false);
  const [topTab, setTopTab] = useState<'Revenue' | 'Energy' | 'Sessions'>('Energy');
  const [summary, setSummary] = useState<Summary>(emptySummary);
  const [breakdownRev, setBreakdownRev] = useState<Record<string, any> | null>(null);
  const [topStations, setTopStations] = useState<Row[]>([]);
  const [recentSessions, setRecentSessions] = useState<Row[]>([]);

  const load = useCallback(async () => {
    if (dataMode === 'mock') return;
    try {
      const [sum, rev, top, ses] = await Promise.all([
        apiFetch<Summary>('/analytics/summary'),
        apiFetch<Record<string, any>>('/analytics/revenue-breakdown').catch(() => null),
        apiFetch<Row[]>('/analytics/top-stations').catch(() => []),
        apiFetch<Row[]>('/sessions?limit=5').catch(() => []),
      ]);
      setSummary({ ...emptySummary, ...sum });
      setBreakdownRev(rev);
      setTopStations(top);
      setRecentSessions(ses);
    } catch {
      // leave previous values visible
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load, liveTick]);

  const rupees = (value: number) => `₹${Number(value || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const hour = new Date().getHours();
  const greeting = hour >= 5 && hour < 12 ? 'Good Morning' : hour < 17 ? 'Good Afternoon' : hour < 21 ? 'Good Evening' : 'Good Night';
  const clickTo = (path: string) => () => navigate(path);

  const breakdown = summary.connectorBreakdown || {};
  const availableConn = Number(breakdown.Available || 0);
  const chargingConn = Number(breakdown.Charging || 0);
  const preparingConn = Number(breakdown.Preparing || 0) + Number(breakdown.Finishing || 0);
  const faultedConn = Number(breakdown.Faulted || 0);
  const offlineConn = Number(breakdown.Offline || 0) + Number(breakdown.Unavailable || 0);

  const chartKey = topTab === 'Revenue' ? 'revenue' : topTab === 'Sessions' ? 'sessions' : 'energy';

  return (
    <div className="page-stack analytics-page">
      <PageHeading
        eyebrow="NETWORK OVERVIEW"
        title={`${greeting}, ChargerSetu Operations`}
        subtitle="Real-time CSMS monitoring, connector availability, and OCPP 1.6J session metrics."
      />

      {summary.openFaults > 0 && (
        <div className="panel" style={{ padding: '12px 16px', borderColor: 'rgba(239,68,68,0.45)', background: 'rgba(239,68,68,0.08)', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '12px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <AlertTriangle size={18} color="#ef4444" />
            <span>
              <b>{summary.openFaults} active charger fault{summary.openFaults === 1 ? '' : 's'}</b> reported over OCPP.
            </span>
          </div>
          <button className="button button-quiet" onClick={() => navigate('/chargers')}>
            Inspect chargers →
          </button>
        </div>
      )}

      <div className="kpi-groups">
        <div className="kpi-row kpi-row-first">
          <div className="kpi-group">
            <div className="group-label"><span className="group-dot live-dot" />LIVE NOW</div>
            <div className="kpi-grid two">
              <MetricCard label="LIVE CHARGING" value={String(summary.liveCharging)} meta={`${summary.interruptedSessions} interrupted`} icon={<Zap size={16} />} onClick={clickTo('/upi/sessions')} />
              <MetricCard label="UPTIME" value={`${summary.uptime}%`} meta={`${summary.onlineChargers}/${summary.chargers} online`} icon={<Activity size={16} />} tone="blue" onClick={clickTo('/chargers')} />
            </div>
          </div>
          <div className="kpi-group">
            <div className="group-label"><span className="group-dot violet" />PERFORMANCE</div>
            <div className="kpi-grid three">
              <MetricCard label="UTILIZATION" value={`${summary.utilization}%`} meta={`${chargingConn}/${summary.connectors} charging`} icon={<Gauge size={16} />} tone="violet" />
              <MetricCard label="AVG DURATION" value={`${summary.avgDuration} min`} meta="Completed sessions" icon={<Clock3 size={16} />} tone="amber" />
              <MetricCard label="ENERGY" value={`${summary.energy.toFixed(2)} kWh`} meta="All time" icon={<Bolt size={16} />} tone="blue" />
            </div>
          </div>
        </div>
        <div className="kpi-row kpi-row-second">
          <div className="kpi-group">
            <div className="group-label"><span className="group-dot amber" />BUSINESS</div>
            <div className="kpi-grid two">
              <MetricCard label="REVENUE" value={rupees(summary.revenue)} meta={`Direct ${rupees(summary.directRevenue)} · Roaming ${rupees(summary.roamingRevenue)}`} icon={<CircleDollarSign size={16} />} tone="mint" onClick={clickTo('/upi/sessions')} />
              <MetricCard label="SESSIONS" value={String(summary.sessions)} meta={`${summary.roamingSessions} roaming sessions`} icon={<Radio size={16} />} tone="amber" onClick={clickTo('/upi/sessions')} />
            </div>
          </div>
          <div className="kpi-group">
            <div className="group-label"><span className="group-dot blue" />NETWORK</div>
            <div className="kpi-grid three">
              <MetricCard label="STATIONS" value={String(summary.stations)} meta="Sites registered" icon={<Building2 size={16} />} tone="blue" onClick={clickTo('/stations')} />
              <MetricCard label="CHARGERS" value={String(summary.chargers)} meta={`${summary.openFaults} open faults`} icon={<BatteryCharging size={16} />} tone="mint" onClick={clickTo('/chargers')} />
              <MetricCard label="PARTNERS / CUSTOMERS" value={`${summary.partners || partnerCount} / ${breakdownRev?.customers_count ?? 0}`} meta={`Settlements ${rupees(Number(breakdownRev?.settlements_total_inr || 0))}`} icon={<Signal size={16} />} tone="violet" onClick={clickTo('/business/settlements')} />
            </div>
          </div>
        </div>
      </div>

      <div className="analytics-main-grid">
        <Panel title="Network map" subtitle="Live charger and station positions across the network." className={`map-panel ${full ? 'map-expanded' : ''}`}>
          <NetworkMap full={full} onToggleFull={() => setFull((v) => !v)} stations={stations} chargers={chargers} />
        </Panel>
        <div className="analytics-right-stack">
          <Panel title="Top stations" subtitle={`Ranked by ${topTab.toLowerCase()}`}>
            <div className="tab-strip">
              {(['Energy', 'Revenue', 'Sessions'] as const).map((tab) => (
                <button key={tab} className={topTab === tab ? 'active' : ''} onClick={() => setTopTab(tab)}>
                  {tab}
                </button>
              ))}
            </div>
            {topStations.length === 0 ? (
              <div className="chart-area chart-tall"><div className="muted-empty">Station performance charts populate once charging sessions are recorded.</div></div>
            ) : (
              <div className="chart-area chart-tall" style={{ minHeight: '220px' }}>
                <ResponsiveContainer width="100%" height={220}>
                  <BarChart data={topStations.slice(0, 6)}>
                    <CartesianGrid stroke="var(--border)" strokeDasharray="3 5" vertical={false} />
                    <XAxis dataKey="name" tick={{ fill: 'var(--muted)', fontSize: 11 }} />
                    <YAxis tick={{ fill: 'var(--muted)', fontSize: 11 }} />
                    <Tooltip contentStyle={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8 }} />
                    <Bar dataKey={chartKey} fill="#34d399" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </Panel>

          <Panel title="Connector availability" subtitle="Live status across all registered connectors">
            <div className="donut-wrap">
              <div className="donut-center">
                <strong>{summary.connectors}</strong>
                <span>CONNECTORS</span>
              </div>
              <div className="donut-legend">
                <div><i className="legend-green" /><span>Available</span><b>{availableConn}</b></div>
                <div><i style={{ background: '#3b82f6' }} /><span>Charging</span><b>{chargingConn}</b></div>
                <div><i style={{ background: '#eab308' }} /><span>Preparing</span><b>{preparingConn}</b></div>
                <div><i className="legend-red" /><span>Faulted</span><b>{faultedConn}</b></div>
                <div><i style={{ background: '#64748b' }} /><span>Offline</span><b>{offlineConn}</b></div>
              </div>
            </div>
          </Panel>
        </div>
      </div>

      <Panel
        title="Recent transactions"
        subtitle="Latest charging sessions recorded from OCPP chargers"
        action={<button className="text-link" onClick={() => navigate('/upi/sessions')}>View all →</button>}
      >
        <TableView
          columns={[
            { key: 'transaction_id', label: 'TRANSACTION ID' },
            { key: 'started_at', label: 'STARTED', render: (v) => String(v || '').replace('T', ' ').slice(0, 19) },
            { key: 'charger_id', label: 'CHARGER' },
            { key: 'connector_no', label: 'CONN' },
            { key: 'id_tag', label: 'ID TAG' },
            { key: 'energy_kwh', label: 'ENERGY', render: (v) => `${Number(v || 0).toFixed(3)} kWh` },
            { key: 'amount_inr', label: 'AMOUNT', align: 'right', render: (v) => rupees(Number(v || 0)) },
            {
              key: 'status',
              label: 'STATUS',
              render: (v) => {
                const s = String(v || '');
                return <Badge tone={s === 'Completed' ? 'green' : s === 'Charging' ? 'blue' : s === 'Interrupted' ? 'red' : 'amber'}>{s}</Badge>;
              },
            },
          ]}
          rows={recentSessions}
          pageSize={5}
          empty="No transactions yet."
        />
      </Panel>
    </div>
  );
}
