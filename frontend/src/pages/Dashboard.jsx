import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import { useLiveFeed } from '../useLiveFeed'
import MapView from '../components/MapView'
import {
  AlertList,
  Badge,
  LivePill,
  Notice,
  RISK_COLORS,
  Stat,
  timeAgo,
  titleize,
} from '../components/common'

export default function Dashboard() {
  const [stats, setStats] = useState(null)
  const [tourists, setTourists] = useState([])
  const [zones, setZones] = useState([])
  const [services, setServices] = useState([])
  const [alerts, setAlerts] = useState([])
  const [selected, setSelected] = useState(null)
  const [detail, setDetail] = useState(null)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    try {
      const [statData, touristData, zoneData, serviceData, alertData] = await Promise.all([
        api.stats(),
        api.monitoredTourists(),
        api.zones(),
        api.services(),
        api.alerts({ limit: 40 }),
      ])
      setStats(statData)
      setTourists(touristData)
      setZones(zoneData)
      setServices(serviceData)
      setAlerts(alertData)
      setError('')
    } catch (err) {
      setError(err.message)
    }
  }, [])

  useEffect(() => {
    load()
    // Backstop poll — the WebSocket carries live deltas, this repairs any drift.
    const timer = setInterval(load, 30000)
    return () => clearInterval(timer)
  }, [load])

  const liveStatus = useLiveFeed(
    useCallback(
      (event) => {
        switch (event.event) {
          case 'tourist.location': {
            const { tourist, ping, zones: inZones, safety_score } = event.data
            setTourists((prev) => {
              const next = prev.map((t) =>
                t.id === tourist.id
                  ? {
                      ...t,
                      lat: ping.lat,
                      lng: ping.lng,
                      risk_score: ping.risk_score,
                      risk_level: ping.risk_level,
                      safety_score,
                      last_seen: ping.recorded_at,
                      is_stale: false,
                      battery_pct: ping.battery_pct,
                      active_zones: inZones.map((z) => z.name),
                    }
                  : t,
              )
              // A tourist who registered after the last full load.
              if (!next.some((t) => t.id === tourist.id)) load()
              return next.sort(
                (a, b) => Number(b.open_sos) - Number(a.open_sos) || b.risk_score - a.risk_score,
              )
            })
            break
          }
          case 'alert.new':
            setAlerts((prev) => [event.data, ...prev].slice(0, 60))
            setStats((s) =>
              s ? { ...s, unacknowledged_alerts: s.unacknowledged_alerts + 1 } : s,
            )
            break
          case 'sos.new':
            setTourists((prev) =>
              prev.map((t) => (t.id === event.data.tourist_id ? { ...t, open_sos: true } : t)),
            )
            setStats((s) => (s ? { ...s, open_incidents: s.open_incidents + 1 } : s))
            break
          case 'sos.updated':
          case 'alert.acknowledged':
            load()
            break
          default:
            break
        }
      },
      [load],
    ),
  )

  const openTourist = async (tourist) => {
    setSelected(tourist)
    setDetail(null)
    try {
      setDetail(await api.touristDetail(tourist.id))
    } catch (err) {
      setError(err.message)
    }
  }

  const acknowledge = async (id) => {
    try {
      await api.acknowledgeAlert(id)
      setAlerts((prev) => prev.map((a) => (a.id === id ? { ...a, acknowledged: true } : a)))
      setStats((s) =>
        s ? { ...s, unacknowledged_alerts: Math.max(0, s.unacknowledged_alerts - 1) } : s,
      )
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Control Room</h1>
          <p>Real-time monitoring of every tracked tourist, zone and incident.</p>
        </div>
        <div className="row">
          <LivePill status={liveStatus} />
          <button className="btn" onClick={load}>
            Refresh
          </button>
        </div>
      </div>

      <Notice kind="error">{error}</Notice>

      <div className="grid stat-grid" style={{ marginBottom: 16 }}>
        <Stat
          label="Tourists tracked"
          value={stats?.total_tourists ?? '—'}
          sub={`${stats?.active_tourists ?? 0} reporting now`}
        />
        <Stat
          label="High risk"
          value={stats?.high_risk_tourists ?? '—'}
          sub="active, high or critical"
          color={stats?.high_risk_tourists ? RISK_COLORS.high : undefined}
        />
        <Stat
          label="Open SOS"
          value={stats?.open_incidents ?? '—'}
          sub="awaiting response"
          color={stats?.open_incidents ? RISK_COLORS.critical : undefined}
        />
        <Stat
          label="Unacked alerts"
          value={stats?.unacknowledged_alerts ?? '—'}
          sub={`${stats?.alerts_last_24h ?? 0} in last 24h`}
        />
        <Stat
          label="Avg safety score"
          value={stats?.avg_safety_score ?? '—'}
          sub="across all tracks"
        />
        <Stat
          label="Signal lost"
          value={stats?.stale_tourists ?? '—'}
          sub="no recent ping"
        />
        <Stat label="Active zones" value={stats?.zones_total ?? '—'} sub="geo-fences armed" />
      </div>

      <div className="split-wide">
        <div className="stack">
          <MapView
            height={540}
            zoom={11}
            zones={zones}
            services={services}
            tourists={tourists}
            track={detail?.track || []}
            recenterTo={selected?.lat ? [selected.lat, selected.lng] : null}
            onTouristClick={openTourist}
          />

          <div className="card">
            <div className="card-head">
              <h3>Monitored tourists</h3>
              <span className="hint">click a row for the full dossier</span>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Tourist</th>
                    <th>Risk</th>
                    <th className="right">Safety</th>
                    <th>Current zone</th>
                    <th>Last seen</th>
                    <th className="right">Battery</th>
                  </tr>
                </thead>
                <tbody>
                  {tourists.map((t) => (
                    <tr
                      key={t.id}
                      className={`selectable ${t.open_sos ? 'row-alert' : ''}`}
                      onClick={() => openTourist(t)}
                    >
                      <td>
                        <div style={{ fontWeight: 600 }}>
                          {t.open_sos && '🆘 '}
                          {t.full_name}
                        </div>
                        <div className="dim" style={{ fontSize: 11.5 }}>
                          {t.nationality || '—'} · {t.email}
                        </div>
                      </td>
                      <td>
                        <Badge level={t.risk_level} />
                      </td>
                      <td className="right tabnum" style={{ color: RISK_COLORS[t.risk_level] }}>
                        {t.safety_score}
                      </td>
                      <td className="small muted">
                        {t.active_zones?.length ? t.active_zones.join(', ') : '—'}
                      </td>
                      <td className="small">
                        {timeAgo(t.last_seen)}
                        {t.is_stale && (
                          <>
                            {' '}
                            <span className="badge muted">stale</span>
                          </>
                        )}
                      </td>
                      <td className="right tabnum small">
                        {t.battery_pct != null ? `${Math.round(t.battery_pct)}%` : '—'}
                      </td>
                    </tr>
                  ))}
                  {tourists.length === 0 && (
                    <tr>
                      <td colSpan={6} className="empty">
                        No tourists registered yet.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <div className="stack">
          <div className="card">
            <div className="card-head">
              <h3>Live alert feed</h3>
              <button className="btn ghost sm" onClick={() => api.acknowledgeAll().then(load)}>
                Ack all
              </button>
            </div>
            <AlertList alerts={alerts} onAcknowledge={acknowledge} />
          </div>

          {selected && (
            <div className="card">
              <div className="card-head">
                <h3>{selected.full_name}</h3>
                <button className="btn ghost sm" onClick={() => setSelected(null)}>
                  Close
                </button>
              </div>

              {!detail ? (
                <div className="empty">Loading dossier…</div>
              ) : (
                <div className="stack" style={{ gap: 12 }}>
                  <div className="row">
                    <Badge level={selected.risk_level} />
                    <span className="small muted">Safety {selected.safety_score}/100</span>
                  </div>

                  <div className="small">
                    <div className="spread">
                      <span className="dim">Digital ID</span>
                      <span className="mono">{selected.digital_id?.slice(0, 13) || '—'}</span>
                    </div>
                    <div className="spread">
                      <span className="dim">Phone</span>
                      <span>{detail.tourist.phone || '—'}</span>
                    </div>
                    <div className="spread">
                      <span className="dim">Emergency contact</span>
                      <span>
                        {detail.tourist.profile?.emergency_contact_name || '—'}
                        {detail.tourist.profile?.emergency_contact_phone
                          ? ` · ${detail.tourist.profile.emergency_contact_phone}`
                          : ''}
                      </span>
                    </div>
                    <div className="spread">
                      <span className="dim">Blood group</span>
                      <span>{detail.tourist.profile?.blood_group || '—'}</span>
                    </div>
                  </div>

                  {detail.current_zones.length > 0 && (
                    <div>
                      <div className="dim small" style={{ marginBottom: 5 }}>
                        Inside zones
                      </div>
                      <div className="row" style={{ gap: 6 }}>
                        {detail.current_zones.map((z) => (
                          <span key={z.id} className="badge muted">
                            {z.name}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  <div>
                    <div className="dim small" style={{ marginBottom: 5 }}>
                      Nearest responders
                    </div>
                    {detail.nearest_services.slice(0, 3).map((s) => (
                      <div className="spread small" key={s.id}>
                        <span>{s.name}</span>
                        <span className="mono dim">{(s.distance_m / 1000).toFixed(2)} km</span>
                      </div>
                    ))}
                  </div>

                  <div>
                    <div className="dim small" style={{ marginBottom: 6 }}>
                      Recent alerts
                    </div>
                    <AlertList
                      alerts={detail.alerts.slice(0, 6)}
                      emptyText="No alerts for this tourist."
                    />
                  </div>
                </div>
              )}
            </div>
          )}

          {stats && (
            <div className="card">
              <div className="card-head">
                <h3>Risk distribution</h3>
                <span className="hint">latest reading per tourist</span>
              </div>
              {Object.entries(stats.risk_distribution).map(([level, count]) => {
                const total = Object.values(stats.risk_distribution).reduce((a, b) => a + b, 0)
                const pct = total ? (count / total) * 100 : 0
                return (
                  <div className="factor" key={level}>
                    <div className="factor-head">
                      <span className="name">{titleize(level)}</span>
                      <span className="pct">{count}</span>
                    </div>
                    <div className="bar">
                      <span
                        style={{ width: `${pct}%`, background: RISK_COLORS[level] }}
                      />
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
