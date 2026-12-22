import { useCallback, useEffect, useMemo, useState } from 'react'
import { CircleMarker, MapContainer, Polyline, TileLayer, Tooltip, useMap } from 'react-leaflet'
import { type LatLngBoundsExpression, type Layer } from 'leaflet'
import { HeatLayer } from 'leaflet.heat'
import 'leaflet/dist/leaflet.css'
import './App.css'
import './Live.css'
import './Polish.css'

type Risk = 'Low' | 'Moderate' | 'High' | 'Severe' | 'No Travel'
type Checkpoint = { mile: number; lon: number; lat: number; eta: string; wind_mph: number; rain_in_hr: number; snow_in_hr: number; risk: Risk }
type Route = { id: number; name: string; road: string; distance_miles: number; duration_hours: number; geometry: [number, number][]; checkpoints: Checkpoint[]; risk_miles: { severe: number; high: number; average: number }; summary: Record<string, number>; recommended: boolean }
type Plan = { routes: Route[]; recommended_id: number; notice: string; providers: Record<string, string> }
const COLORS = ['#56a6ff', '#3dd6b0', '#ffad66']
const API_BASE = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '')
const colorFor = (risk: Risk) => ({ Low: '#4bd3aa', Moderate: '#e5c977', High: '#f3a55f', Severe: '#f17b78', 'No Travel': '#ff4f61' })[risk]
const riskSlug = (risk: Risk) => risk.toLowerCase().replace(' ', '-')

function FitBounds({ positions }: { positions: [number, number][] }) {
  const map = useMap()
  useEffect(() => { if (positions.length) map.fitBounds(positions as LatLngBoundsExpression, { padding: [28, 28] }) }, [map, positions])
  return null
}

function WeatherHeat({ routes, selected }: { routes: Route[]; selected: number | null }) {
  const map = useMap()
  const route = routes.find(r => r.id === selected)
  useEffect(() => {
    if (!route) return
    const intensity: Record<Risk, number> = { Low: .12, Moderate: .3, High: .55, Severe: .78, 'No Travel': 1 }
    const layer = new HeatLayer(route.checkpoints.map(c => [c.lat, c.lon, intensity[c.risk]]), {
      radius: 28, blur: 20, maxZoom: 8, minOpacity: .12,
      gradient: { .12: '#43c99b', .3: '#d8c968', .55: '#ef9754', .78: '#e76e67', 1: '#e43d56' },
    })
    map.addLayer(layer as unknown as Layer)
    return () => { map.removeLayer(layer as unknown as Layer) }
  }, [map, route])
  return null
}

function App() {
  const [origin, setOrigin] = useState('Chicago, IL')
  const [destination, setDestination] = useState('Denver, CO')
  const [departure, setDeparture] = useState(() => { const d = new Date(Date.now() + 60 * 60 * 1000); d.setMinutes(0, 0, 0); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16) })
  const [load, setLoad] = useState(36000)
  const [spacing, setSpacing] = useState(25)
  const [forecast, setForecast] = useState(0)
  const [selected, setSelected] = useState<number | null>(null)
  const [plan, setPlan] = useState<Plan | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [hasGenerated, setHasGenerated] = useState(false)
  const [backendUp, setBackendUp] = useState(false)

  useEffect(() => {
    let mounted = true
    fetch(`${API_BASE}/health`).then(r => r.ok ? r.json() : Promise.reject()).then(() => { if (mounted) setBackendUp(true) }).catch(() => { if (mounted) setBackendUp(false) })
    return () => { mounted = false }
  }, [])

  const generate = useCallback(async () => {
    setLoading(true); setError(''); setPlan(null); setSelected(null)
    try {
      const response = await fetch(`${API_BASE}/plan`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ origin, destination, departure: new Date(departure).toISOString(), load_lb: load, interval_miles: spacing, forecast_hour: forecast }) })
      const responseText = await response.text()
      let payload: { error?: string } & Partial<Plan>
      try { payload = JSON.parse(responseText) } catch { throw new Error(`API returned an unreadable response (${response.status}). Check the Django server and API URL.`) }
      if (!response.ok) throw new Error(payload.error ?? `Planning failed (${response.status})`)
      if (!payload.routes || payload.routes.length === 0) throw new Error('The routing provider returned no route alternatives.')
      setPlan(payload as Plan); setSelected(payload.recommended_id ?? payload.routes[0].id); setBackendUp(true); setHasGenerated(true)
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not create route plan. Check that Django is running and internet access is available.') }
    finally { setLoading(false) }
  }, [origin, destination, departure, load, spacing, forecast])

  useEffect(() => {
    if (!hasGenerated) return
    const timer = window.setTimeout(() => { void generate() }, 700)
    return () => window.clearTimeout(timer)
  }, [forecast]) // forecast changes re-fetch provider weather at a shifted trip start

  const routes = plan?.routes ?? []
  const active = routes.find(r => r.id === selected) ?? routes[0]
  const mapPositions = useMemo(() => routes.flatMap(r => r.geometry.map(([lon, lat]) => [lat, lon] as [number, number])), [routes])

  return <main className="shell">
    <header className="topbar"><a className="brand" href="#"><span className="brandmark">S</span> spotter<span className="brand-ai">/ ROUTE INTELLIGENCE</span></a><div className="topright"><span className={`live-dot ${backendUp?'':'offline'}`}/> LIVE PROVIDERS <b className={backendUp?'':'offline-badge'}>{backendUp ? plan ? 'CONNECTED' : 'READY' : 'OFFLINE'}</b><div className="avatar">ZH</div></div></header>
    <div className="workspace"><aside className="sidebar"><div className="eyebrow">DISPATCH WORKSPACE</div><h1>Route planner</h1><p className="subtle">Weather-aware trip planning for heavy vehicles.</p>
      <div className="form"><label>ORIGIN<input value={origin} onChange={e=>setOrigin(e.target.value)} placeholder="City, state or address"/></label><div className="swap">↓</div><label>DESTINATION<input value={destination} onChange={e=>setDestination(e.target.value)} placeholder="City, state or address"/></label>
      <label>DEPARTURE<input type="datetime-local" value={departure} onChange={e=>setDeparture(e.target.value)}/></label><label>LOAD WEIGHT <span className="unit">LB</span><div className="weight"><input type="number" min="0" max="80000" step="500" value={load} onChange={e=>setLoad(Number(e.target.value))}/><span>lb</span></div></label>
      <label>WEATHER CHECKPOINT INTERVAL</label><div className="segmented">{[10,25,50].map(n=><button key={n} className={spacing===n?'on':''} onClick={()=>setSpacing(n)}>{n} mi</button>)}</div>
      <button className="primary" onClick={()=>void generate()} disabled={loading}><span>{loading?'◌':'✦'}</span> {loading?'Fetching route + weather…':'Generate routes'} <span className="arrow">↗</span></button>
      </div>
      {error && <div className="errorbox" role="alert"><b>Plan could not load</b><p>{error}</p><small>Make sure the Django backend is running on port 8000.</small></div>}
      <div className="sidebar-note"><div className="noteicon">i</div><p><b>Load-adjusted scoring</b><br/>Weather is evaluated at estimated checkpoint arrival, then routes are ranked by severe miles, high miles, average risk and drive time.</p></div>
      <div className="sidefoot"><span>ROUTE ENGINE</span><b>OSRM + Open-Meteo</b></div>
    </aside>
    <section className="content"><div className="pagehead"><div><div className="eyebrow">TRIP OVERVIEW <span className="slash">/</span> {origin.toUpperCase()} → {destination.toUpperCase()}</div><h2>Your safest path, <em>mapped.</em></h2><p>Compare provider routes and forecast conditions at estimated arrival.</p></div><button className="share" onClick={()=>navigator.clipboard?.writeText(window.location.href)}>↗ <span>Share plan</span></button></div>
      <div className="mapcard"><div className="maplabels"><div className="maptag"><i className="pin start"/> {plan?.routes[0] ? origin : 'Origin'}</div><div className="maptag"><i className="pin end"/> {plan?.routes[0] ? destination : 'Destination'}</div><span className="mapstamp">OPENSTREETMAP <i/> {plan ? 'LIVE ROUTES' : 'WAITING FOR PLAN'}</span></div>
        {routes.length ? <MapContainer className="realmap" center={[39,-98]} zoom={4} scrollWheelZoom><TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"/><FitBounds positions={mapPositions}/><WeatherHeat routes={routes} selected={selected}/>{routes.map((route,i)=><span key={route.id}><Polyline positions={route.geometry.map(([lon,lat])=>[lat,lon] as [number,number])} pathOptions={{ color: COLORS[i%3], weight: selected===route.id?5:3, opacity:selected===route.id?.95:.65 }}/>{route.checkpoints.map((c,j)=><CircleMarker key={`${route.id}-${j}`} center={[c.lat,c.lon]} radius={selected===route.id?6:4} pathOptions={{ color: '#10191c', weight: 1, fillColor: colorFor(c.risk), fillOpacity: .95 }}><Tooltip>{route.name} · mile {c.mile.toFixed(0)} · {c.risk} · {c.wind_mph} mph wind · ETA {new Date(c.eta).toLocaleString()}</Tooltip></CircleMarker>)}</span>)}</MapContainer> : <div className="mapempty"><span>⌖</span><b>Your route map will appear here</b><small>Enter trip details and generate provider-backed routes</small></div>}
        <div className="maplegend">{routes.length ? routes.map((r,i)=><span key={r.id}><i style={{background:COLORS[i%3]}}/> {r.name}{r.recommended&&<b>RECOMMENDED</b>}</span>) : <span><i className="lgreen"/> Route geometry + weather risk</span>}</div>
        {active && <div className="risklegend"><span>CHECKPOINT RISK</span><i/><small>LOW</small><small>MODERATE</small><small>HIGH</small><small>SEVERE / NO TRAVEL</small></div>}
      </div>
      <div className="forecast"><div className="forecast-title"><span>◷</span><div><b>Forecast window</b><small>Shifts planned departure; weather re-fetched</small></div></div><div className="forecast-slider"><span>DEPARTURE</span><input aria-label="Forecast hours" type="range" min="0" max="48" step="1" value={forecast} onChange={e=>setForecast(Number(e.target.value))}/><span>+48H</span></div><div className="forecast-now">+{String(forecast).padStart(2,'0')}<small>HRS</small></div></div>
      <div className="routes-heading"><div><div className="eyebrow">ROUTE COMPARISON</div><h3>{routes.length ? `${routes.length} provider route${routes.length===1?'':'s'}` : 'Three ways to get there'}</h3></div><div className="sortby">SORTED BY <b>SEVERE · HIGH · AVG RISK · TIME</b></div></div>
      {routes.length ? <div className="routecards">{routes.map((r,i)=><button key={r.id} className={`routecard ${selected===r.id?'selected':''}`} onClick={()=>setSelected(r.id)}><div className="route-top"><span className="route-index" style={{color:COLORS[i%3]}}>0{i+1}</span><span className="route-name">{r.name}</span>{r.recommended&&<span className="best">BEST MATCH</span>}</div><div className="road">{r.road || 'OSM road network'}</div><div className="metrics"><div><b>{Math.floor(r.duration_hours)}<small>h</small> {Math.round((r.duration_hours%1)*60)}<small>m</small></b><span>EST. DRIVE</span></div><div><b>{r.distance_miles.toLocaleString()}<small> mi</small></b><span>DISTANCE</span></div><div><b className="safe">{r.risk_miles.severe.toFixed(0)}<small> severe mi</small></b><span>SEVERE EXPOSURE</span></div></div><div className="cardbottom"><span className="riskdots">{r.checkpoints.map((c,j)=><i key={j} className={riskSlug(c.risk)}/>)}</span><span className="details">{selected===r.id?'SELECTED':'VIEW ROUTE'} ↗</span></div></button>)}</div> : <div className="emptyroutes">{loading?'Requesting geocoding, road alternatives and hourly forecasts…':'Generate a route plan to compare risk-ranked alternatives.'}</div>}
      {active && <><div className="detailhead"><div><div className="eyebrow">SELECTED ROUTE <span className="slash">/</span> CHECKPOINT CONDITIONS</div><h3>{active.road} <span className="detailmuted">· {active.distance_miles.toLocaleString()} mi</span></h3></div><span className="demo-badge live-badge">◉ OPEN-METEO HOURLY FORECAST</span></div>
      <div className="tablewrap"><table><thead><tr><th>CHECKPOINT</th><th>DISTANCE</th><th>EST. ARRIVAL</th><th>WIND</th><th>RAIN</th><th>SNOW</th><th>RISK LEVEL</th></tr></thead><tbody>{active.checkpoints.map((c,i)=><tr key={i}><td><span className="tablepin"/> Checkpoint {i+1}</td><td>{c.mile.toFixed(1)} mi</td><td>{new Date(c.eta).toLocaleString()}</td><td>{c.wind_mph} mph</td><td>{c.rain_in_hr.toFixed(2)} in/hr</td><td>{c.snow_in_hr.toFixed(2)} in/hr</td><td><span className={`pill ${riskSlug(c.risk)}`}><i/>{c.risk}</span></td></tr>)}</tbody></table></div></>}
      <footer>OSRM / OPENSTREETMAP · NOMINATIM · OPEN-METEO <span>{plan?.notice ?? 'Map tiles and route/weather data load when you generate a plan.'} <b>·</b> WEATHER & LOAD ADJUSTED</span></footer>
    </section></div>
  </main>
}
export default App
