import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api'
import { useAuth } from '../auth'
import { useLiveFeed } from '../useLiveFeed'
import MapView, { CHENNAI } from '../components/MapView'
import {
  AlertList,
  Badge,
  FactorBars,
  LivePill,
  Notice,
  RiskGauge,
  SERVICE_ICONS,
  titleize,
} from '../components/common'

/** Demo waypoints so the safety pipeline can be exercised without real GPS. */
const SCENARIOS = [
  { label: 'Marina Beach (tourist spot)', lat: 13.05, lng: 80.2824 },
  { label: 'T. Nagar (crowded, caution)', lat: 13.0418, lng: 80.2341 },
  { label: 'Ennore corridor (high risk)', lat: 13.22, lng: 80.32 },
  { label: 'Harbour perimeter (restricted)', lat: 13.0975, lng: 80.299 },
  { label: 'Pallikaranai marsh (high risk)', lat: 12.94, lng: 80.216 },
]

const PING_INTERVAL_MS = 15000

export default function TouristApp() {
  const { user } = useAuth()

  const [source, setSource] = useState('simulated') // 'device' | 'simulated'
  const [position, setPosition] = useState({ lat: CHENNAI[0], lng: CHENNAI[1] })
  const [battery, setBattery] = useState(78)
  const [autoTrack, setAutoTrack] = useState(false)

  const [assessment, setAssessment] = useState(null)
  const [zones, setZones] = useState([])
  const [allZones, setAllZones] = useState([])
  const [track, setTrack] = useState([])
  const [nearby, setNearby] = useState([])
  const [alerts, setAlerts] = useState([])
  const [activeSOS, setActiveSOS] = useState(null)
  const [trip, setTrip] = useState(null)

  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [busy, setBusy] = useState(false)

  const positionRef = useRef(position)
  positionRef.current = position
  const batteryRef = useRef(battery)
  batteryRef.current = battery

  const liveStatus = useLiveFeed(
    useCallback((event) => {
      if (event.event === 'alert.new') {
        setAlerts((prev) => [event.data, ...prev].slice(0, 60))
      }
      if (event.event === 'sos.updated') {
        setActiveSOS(
          ['resolved', 'cancelled'].includes(event.data.status) ? null : event.data,
        )
        setInfo(`Responders updated your SOS: ${titleize(event.data.status)}.`)
      }
    }, []),
  )

  // ------------------------------------------------------------ initial load
  useEffect(() => {
    let cancelled = false
    Promise.all([
      api.zones(),
      api.myHistory({ limit: 100 }),
      api.alerts({ limit: 40 }),
      api.listSOS({ limit: 5 }),
      api.activeTrip().catch(() => null),
    ])
      .then(([zoneList, history, alertList, incidents, activeTrip]) => {
        if (cancelled) return
        setAllZones(zoneList)
        setTrack(history)
        setAlerts(alertList)
        setTrip(activeTrip)

        const open = incidents.find(
          (i) => !['resolved', 'cancelled'].includes(i.status),
        )
        setActiveSOS(open || null)

        const last = history[history.length - 1]
        if (last) setPosition({ lat: last.lat, lng: last.lng })
      })
      .catch((err) => !cancelled && setError(err.message))
    return () => {
      cancelled = true
    }
  }, [])

  // ----------------------------------------------------------- device GPS
  useEffect(() => {
    if (source !== 'device' || !navigator.geolocation) return undefined
    const watchId = navigator.geolocation.watchPosition(
      (pos) => {
        setPosition({ lat: pos.coords.latitude, lng: pos.coords.longitude })
        setError('')
      },
      (err) => setError(`Device location unavailable: ${err.message}. Switch to simulated mode.`),
      { enableHighAccuracy: true, maximumAge: 5000, timeout: 15000 },
    )
    return () => navigator.geolocation.clearWatch(watchId)
  }, [source])

  // ------------------------------------------------------------ send a ping
  const sendPing = useCallback(
    async (override) => {
      const point = override || positionRef.current
      setBusy(true)
      setError('')
      try {
        const result = await api.sendPing({
          lat: point.lat,
          lng: point.lng,
          battery_pct: batteryRef.current,
          speed_kmh: 4.2,
        })
        setAssessment(result)
        setZones(result.zones)
        setTrack((prev) => [...prev, result.ping].slice(-200))
        if (result.alerts.length) {
          setAlerts((prev) => [...result.alerts, ...prev].slice(0, 60))
        }

        const services = await api.nearbyServices({
          lat: point.lat,
          lng: point.lng,
          limit: 6,
        })
        setNearby(services)
      } catch (err) {
        setError(err.message)
      } finally {
        setBusy(false)
      }
    },
    [],
  )

  // Auto-tracking loop: report position on a fixed interval, like a real app.
  useEffect(() => {
    if (!autoTrack) return undefined
    sendPing()
    const timer = setInterval(() => {
      // Drain the battery slowly so the low-battery signal becomes observable.
      setBattery((b) => Math.max(5, +(b - 0.4).toFixed(1)))
      sendPing()
    }, PING_INTERVAL_MS)
    return () => clearInterval(timer)
  }, [autoTrack, sendPing])

  const moveTo = (lat, lng) => {
    setPosition({ lat, lng })
    sendPing({ lat, lng })
  }

  // ------------------------------------------------------------------- SOS
  const raiseSOS = async () => {
    if (!window.confirm('Send an emergency SOS with your current location?')) return
    setBusy(true)
    setError('')
    try {
      const incident = await api.raiseSOS({
        lat: position.lat,
        lng: position.lng,
        message: 'Emergency assistance requested from the tourist app.',
      })
      setActiveSOS(incident)
      setInfo('SOS sent. The control room has your location and nearest responders.')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const cancelSOS = async () => {
    if (!activeSOS) return
    setBusy(true)
    try {
      await api.cancelSOS(activeSOS.id)
      setActiveSOS(null)
      setInfo('SOS stood down.')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const level = assessment?.risk_level || 'safe'
  const safety = assessment?.safety_score ?? 100
  const topFactors = assessment?.factors?.top_factors || []

  const itineraryMarkers = useMemo(
    () =>
      (trip?.itinerary || []).map((stop) => ({
        lat: stop.lat,
        lng: stop.lng,
        radius: 90,
        color: '#a78bfa',
        label: `Planned stop: ${stop.name || 'Unnamed'}`,
      })),
    [trip],
  )

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>My Safety Console</h1>
          <p>
            {user?.full_name}
            {user?.profile?.digital_id && (
              <>
                {' '}
                · Digital ID <span className="mono">{user.profile.digital_id.slice(0, 8)}</span>
              </>
            )}
          </p>
        </div>
        <div className="row">
          <LivePill status={liveStatus} />
          <button className="btn" onClick={() => sendPing()} disabled={busy}>
            {busy ? 'Sending…' : 'Update location now'}
          </button>
        </div>
      </div>

      <Notice kind="error">{error}</Notice>
      <Notice kind="success">{info}</Notice>

      {activeSOS && (
        <div className="notice error" style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
          <strong style={{ flex: 1 }}>
            ⚠ Active SOS #{activeSOS.id} — status {titleize(activeSOS.status)}. Responders have
            been notified.
          </strong>
          <button className="btn sm" onClick={cancelSOS} disabled={busy}>
            Stand down
          </button>
        </div>
      )}

      <div className="split">
        {/* ------------------------------------------------------------ map */}
        <div className="stack">
          <MapView
            height={520}
            center={[position.lat, position.lng]}
            recenterTo={[position.lat, position.lng]}
            zoom={13}
            zones={allZones}
            services={nearby}
            track={track}
            markers={itineraryMarkers}
            tourists={[
              {
                id: user?.id,
                full_name: user?.full_name || 'You',
                lat: position.lat,
                lng: position.lng,
                risk_level: level,
                safety_score: safety,
                last_seen: assessment?.ping?.recorded_at,
                active_zones: zones.map((z) => z.name),
                open_sos: Boolean(activeSOS),
              },
            ]}
            onMapClick={
              source === 'simulated' ? ([lat, lng]) => moveTo(lat, lng) : undefined
            }
          />

          <div className="card">
            <div className="card-head">
              <h3>Location source</h3>
              <span className="hint">
                {source === 'simulated'
                  ? 'Click anywhere on the map to move'
                  : 'Streaming from your device GPS'}
              </span>
            </div>

            <div className="row" style={{ marginBottom: 14 }}>
              <div className="tab-row" style={{ margin: 0, flex: '0 0 260px' }}>
                <button
                  className={source === 'simulated' ? 'active' : ''}
                  onClick={() => setSource('simulated')}
                >
                  Simulated
                </button>
                <button
                  className={source === 'device' ? 'active' : ''}
                  onClick={() => setSource('device')}
                >
                  Device GPS
                </button>
              </div>

              <label className="row small" style={{ gap: 7, cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={autoTrack}
                  onChange={(e) => setAutoTrack(e.target.checked)}
                  style={{ width: 16, height: 16 }}
                />
                Auto-report every {PING_INTERVAL_MS / 1000}s
              </label>

              <span className="small dim">
                Battery {battery}% · {position.lat.toFixed(4)}, {position.lng.toFixed(4)}
              </span>
            </div>

            {source === 'simulated' && (
              <div className="row">
                {SCENARIOS.map((s) => (
                  <button
                    key={s.label}
                    className="btn sm"
                    onClick={() => moveTo(s.lat, s.lng)}
                    disabled={busy}
                  >
                    {s.label}
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* ----------------------------------------------------- side panel */}
        <div className="stack">
          <div className="card">
            <div className="card-head">
              <h3>AI Safety Assessment</h3>
              <Badge level={level} />
            </div>

            <div className="gauge">
              <RiskGauge safetyScore={safety} level={level} />
              <div style={{ minWidth: 0 }}>
                <div className="small muted">Risk probability</div>
                <div style={{ fontSize: 22, fontWeight: 700 }} className="tabnum">
                  {assessment ? `${(assessment.risk_score * 100).toFixed(1)}%` : '—'}
                </div>
                <div className="small dim" style={{ marginTop: 6 }}>
                  {zones.length
                    ? `Inside: ${zones.map((z) => z.name).join(', ')}`
                    : 'Not inside any monitored zone'}
                </div>
              </div>
            </div>

            {!assessment && (
              <p className="dim small" style={{ marginTop: 14 }}>
                Send a location update to run the risk model.
              </p>
            )}
          </div>

          <button
            className={`sos-button ${activeSOS ? 'armed' : ''}`}
            onClick={raiseSOS}
            disabled={busy || Boolean(activeSOS)}
          >
            {activeSOS ? 'SOS ACTIVE' : '🆘 EMERGENCY SOS'}
          </button>

          {topFactors.length > 0 && (
            <div className="card">
              <div className="card-head">
                <h3>Why this score</h3>
                <span className="hint">model contribution</span>
              </div>
              <FactorBars factors={topFactors} />
            </div>
          )}

          {assessment?.recommendations?.length > 0 && (
            <div className="card">
              <div className="card-head">
                <h3>Safety guidance</h3>
              </div>
              <ul className="tip-list">
                {assessment.recommendations.map((tip, i) => (
                  <li key={i}>{tip}</li>
                ))}
              </ul>
            </div>
          )}

          <div className="card">
            <div className="card-head">
              <h3>Nearest help</h3>
              <span className="hint">location-based services</span>
            </div>
            {nearby.length === 0 ? (
              <div className="empty">Update your location to find nearby services.</div>
            ) : (
              <div className="stack" style={{ gap: 9 }}>
                {nearby.map((svc) => (
                  <div className="spread" key={svc.id}>
                    <div style={{ minWidth: 0 }}>
                      <div className="small">
                        {SERVICE_ICONS[svc.service_type] || '📍'} {svc.name}
                      </div>
                      <div className="dim" style={{ fontSize: 11.5 }}>
                        {titleize(svc.service_type)}
                        {svc.phone && ` · ☎ ${svc.phone}`}
                      </div>
                    </div>
                    <span className="mono nowrap dim">
                      {(svc.distance_m / 1000).toFixed(2)} km
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="card">
            <div className="card-head">
              <h3>My alerts</h3>
              <span className="hint">{alerts.length} total</span>
            </div>
            <AlertList alerts={alerts.slice(0, 15)} emptyText="No alerts raised for you." />
          </div>
        </div>
      </div>
    </div>
  )
}
