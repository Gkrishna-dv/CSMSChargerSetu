import { useEffect, useMemo, useRef, useState } from 'react';
import { Layers2, Maximize2, Minimize2, Search, Target } from 'lucide-react';
import L from 'leaflet';
import { useNavigate } from 'react-router-dom';
import type { Row } from '../../data/types';

type Props = { full: boolean; onToggleFull: () => void; stations?: Row[]; chargers?: Row[] };
type Mode = 'Chargers' | 'Stations';
const streetTiles = 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}';

function escapeHtml(text: string): string {
  return text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
}

function pinIcon(kind: 'station' | 'online' | 'charging' | 'faulted' | 'offline') {
  const colorMap: Record<typeof kind, string> = {
    station: '#34d399',
    online: '#22c55e',
    charging: '#3b82f6',
    faulted: '#ef4444',
    offline: '#64748b',
  };
  const color = colorMap[kind];
  return L.divIcon({
    className: 'network-pin-shell',
    html: `<span class="network-pin ${kind}" style="background:${color};box-shadow:0 0 0 4px ${color}33"><i></i></span>`,
    iconSize: [26, 34],
    iconAnchor: [13, 30],
    popupAnchor: [0, -28],
  });
}

function coordinates(row: Row): [number, number] | null {
  const lat = Number(row.lat ?? row.latitude);
  const lng = Number(row.lng ?? row.longitude);
  return Number.isFinite(lat) && Number.isFinite(lng) && (lat !== 0 || lng !== 0) ? [lat, lng] : null;
}

function chargerPinKind(row: Row): 'online' | 'charging' | 'faulted' | 'offline' {
  const status = String(row.status ?? '').toLowerCase();
  const online = Boolean(row.is_online || row.live_connected);
  if (status === 'faulted' || (row.fault_code && String(row.fault_code) !== 'NoError')) return 'faulted';
  if (status === 'charging') return 'charging';
  if (online || status === 'online' || status === 'available' || status === 'preparing') return 'online';
  return 'offline';
}

export default function NetworkMap({ full, onToggleFull, stations = [], chargers = [] }: Props) {
  const navigate = useNavigate();
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const markersRef = useRef<L.LayerGroup | null>(null);
  const darkLayerRef = useRef<L.TileLayer | null>(null);
  const lightLayerRef = useRef<L.TileLayer | null>(null);

  const [mode, setMode] = useState<Mode>('Chargers');
  const [darkStyle, setDarkStyle] = useState(true);
  const [search, setSearch] = useState('');
  const [creditsOpen, setCreditsOpen] = useState(false);

  const stationPins = useMemo(
    () =>
      stations.flatMap((row) => {
        const position = coordinates(row);
        const id = String(row.id ?? '');
        return position && id
          ? [
              {
                id,
                name: String(row.name ?? 'Station'),
                position,
                location: String(row.location ?? row.city ?? ''),
                status: String(row.status ?? 'Active'),
                chargers: Number(row.chargers ?? 0),
                online: Number(row.online_chargers ?? 0),
              },
            ]
          : [];
      }),
    [stations],
  );

  const chargerPins = useMemo(
    () =>
      chargers.flatMap((row) => {
        const id = String(row.charger_id ?? row.id ?? '');
        const stationRef = String(row.station_id ?? row.station ?? '');
        const linkedStation = stations.find(
          (station) => String(station.id ?? '') === stationRef || String(station.name ?? '') === stationRef,
        );
        const position = coordinates(row) ?? (linkedStation ? coordinates(linkedStation) : null);
        return position && id
          ? [
              {
                id,
                name: id,
                position,
                location: String(linkedStation?.location ?? linkedStation?.city ?? ''),
                station: String(linkedStation?.name ?? stationRef),
                status: String(row.status ?? 'Offline'),
                kind: chargerPinKind(row),
                power: String(row.power ?? `${row.power_kw ?? 0} kW`),
                connectors: Number(row.connectors ?? row.connector_count ?? 0),
                fault: String(row.fault_code && row.fault_code !== 'NoError' ? row.fault_code : ''),
              },
            ]
          : [];
      }),
    [chargers, stations],
  );

  const filteredStations = useMemo(
    () => stationPins.filter((pin) => `${pin.name} ${pin.location}`.toLowerCase().includes(search.trim().toLowerCase())),
    [stationPins, search],
  );
  const filteredChargers = useMemo(
    () => chargerPins.filter((pin) => `${pin.name} ${pin.station} ${pin.location} ${pin.status}`.toLowerCase().includes(search.trim().toLowerCase())),
    [chargerPins, search],
  );

  // Initialize pure Leaflet map (BSD-2-Clause) once.
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = L.map(containerRef.current, {
      center: [23.06, 72.82],
      zoom: 7,
      minZoom: 4,
      maxZoom: 18,
      zoomControl: false,
      attributionControl: false,
    });
    const darkLayer = L.tileLayer(streetTiles, { className: 'network-map-dark-tiles' }).addTo(map);
    const lightLayer = L.tileLayer(streetTiles);
    L.control.zoom({ position: 'bottomright' }).addTo(map);
    L.control.scale({ position: 'topleft', imperial: false }).addTo(map);

    mapRef.current = map;
    darkLayerRef.current = darkLayer;
    lightLayerRef.current = lightLayer;
    markersRef.current = L.layerGroup().addTo(map);

    return () => {
      map.remove();
      mapRef.current = null;
      markersRef.current = null;
    };
  }, []);

  // Keep map size synced when fullscreen toggles.
  useEffect(() => {
    const timer = window.setTimeout(() => mapRef.current?.invalidateSize(), 120);
    return () => window.clearTimeout(timer);
  }, [full]);

  // Switch tile style.
  useEffect(() => {
    const map = mapRef.current;
    const darkLayer = darkLayerRef.current;
    const lightLayer = lightLayerRef.current;
    if (!map || !darkLayer || !lightLayer) return;
    if (darkStyle) {
      if (map.hasLayer(lightLayer)) map.removeLayer(lightLayer);
      if (!map.hasLayer(darkLayer)) darkLayer.addTo(map);
    } else {
      if (map.hasLayer(darkLayer)) map.removeLayer(darkLayer);
      if (!map.hasLayer(lightLayer)) lightLayer.addTo(map);
    }
  }, [darkStyle]);

  // Render markers and attach navigation click handler.
  useEffect(() => {
    const group = markersRef.current;
    if (!group) return;
    group.clearLayers();

    if (mode === 'Stations') {
      for (const pin of filteredStations) {
        const marker = L.marker(pin.position, { icon: pinIcon('station') });
        const container = document.createElement('div');
        container.className = 'map-popup';
        container.innerHTML = `<small>STATION · ${escapeHtml(pin.status.toUpperCase())}</small><b>${escapeHtml(pin.name)}</b><span>${escapeHtml(pin.location || 'Coordinates saved')} · ${pin.online}/${pin.chargers} online</span>`;
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.textContent = 'Open station details';
        btn.onclick = () => navigate(`/stations/${pin.id}`);
        container.appendChild(btn);
        marker.bindPopup(container);
        marker.addTo(group);
      }
    } else {
      for (const pin of filteredChargers) {
        const marker = L.marker(pin.position, { icon: pinIcon(pin.kind) });
        const container = document.createElement('div');
        container.className = 'map-popup';
        container.innerHTML = `<small>CHARGER · ${escapeHtml(pin.status.toUpperCase())}</small><b>${escapeHtml(pin.name)}</b><span>${escapeHtml(pin.station)} · ${escapeHtml(pin.power)} · ${pin.connectors} conn</span>${pin.fault ? `<span style="color:#ef4444">Fault: ${escapeHtml(pin.fault)}</span>` : ''}`;
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.textContent = 'Open charger details';
        btn.onclick = () => navigate(`/chargers/${encodeURIComponent(pin.id)}`);
        container.appendChild(btn);
        marker.bindPopup(container);
        marker.addTo(group);
      }
    }
  }, [mode, filteredStations, filteredChargers, navigate]);

  const fitPins = () => {
    const map = mapRef.current;
    if (!map) return;
    const activePins = mode === 'Stations' ? filteredStations : filteredChargers;
    if (activePins.length > 0) {
      const bounds = L.latLngBounds(activePins.map((p) => p.position));
      map.fitBounds(bounds, { padding: [36, 36], maxZoom: 14 });
    } else {
      map.fitBounds([[22.25, 71.9], [24.45, 74.45]], { padding: [28, 28], maxZoom: 8 });
    }
  };

  const hasVisiblePins = mode === 'Stations' ? filteredStations.length > 0 : filteredChargers.length > 0;
  const hasAnyRecords = mode === 'Stations' ? stations.length > 0 : chargers.length > 0;

  return (
    <div className={`network-map ${full ? 'network-map-full' : ''}`}>
      <div className="network-map-toolbar">
        <label className="network-map-search">
          <Search size={14} />
          <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Find a city, station, or charger…" aria-label="Find a city, station, or charger" />
          <kbd>/</kbd>
        </label>
        <div className="segmented map-mode-toggle" role="group" aria-label="Map data layer">
          <button className={mode === 'Chargers' ? 'active' : ''} onClick={() => setMode('Chargers')}>Chargers</button>
          <button className={mode === 'Stations' ? 'active' : ''} onClick={() => setMode('Stations')}>Stations</button>
        </div>
        <button className="icon-button map-tool" title={darkStyle ? 'Switch to street map' : 'Switch to dark map'} aria-label="Toggle map theme" onClick={() => setDarkStyle((v) => !v)}>
          <Layers2 size={15} />
        </button>
        <button className="icon-button map-tool" title="Fit network markers" aria-label="Fit network markers" onClick={fitPins}>
          <Target size={15} />
        </button>
        <button className="icon-button map-tool" title="Toggle map size" aria-label="Toggle map size" onClick={onToggleFull}>
          {full ? <Minimize2 size={15} /> : <Maximize2 size={15} />}
        </button>
      </div>

      <div ref={containerRef} className="leaflet-network-map" style={{ minHeight: full ? '72vh' : '380px', width: '100%' }} />

      <div className={`map-credit-control ${creditsOpen ? 'expanded' : ''}`} onClick={(e) => e.stopPropagation()}>
        {creditsOpen && (
          <div className="map-credit-details">
            <strong>Map data sources</strong>
            <span>Esri, HERE, Garmin, USGS, Intermap, INCREMENT P, NRCan, Esri Japan, METI, Esri China (Hong Kong), Esri Korea, Esri (Thailand), NGCC, and the GIS User Community.</span>
            <span>Map data © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap contributors</a>.</span>
          </div>
        )}
        <div className="map-credit-summary">
          <a href="https://www.esri.com" target="_blank" rel="noreferrer">© Esri</a><span>·</span>
          <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">© OpenStreetMap</a><span>·</span>
          <button type="button" aria-expanded={creditsOpen} onClick={() => setCreditsOpen((v) => !v)}>{creditsOpen ? 'Hide credits' : 'Map credits'}</button>
        </div>
      </div>

      {!hasVisiblePins && (
        <div className="network-map-empty">
          {search.trim()
            ? 'No locations match your search.'
            : hasAnyRecords
              ? `No ${mode.toLowerCase()} records have map coordinates yet.`
              : `No ${mode.toLowerCase()} records yet. Add network records to populate the map.`}
        </div>
      )}

      <div className="network-map-legend">
        <span><i className="map-legend-station" /> Stations</span>
        <span><i className="map-legend-online" /> Online</span>
        <span><i style={{ background: '#3b82f6' }} /> Charging</span>
        <span><i style={{ background: '#ef4444' }} /> Faulted</span>
        <span><i className="map-legend-offline" /> Offline</span>
      </div>
    </div>
  );
}
