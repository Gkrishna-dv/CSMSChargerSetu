import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  Calendar,
  CheckCircle2,
  Download,
  Gauge,
  IndianRupee,
  ReceiptText,
  Wallet,
  Zap,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { apiFetch, dataMode } from '../../core/api/client';
import type { Row } from '../../data/types';

type PeriodCode = '7d' | '30d' | '90d' | 'this_month' | 'last_month' | '6m' | 'custom';
type Granularity = 'day' | 'week' | 'month';
type ChartMetric = 'revenue' | 'energy' | 'sessions';

type ReportData = {
  period: { code: string; granularity: string; start_date: string; end_date: string };
  kpis: {
    energy_kwh: number;
    energy_delta_pct: number | null;
    revenue_inr: number;
    revenue_delta_pct: number | null;
    net_revenue_inr: number;
    net_revenue_delta_pct: number | null;
    sessions: number;
    sessions_delta_pct: number | null;
    utilisation_pct: number;
    utilisation_delta_pct: number | null;
    uptime_pct: number;
  };
  sources: string[];
  series: Array<{
    key: string;
    label: string;
    revenue: Record<string, number>;
    energy: Record<string, number>;
    sessions: Record<string, number>;
  }>;
  by_source: Array<{
    source: string;
    sessions: number;
    energy_kwh: number;
    gross_inr: number;
    fees_and_tax_inr: number;
    net_inr: number;
    share_of_energy_pct: number;
  }>;
  stations: Array<{
    station_id: number;
    station_name: string;
    sessions: number;
    energy_kwh: number;
    gross_inr: number;
    net_inr: number;
    utilisation_pct: number;
    uptime_pct: number;
    not_started: number;
    free_energy_kwh: number;
  }>;
  session_outcomes: {
    completed: number;
    of_which_roaming: number;
    not_started: number;
    charger_no_response: number;
    charger_rejected: number;
    how_ended: Array<{ label: string; count: number }>;
  };
  energy_matching: {
    delivered_meter_kwh: number;
    outside_any_session_kwh: number;
    in_recorded_sessions_kwh: number;
    free_energy_kwh: number;
    free_energy_inr: number;
    paid_for_kwh: number;
    electricity_cost_inr: number;
    electricity_rate_per_kwh: number;
    net_revenue_after_electricity_inr: number;
    net_after_electricity_per_kwh: number;
  };
};

const EMPTY_REPORT: ReportData = {
  period: { code: '30d', granularity: 'day', start_date: '', end_date: '' },
  kpis: {
    energy_kwh: 0,
    energy_delta_pct: 0,
    revenue_inr: 0,
    revenue_delta_pct: 0,
    net_revenue_inr: 0,
    net_revenue_delta_pct: 0,
    sessions: 0,
    sessions_delta_pct: 0,
    utilisation_pct: 0,
    utilisation_delta_pct: 0,
    uptime_pct: 0,
  },
  sources: [],
  series: [],
  by_source: [],
  stations: [],
  session_outcomes: {
    completed: 0,
    of_which_roaming: 0,
    not_started: 0,
    charger_no_response: 0,
    charger_rejected: 0,
    how_ended: [
      { label: 'Stopped by EV user', count: 0 },
      { label: 'Charging completed', count: 0 },
      { label: 'EV disconnected', count: 0 },
      { label: 'Other', count: 0 },
      { label: 'Emergency stop', count: 0 },
    ],
  },
  energy_matching: {
    delivered_meter_kwh: 0,
    outside_any_session_kwh: 0,
    in_recorded_sessions_kwh: 0,
    free_energy_kwh: 0,
    free_energy_inr: 0,
    paid_for_kwh: 0,
    electricity_cost_inr: 0,
    electricity_rate_per_kwh: 10,
    net_revenue_after_electricity_inr: 0,
    net_after_electricity_per_kwh: 0,
  },
};

const SOURCE_PALETTE = ['#2589ff', '#ef5350', '#9b72f2', '#f59e0b', '#10b981', '#06b6d4', '#ec4899'];

function colorForSource(source: string, index: number): string {
  const key = source.toLowerCase();
  if (key === 'wallet' || key === 'upi' || key === 'direct') return '#2589ff';
  if (key.includes('pulse')) return '#ef5350';
  if (key.includes('ionage')) return '#9b72f2';
  if (key === 'rfid') return '#f59e0b';
  return SOURCE_PALETTE[index % SOURCE_PALETTE.length];
}

const fmtInr = (val: number, decimals = 2) =>
  `₹${Number(val || 0).toLocaleString('en-IN', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })}`;

const fmtNum = (val: number, decimals = 1) =>
  Number(val || 0).toLocaleString('en-IN', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });

const PERIOD_OPTIONS: Array<{ code: PeriodCode; label: string }> = [
  { code: '7d', label: '7D' },
  { code: '30d', label: '30D' },
  { code: '90d', label: '90D' },
  { code: 'this_month', label: 'This month' },
  { code: 'last_month', label: 'Last month' },
  { code: '6m', label: '6M' },
  { code: 'custom', label: 'Custom' },
];

export default function AnalyticsReportPage({
  stations = [],
  chargers = [],
  liveTick = 0,
}: {
  stations?: Row[];
  chargers?: Row[];
  liveTick?: number;
}) {
  const [stationId, setStationId] = useState<string>('');
  const [chargerId, setChargerId] = useState<string>('');
  const [period, setPeriod] = useState<PeriodCode>('30d');
  const [customStart, setCustomStart] = useState<string>(() => {
    const d = new Date();
    d.setDate(d.getDate() - 29);
    return d.toISOString().slice(0, 10);
  });
  const [customEnd, setCustomEnd] = useState<string>(() => new Date().toISOString().slice(0, 10));
  const [granularity, setGranularity] = useState<Granularity>('day');
  const [chartMetric, setChartMetric] = useState<ChartMetric>('revenue');
  const [report, setReport] = useState<ReportData>(EMPTY_REPORT);
  const [loading, setLoading] = useState(false);

  // Sorting states
  const [srcSort, setSrcSort] = useState<{ key: string; dir: 'asc' | 'desc' }>({ key: 'energy_kwh', dir: 'desc' });
  const [stSort, setStSort] = useState<{ key: string; dir: 'asc' | 'desc' }>({ key: 'energy_kwh', dir: 'desc' });
  const [stPage, setStPage] = useState(1);
  const [stPageSize, setStPageSize] = useState(20);

  const visibleChargers = useMemo(() => {
    if (!stationId) return chargers;
    return chargers.filter((c) => String(c.station_id ?? '') === stationId);
  }, [chargers, stationId]);

  useEffect(() => {
    if (chargerId && !visibleChargers.some((c) => String(c.charger_id) === chargerId)) {
      setChargerId('');
    }
  }, [visibleChargers, chargerId]);

  const loadReport = useCallback(async () => {
    if (dataMode === 'mock') return;
    setLoading(true);
    try {
      const qs = new URLSearchParams({ period, granularity });
      if (stationId) qs.set('station_id', stationId);
      if (chargerId) qs.set('charger_id', chargerId);
      if (period === 'custom') {
        if (customStart) qs.set('start_date', customStart);
        if (customEnd) qs.set('end_date', customEnd);
      }
      const res = await apiFetch<ReportData>(`/analytics/report?${qs.toString()}`);
      setReport(res);
    } catch {
      // keep previous state on transient failure
    } finally {
      setLoading(false);
    }
  }, [period, granularity, stationId, chargerId, customStart, customEnd]);

  useEffect(() => {
    void loadReport();
  }, [loadReport, liveTick]);

  // Chart series flattened for Recharts stacked bars
  const chartData = useMemo(() => {
    return report.series.map((row) => {
      const flat: Record<string, string | number> = { label: row.label, key: row.key };
      const bucket = row[chartMetric] || {};
      report.sources.forEach((src) => {
        flat[src] = Number(bucket[src] || 0);
      });
      return flat;
    });
  }, [report.series, report.sources, chartMetric]);

  const sortedSources = useMemo(() => {
    const arr = [...report.by_source];
    arr.sort((a, b) => {
      const av = (a as Record<string, string | number>)[srcSort.key];
      const bv = (b as Record<string, string | number>)[srcSort.key];
      const cmp = typeof av === 'string' ? av.localeCompare(String(bv)) : Number(av) - Number(bv);
      return srcSort.dir === 'asc' ? cmp : -cmp;
    });
    return arr;
  }, [report.by_source, srcSort]);

  const sortedStations = useMemo(() => {
    const arr = [...report.stations];
    arr.sort((a, b) => {
      const av = (a as Record<string, string | number>)[stSort.key];
      const bv = (b as Record<string, string | number>)[stSort.key];
      const cmp = typeof av === 'string' ? av.localeCompare(String(bv)) : Number(av) - Number(bv);
      return stSort.dir === 'asc' ? cmp : -cmp;
    });
    return arr;
  }, [report.stations, stSort]);

  const totalStationPages = Math.max(1, Math.ceil(sortedStations.length / stPageSize));
  const pagedStations = useMemo(() => {
    const start = (stPage - 1) * stPageSize;
    return sortedStations.slice(start, start + stPageSize);
  }, [sortedStations, stPage, stPageSize]);

  useEffect(() => {
    if (stPage > totalStationPages) setStPage(1);
  }, [stPage, totalStationPages]);

  const toggleSort = (
    setter: React.Dispatch<React.SetStateAction<{ key: string; dir: 'asc' | 'desc' }>>,
    key: string
  ) => {
    setter((cur) => (cur.key === key ? { key, dir: cur.dir === 'desc' ? 'asc' : 'desc' } : { key, dir: 'desc' }));
  };

  const exportStationsCsv = () => {
    const headers = ['Station', 'Sessions', 'Energy (kWh)', 'Gross (INR)', 'Net (INR)', 'Utilisation (%)', 'Uptime (%)', 'Not started', 'Free energy (kWh)'];
    const lines = [
      headers.join(','),
      ...sortedStations.map((r) =>
        [
          `"${String(r.station_name).replace(/"/g, '""')}"`,
          r.sessions,
          r.energy_kwh,
          r.gross_inr,
          r.net_inr,
          r.utilisation_pct,
          r.uptime_pct,
          r.not_started,
          r.free_energy_kwh,
        ].join(',')
      ),
    ];
    const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `chargersetu-stations-${report.period.start_date || 'report'}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const downloadExcel = () => {
    const esc = (v: string | number) => String(v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    const html = `
      <html xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:x="urn:schemas-microsoft-com:office:excel">
      <head><meta charset="utf-8" /></head>
      <body>
        <h2>ChargerSetu Analytics (${esc(report.period.start_date)} to ${esc(report.period.end_date)})</h2>
        <h3>KPI Summary</h3>
        <table border="1">
          <tr><th>Energy (kWh)</th><th>Revenue (INR)</th><th>Net Revenue (INR)</th><th>Sessions</th><th>Utilisation (%)</th><th>Uptime (%)</th></tr>
          <tr><td>${report.kpis.energy_kwh}</td><td>${report.kpis.revenue_inr}</td><td>${report.kpis.net_revenue_inr}</td><td>${report.kpis.sessions}</td><td>${report.kpis.utilisation_pct}</td><td>${report.kpis.uptime_pct}</td></tr>
        </table>
        <h3>By Source</h3>
        <table border="1">
          <tr><th>Source</th><th>Sessions</th><th>Energy (kWh)</th><th>Gross (INR)</th><th>Fees &amp; Tax (INR)</th><th>Net (INR)</th><th>Share of Energy (%)</th></tr>
          ${sortedSources.map((s) => `<tr><td>${esc(s.source)}</td><td>${s.sessions}</td><td>${s.energy_kwh}</td><td>${s.gross_inr}</td><td>${s.fees_and_tax_inr}</td><td>${s.net_inr}</td><td>${s.share_of_energy_pct}</td></tr>`).join('')}
        </table>
        <h3>Stations</h3>
        <table border="1">
          <tr><th>Station</th><th>Sessions</th><th>Energy (kWh)</th><th>Gross (INR)</th><th>Net (INR)</th><th>Utilisation (%)</th><th>Uptime (%)</th><th>Not Started</th><th>Free Energy (kWh)</th></tr>
          ${sortedStations.map((s) => `<tr><td>${esc(s.station_name)}</td><td>${s.sessions}</td><td>${s.energy_kwh}</td><td>${s.gross_inr}</td><td>${s.net_inr}</td><td>${s.utilisation_pct}</td><td>${s.uptime_pct}</td><td>${s.not_started}</td><td>${s.free_energy_kwh}</td></tr>`).join('')}
        </table>
      </body></html>
    `;
    const blob = new Blob([html], { type: 'application/vnd.ms-excel;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `chargersetu-analytics-${report.period.start_date || 'report'}.xls`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const renderDelta = (delta: number | null) => {
    if (delta === null) {
      return <span style={{ color: '#22c55e', fontSize: '12px', display: 'inline-flex', alignItems: 'center', gap: '3px' }}><ArrowUp size={12} /> New <span style={{ color: 'var(--muted)' }}>vs prev period</span></span>;
    }
    const positive = delta >= 0;
    const color = delta === 0 ? 'var(--muted)' : positive ? '#22c55e' : '#ef4444';
    return (
      <span style={{ color, fontSize: '12px', display: 'inline-flex', alignItems: 'center', gap: '3px' }}>
        {delta !== 0 && (positive ? <ArrowUp size={12} /> : <ArrowDown size={12} />)}
        <b>{positive && delta > 0 ? `+${delta}%` : `${delta}%`}</b>
        <span style={{ color: 'var(--muted)' }}>vs prev period</span>
      </span>
    );
  };

  const chartTitle =
    chartMetric === 'revenue' ? 'Revenue by source' : chartMetric === 'energy' ? 'Energy by source' : 'Sessions by source';

  const k = report.kpis;
  const out = report.session_outcomes;
  const em = report.energy_matching;

  const pillGroupStyle: React.CSSProperties = {
    display: 'inline-flex',
    alignItems: 'center',
    background: 'var(--surface-2, rgba(255,255,255,0.04))',
    border: '1px solid var(--border)',
    borderRadius: '8px',
    padding: '2px',
    gap: '2px',
  };

  const segBtn = (active: boolean): React.CSSProperties => ({
    border: 'none',
    background: active ? '#499d73' : 'transparent',
    color: active ? '#ffffff' : 'var(--text)',
    fontWeight: active ? 600 : 500,
    fontSize: '12px',
    padding: '6px 10px',
    borderRadius: '6px',
    cursor: 'pointer',
    display: 'inline-flex',
    alignItems: 'center',
    gap: '4px',
    whiteSpace: 'nowrap',
  });

  const selectStyle: React.CSSProperties = {
    background: 'var(--surface, #111827)',
    color: 'var(--text)',
    border: '1px solid var(--border)',
    borderRadius: '8px',
    padding: '7px 12px',
    fontSize: '13px',
    minWidth: '170px',
  };

  return (
    <div className="page-stack" style={{ gap: '18px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
        <h1 style={{ margin: 0, fontSize: '20px', fontWeight: 700 }}>Analytics</h1>
        {loading && <span style={{ fontSize: '12px', color: 'var(--muted)' }}>Refreshing metrics…</span>}
      </div>

      {/* Filters & Controls Bar */}
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: '12px' }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '10px' }}>
          <select aria-label="Filter by station" style={selectStyle} value={stationId} onChange={(e) => { setStationId(e.target.value); setStPage(1); }}>
            <option value="">All stations</option>
            {stations.map((s) => (
              <option key={String(s.id)} value={String(s.id)}>{String(s.name)}</option>
            ))}
          </select>
          <select aria-label="Filter by charger" style={selectStyle} value={chargerId} onChange={(e) => setChargerId(e.target.value)}>
            <option value="">All chargers</option>
            {visibleChargers.map((c) => (
              <option key={String(c.charger_id)} value={String(c.charger_id)}>{String(c.charger_id)}</option>
            ))}
          </select>
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '10px' }}>
          <div style={pillGroupStyle}>
            {PERIOD_OPTIONS.map((opt) => (
              <button key={opt.code} type="button" style={segBtn(period === opt.code)} onClick={() => setPeriod(opt.code)}>
                {opt.code === 'custom' && <Calendar size={12} />}
                {opt.label}
              </button>
            ))}
          </div>

          <div style={pillGroupStyle}>
            {(['day', 'week', 'month'] as Granularity[]).map((g) => (
              <button key={g} type="button" style={segBtn(granularity === g)} onClick={() => setGranularity(g)}>
                {g[0].toUpperCase() + g.slice(1)}
              </button>
            ))}
          </div>

          <button
            type="button"
            className="button button-quiet"
            onClick={downloadExcel}
            style={{ border: '1px solid var(--border)', padding: '7px 14px', fontSize: '13px', fontWeight: 600 }}
          >
            <Download size={14} /> Download Excel
          </button>
        </div>
      </div>

      {period === 'custom' && (
        <div className="panel" style={{ padding: '10px 14px', display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '12px' }}>
          <label style={{ fontSize: '12px', color: 'var(--muted)', display: 'flex', alignItems: 'center', gap: '6px' }}>
            From
            <input type="date" value={customStart} onChange={(e) => setCustomStart(e.target.value)} style={{ ...selectStyle, minWidth: '140px', padding: '5px 8px' }} />
          </label>
          <label style={{ fontSize: '12px', color: 'var(--muted)', display: 'flex', alignItems: 'center', gap: '6px' }}>
            To
            <input type="date" value={customEnd} onChange={(e) => setCustomEnd(e.target.value)} style={{ ...selectStyle, minWidth: '140px', padding: '5px 8px' }} />
          </label>
        </div>
      )}

      {/* 6 KPI Cards Row */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(185px, 1fr))', gap: '12px' }}>
        {[
          {
            label: 'ENERGY',
            value: `${fmtNum(k.energy_kwh, k.energy_kwh >= 100 ? 0 : 1)} kWh`,
            delta: renderDelta(k.energy_delta_pct),
            icon: <Zap size={17} color="#22c55e" />,
            bg: 'rgba(34,197,94,0.14)',
          },
          {
            label: 'REVENUE',
            value: fmtInr(k.revenue_inr, 0),
            delta: renderDelta(k.revenue_delta_pct),
            icon: <IndianRupee size={17} color="#38bdf8" />,
            bg: 'rgba(56,189,248,0.14)',
          },
          {
            label: 'NET REVENUE',
            value: fmtInr(k.net_revenue_inr, 0),
            delta: renderDelta(k.net_revenue_delta_pct),
            icon: <Wallet size={17} color="#a78bfa" />,
            bg: 'rgba(167,139,250,0.14)',
          },
          {
            label: 'SESSIONS',
            value: k.sessions.toLocaleString('en-IN'),
            delta: renderDelta(k.sessions_delta_pct),
            icon: <ReceiptText size={17} color="#fbbf24" />,
            bg: 'rgba(251,191,36,0.14)',
          },
          {
            label: 'UTILISATION',
            value: `${k.utilisation_pct.toFixed(1)}%`,
            delta: renderDelta(k.utilisation_delta_pct),
            icon: <Gauge size={17} color="#94a3b8" />,
            bg: 'rgba(148,163,184,0.16)',
          },
          {
            label: 'UPTIME',
            value: `${k.uptime_pct.toFixed(1)}%`,
            delta: null,
            icon: <CheckCircle2 size={17} color="#22c55e" />,
            bg: 'rgba(34,197,94,0.14)',
          },
        ].map((card) => (
          <div
            key={card.label}
            className="panel"
            style={{ padding: '14px 16px', display: 'flex', alignItems: 'flex-start', gap: '12px' }}
          >
            <div style={{ width: '36px', height: '36px', borderRadius: '50%', background: card.bg, display: 'grid', placeItems: 'center', flexShrink: 0 }}>
              {card.icon}
            </div>
            <div style={{ minWidth: 0 }}>
              <div style={{ fontSize: '11px', letterSpacing: '0.06em', color: 'var(--muted)', fontWeight: 600 }}>{card.label}</div>
              <div style={{ fontSize: '20px', fontWeight: 700, marginTop: '2px', lineHeight: 1.2 }}>{card.value}</div>
              {card.delta && <div style={{ marginTop: '4px' }}>{card.delta}</div>}
            </div>
          </div>
        ))}
      </div>

      {/* Stacked Bar Chart Card */}
      <section className="panel" style={{ padding: '18px 20px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px', marginBottom: '16px' }}>
          <h2 style={{ margin: 0, fontSize: '15px', fontWeight: 600 }}>{chartTitle}</h2>
          <div style={pillGroupStyle}>
            {(['revenue', 'energy', 'sessions'] as ChartMetric[]).map((m) => (
              <button key={m} type="button" style={segBtn(chartMetric === m)} onClick={() => setChartMetric(m)}>
                {m[0].toUpperCase() + m.slice(1)}
              </button>
            ))}
          </div>
        </div>

        <div style={{ width: '100%', height: '270px' }}>
          {chartData.length === 0 || report.sources.length === 0 ? (
            <div style={{ height: '100%', display: 'grid', placeItems: 'center', color: 'var(--muted)', fontSize: '13px' }}>
              No charging session data recorded for the selected period and filters.
            </div>
          ) : (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData} margin={{ top: 8, right: 12, left: 6, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.14)" vertical={false} />
                <XAxis dataKey="label" tick={{ fill: '#94a3b8', fontSize: 11 }} axisLine={false} tickLine={false} />
                <YAxis
                  tick={{ fill: '#94a3b8', fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={(v) =>
                    chartMetric === 'revenue' ? `₹${Number(v).toLocaleString('en-IN')}` : String(v)
                  }
                />
                <Tooltip
                  cursor={{ fill: 'rgba(148,163,184,0.08)' }}
                  contentStyle={{
                    background: '#0f172a',
                    border: '1px solid rgba(148,163,184,0.25)',
                    borderRadius: '8px',
                    fontSize: '12px',
                    color: '#f8fafc',
                  }}
                  formatter={(value: unknown, name: unknown) => {
                    const num = Number(value || 0);
                    const formatted =
                      chartMetric === 'revenue'
                        ? fmtInr(num)
                        : chartMetric === 'energy'
                        ? `${fmtNum(num, 2)} kWh`
                        : `${num} sessions`;
                    return [formatted, String(name)];
                  }}
                />
                {report.sources.map((src, idx) => (
                  <Bar
                    key={src}
                    dataKey={src}
                    stackId="source"
                    fill={colorForSource(src, idx)}
                    radius={idx === report.sources.length - 1 ? [3, 3, 0, 0] : [0, 0, 0, 0]}
                    maxBarSize={24}
                  />
                ))}
              </BarChart>
            </ResponsiveContainer>
          )}
        </div>

        {report.sources.length > 0 && (
          <div style={{ display: 'flex', justifyContent: 'center', flexWrap: 'wrap', gap: '16px', marginTop: '12px', fontSize: '12px', color: 'var(--muted)' }}>
            {report.sources.map((src, idx) => (
              <span key={src} style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
                <i style={{ width: '9px', height: '9px', borderRadius: '2px', background: colorForSource(src, idx), display: 'inline-block' }} />
                {src}
              </span>
            ))}
          </div>
        )}
      </section>

      {/* By source Table */}
      <div>
        <h3 style={{ margin: '0 0 10px 2px', fontSize: '15px', fontWeight: 600 }}>By source</h3>
        <section className="panel" style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border)', color: 'var(--muted)', fontSize: '12px' }}>
                {[
                  { key: 'source', label: 'Source', align: 'left' },
                  { key: 'sessions', label: 'Sessions', align: 'right' },
                  { key: 'energy_kwh', label: 'Energy', align: 'right' },
                  { key: 'gross_inr', label: 'Gross', align: 'right' },
                  { key: 'fees_and_tax_inr', label: 'Fees and tax', align: 'right' },
                  { key: 'net_inr', label: 'Net', align: 'right' },
                  { key: 'share_of_energy_pct', label: 'Share of energy', align: 'right' },
                ].map((col) => (
                  <th
                    key={col.key}
                    onClick={() => toggleSort(setSrcSort, col.key)}
                    style={{ textAlign: col.align as 'left' | 'right', padding: '12px 16px', cursor: 'pointer', userSelect: 'none', whiteSpace: 'nowrap' }}
                  >
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
                      {col.label}
                      <ArrowUpDown size={11} style={{ opacity: srcSort.key === col.key ? 1 : 0.4 }} />
                    </span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {sortedSources.length === 0 ? (
                <tr>
                  <td colSpan={7} style={{ padding: '22px', textAlign: 'center', color: 'var(--muted)' }}>
                    No source breakdown available for this period.
                  </td>
                </tr>
              ) : (
                sortedSources.map((row, idx) => (
                  <tr key={row.source} style={{ borderBottom: '1px solid var(--border)' }}>
                    <td style={{ padding: '13px 16px', fontWeight: 500 }}>
                      <span style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}>
                        <i style={{ width: '9px', height: '9px', borderRadius: '2px', background: colorForSource(row.source, idx), display: 'inline-block' }} />
                        {row.source}
                      </span>
                    </td>
                    <td style={{ padding: '13px 16px', textAlign: 'right' }}>{row.sessions.toLocaleString('en-IN')}</td>
                    <td style={{ padding: '13px 16px', textAlign: 'right' }}>{fmtNum(row.energy_kwh, row.energy_kwh === 0 ? 2 : 1)} kWh</td>
                    <td style={{ padding: '13px 16px', textAlign: 'right' }}>{fmtInr(row.gross_inr)}</td>
                    <td style={{ padding: '13px 16px', textAlign: 'right' }}>{fmtInr(row.fees_and_tax_inr)}</td>
                    <td style={{ padding: '13px 16px', textAlign: 'right' }}>{fmtInr(row.net_inr)}</td>
                    <td style={{ padding: '13px 16px', textAlign: 'right' }}>{row.share_of_energy_pct.toFixed(1)}%</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </section>
      </div>

      {/* Stations Table */}
      <div>
        <h3 style={{ margin: '0 0 10px 2px', fontSize: '15px', fontWeight: 600 }}>Stations</h3>
        <section className="panel" style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border)', color: 'var(--muted)', fontSize: '12px' }}>
                {[
                  { key: 'station_name', label: 'Station', align: 'left' },
                  { key: 'sessions', label: 'Sessions', align: 'right' },
                  { key: 'energy_kwh', label: 'Energy', align: 'right' },
                  { key: 'gross_inr', label: 'Gross', align: 'right' },
                  { key: 'net_inr', label: 'Net', align: 'right' },
                  { key: 'utilisation_pct', label: 'Utilisation', align: 'right' },
                  { key: 'uptime_pct', label: 'Uptime', align: 'right' },
                  { key: 'not_started', label: 'Not started', align: 'right' },
                  { key: 'free_energy_kwh', label: 'Free energy', align: 'right' },
                ].map((col) => (
                  <th
                    key={col.key}
                    onClick={() => toggleSort(setStSort, col.key)}
                    style={{ textAlign: col.align as 'left' | 'right', padding: '12px 16px', cursor: 'pointer', userSelect: 'none', whiteSpace: 'nowrap' }}
                  >
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
                      {col.label}
                      <ArrowUpDown size={11} style={{ opacity: stSort.key === col.key ? 1 : 0.4 }} />
                    </span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {pagedStations.length === 0 ? (
                <tr>
                  <td colSpan={9} style={{ padding: '22px', textAlign: 'center', color: 'var(--muted)' }}>
                    No stations registered yet.
                  </td>
                </tr>
              ) : (
                pagedStations.map((st) => (
                  <tr key={st.station_id} style={{ borderBottom: '1px solid var(--border)' }}>
                    <td style={{ padding: '13px 16px', fontWeight: 500 }}>{st.station_name}</td>
                    <td style={{ padding: '13px 16px', textAlign: 'right' }}>{st.sessions.toLocaleString('en-IN')}</td>
                    <td style={{ padding: '13px 16px', textAlign: 'right' }}>{fmtNum(st.energy_kwh, st.energy_kwh === 0 ? 2 : 1)} kWh</td>
                    <td style={{ padding: '13px 16px', textAlign: 'right' }}>{fmtInr(st.gross_inr)}</td>
                    <td style={{ padding: '13px 16px', textAlign: 'right' }}>{fmtInr(st.net_inr)}</td>
                    <td style={{ padding: '13px 16px', textAlign: 'right' }}>{st.utilisation_pct.toFixed(1)}%</td>
                    <td style={{ padding: '13px 16px', textAlign: 'right' }}>{st.uptime_pct.toFixed(1)}%</td>
                    <td style={{ padding: '13px 16px', textAlign: 'right' }}>{st.not_started}</td>
                    <td style={{ padding: '13px 16px', textAlign: 'right' }}>
                      {st.free_energy_kwh > 0 ? `${fmtNum(st.free_energy_kwh, 2)} kWh` : '—'}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>

          {/* Footer Pagination & Export CSV */}
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px', padding: '10px 16px', fontSize: '12px', color: 'var(--muted)' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
              <span>
                Showing {sortedStations.length === 0 ? 0 : (stPage - 1) * stPageSize + 1}–
                {Math.min(stPage * stPageSize, sortedStations.length)} of {sortedStations.length}
              </span>
              <button
                type="button"
                className="button button-quiet"
                onClick={exportStationsCsv}
                style={{ border: '1px solid var(--border)', padding: '5px 10px', fontSize: '12px' }}
              >
                <Download size={12} /> Export CSV
              </button>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <select
                aria-label="Rows per page"
                value={stPageSize}
                onChange={(e) => { setStPageSize(Number(e.target.value)); setStPage(1); }}
                style={{ ...selectStyle, minWidth: '90px', padding: '4px 8px', fontSize: '12px' }}
              >
                <option value={10}>10 rows</option>
                <option value={20}>20 rows</option>
                <option value={50}>50 rows</option>
              </select>
              <button type="button" className="button button-quiet" disabled={stPage <= 1} onClick={() => setStPage((p) => Math.max(1, p - 1))} style={{ padding: '4px 10px', fontSize: '12px' }}>
                Prev
              </button>
              <span>{stPage} / {totalStationPages}</span>
              <button type="button" className="button button-quiet" disabled={stPage >= totalStationPages} onClick={() => setStPage((p) => Math.min(totalStationPages, p + 1))} style={{ padding: '4px 10px', fontSize: '12px' }}>
                Next
              </button>
            </div>
          </div>
        </section>
      </div>

      {/* Bottom 2-Column Split: Session outcomes & Energy matching */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: '16px' }}>
        {/* Left: Session outcomes */}
        <section className="panel" style={{ padding: '18px 20px' }}>
          <h3 style={{ margin: '0 0 14px 0', fontSize: '15px', fontWeight: 600 }}>Session outcomes</h3>
          <div style={{ display: 'flex', flexDirection: 'column', fontSize: '13px' }}>
            <MetricRow label="Completed" value={out.completed.toLocaleString('en-IN')} bold />
            <MetricRow label="of which roaming" value={out.of_which_roaming.toLocaleString('en-IN')} indent muted />
            <MetricRow label="Not started" value={out.not_started.toLocaleString('en-IN')} bold />
            <MetricRow label="Charger didn't respond" value={out.charger_no_response.toLocaleString('en-IN')} indent muted />
            <MetricRow label="Charger rejected the start" value={out.charger_rejected.toLocaleString('en-IN')} indent muted />

            <div style={{ marginTop: '18px', marginBottom: '6px', fontSize: '12px', color: 'var(--muted)', fontWeight: 600 }}>
              How sessions ended
            </div>
            {out.how_ended.map((item) => (
              <MetricRow key={item.label} label={item.label} value={item.count.toLocaleString('en-IN')} />
            ))}
          </div>
        </section>

        {/* Right: Energy matching */}
        <section className="panel" style={{ padding: '18px 20px' }}>
          <h3 style={{ margin: '0 0 14px 0', fontSize: '15px', fontWeight: 600 }}>Energy matching</h3>
          <div style={{ display: 'flex', flexDirection: 'column', fontSize: '13px' }}>
            <MetricRow label="Delivered by chargers (meter)" value={`${fmtNum(em.delivered_meter_kwh, 1)} kWh`} bold />
            <MetricRow label="Outside any session" value={`${fmtNum(em.outside_any_session_kwh, 2)} kWh`} indent muted />
            <MetricRow label="In recorded sessions" value={`${fmtNum(em.in_recorded_sessions_kwh, 1)} kWh`} bold />
            <MetricRow
              label="Free energy past the paid amount"
              value={`${fmtNum(em.free_energy_kwh, 2)} kWh · ${fmtInr(em.free_energy_inr)}`}
              indent
              muted
            />
            <MetricRow label="Paid for" value={`${fmtNum(em.paid_for_kwh, 1)} kWh`} bold />

            <div style={{ marginTop: '18px', marginBottom: '6px', fontSize: '12px', color: 'var(--muted)', fontWeight: 600 }}>
              Electricity cost
            </div>
            <MetricRow
              label="Estimated from tariffs"
              value={`${fmtInr(em.electricity_cost_inr)} · ${fmtInr(em.electricity_rate_per_kwh)}/kWh`}
              bold
            />
            <MetricRow
              label="Net revenue after electricity"
              value={`${fmtInr(em.net_revenue_after_electricity_inr)} · ${fmtInr(em.net_after_electricity_per_kwh)}/kWh`}
              bold
            />
          </div>
        </section>
      </div>
    </div>
  );
}

function MetricRow({
  label,
  value,
  indent = false,
  bold = false,
  muted = false,
}: {
  label: string;
  value: string;
  indent?: boolean;
  bold?: boolean;
  muted?: boolean;
}) {
  return (
    <div
      style={{
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        padding: '10px 0',
        paddingLeft: indent ? '14px' : '0',
        borderBottom: '1px solid var(--border)',
        color: muted ? 'var(--muted)' : 'var(--text)',
        fontSize: indent ? '12.5px' : '13px',
      }}
    >
      <span>{label}</span>
      <span style={{ fontWeight: bold ? 700 : 500, fontVariantNumeric: 'tabular-nums' }}>{value}</span>
    </div>
  );
}
