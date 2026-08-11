import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import { useLiveFeed } from '../useLiveFeed'
import MapView from '../components/MapView'
import { Badge, LivePill, Notice, timeAgo, titleize } from '../components/common'

const STATUS_FLOW = ['open', 'acknowledged', 'dispatched', 'resolved']

const STATUS_BADGE = {
  open: 'critical',
  acknowledged: 'warning',
  dispatched: 'info',
  resolved: 'safe',
  cancelled: 'muted',
}

export default function Incidents() {
  const [incidents, setIncidents] = useState([])
  const [selected, setSelected] = useState(null)
  const [notes, setNotes] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try {
      setIncidents(await api.listSOS({ limit: 100 }))
      setError('')
    } catch (err) {
      setError(err.message)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const liveStatus = useLiveFeed(
    useCallback(
      (event) => {
        if (event.event === 'sos.new' || event.event === 'sos.updated') load()
      },
      [load],
    ),
  )

  const advance = async (incident, status) => {
    setBusy(true)
    try {
      const updated = await api.updateSOS(incident.id, {
        status,
        response_notes: notes || undefined,
      })
      setIncidents((prev) => prev.map((i) => (i.id === updated.id ? updated : i)))
      setSelected(updated)
      setNotes('')
      setError('')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const open = incidents.filter((i) => !['resolved', 'cancelled'].includes(i.status))
  const closed = incidents.filter((i) => ['resolved', 'cancelled'].includes(i.status))

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Emergency Response</h1>
          <p>
            {open.length} active incident{open.length === 1 ? '' : 's'} · {closed.length} closed
          </p>
        </div>
        <div className="row">
          <LivePill status={liveStatus} />
          <button className="btn" onClick={load}>
            Refresh
          </button>
        </div>
      </div>

      <Notice kind="error">{error}</Notice>

      <div className="split">
        <div className="stack">
          <div className="card">
            <div className="card-head">
              <h3>Active SOS incidents</h3>
              <span className="hint">newest first</span>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>#</th>
                    <th>Tourist</th>
                    <th>Status</th>
                    <th>Raised</th>
                    <th>Location</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {open.map((incident) => (
                    <tr
                      key={incident.id}
                      className="selectable row-alert"
                      onClick={() => setSelected(incident)}
                    >
                      <td className="mono">{incident.id}</td>
                      <td>
                        <div style={{ fontWeight: 600 }}>
                          {incident.tourist?.full_name || `Tourist ${incident.tourist_id}`}
                        </div>
                        <div className="dim" style={{ fontSize: 11.5 }}>
                          {incident.tourist?.phone || '—'}
                        </div>
                      </td>
                      <td>
                        <Badge level={STATUS_BADGE[incident.status]}>
                          {titleize(incident.status)}
                        </Badge>
                      </td>
                      <td className="small">{timeAgo(incident.created_at)}</td>
                      <td className="mono small">
                        {incident.lat.toFixed(4)}, {incident.lng.toFixed(4)}
                      </td>
                      <td className="right">
                        <button className="btn sm">Open</button>
                      </td>
                    </tr>
                  ))}
                  {open.length === 0 && (
                    <tr>
                      <td colSpan={6} className="empty">
                        No active emergencies. All clear.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {closed.length > 0 && (
            <div className="card">
              <div className="card-head">
                <h3>Closed incidents</h3>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Tourist</th>
                      <th>Outcome</th>
                      <th>Closed</th>
                      <th>Notes</th>
                    </tr>
                  </thead>
                  <tbody>
                    {closed.map((incident) => (
                      <tr key={incident.id}>
                        <td className="mono">{incident.id}</td>
                        <td>{incident.tourist?.full_name || incident.tourist_id}</td>
                        <td>
                          <Badge level={STATUS_BADGE[incident.status]}>
                            {titleize(incident.status)}
                          </Badge>
                        </td>
                        <td className="small">{timeAgo(incident.resolved_at)}</td>
                        <td className="small muted">{incident.response_notes || '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>

        <div className="stack">
          {selected ? (
            <>
              <div className="card">
                <div className="card-head">
                  <h3>Incident #{selected.id}</h3>
                  <Badge level={STATUS_BADGE[selected.status]}>
                    {titleize(selected.status)}
                  </Badge>
                </div>

                <div className="small stack" style={{ gap: 4 }}>
                  <div className="spread">
                    <span className="dim">Tourist</span>
                    <span>{selected.tourist?.full_name}</span>
                  </div>
                  <div className="spread">
                    <span className="dim">Phone</span>
                    <span>{selected.tourist?.phone || '—'}</span>
                  </div>
                  <div className="spread">
                    <span className="dim">Emergency contact</span>
                    <span>
                      {selected.tourist?.profile?.emergency_contact_phone || '—'}
                    </span>
                  </div>
                  <div className="spread">
                    <span className="dim">Blood group</span>
                    <span>{selected.tourist?.profile?.blood_group || '—'}</span>
                  </div>
                  <div className="spread">
                    <span className="dim">Raised</span>
                    <span>{timeAgo(selected.created_at)}</span>
                  </div>
                </div>

                {selected.message && (
                  <div className="notice info" style={{ marginTop: 12, marginBottom: 0 }}>
                    “{selected.message}”
                  </div>
                )}
              </div>

              <MapView
                height={280}
                zoom={14}
                center={[selected.lat, selected.lng]}
                recenterTo={[selected.lat, selected.lng]}
                showLegend={false}
                services={selected.nearest_services.map((s) => ({
                  ...s,
                  service_type: s.type,
                }))}
                markers={[
                  {
                    lat: selected.lat,
                    lng: selected.lng,
                    radius: 120,
                    color: '#f43f5e',
                    label: 'SOS location',
                  },
                ]}
              />

              <div className="card">
                <div className="card-head">
                  <h3>Nearest responders</h3>
                </div>
                {selected.nearest_services.map((svc) => (
                  <div className="spread small" key={svc.id} style={{ marginBottom: 6 }}>
                    <div>
                      <div>{svc.name}</div>
                      <div className="dim" style={{ fontSize: 11.5 }}>
                        {titleize(svc.type)} {svc.phone && `· ☎ ${svc.phone}`}
                      </div>
                    </div>
                    <span className="mono dim nowrap">
                      {(svc.distance_m / 1000).toFixed(2)} km
                    </span>
                  </div>
                ))}
              </div>

              {!['resolved', 'cancelled'].includes(selected.status) && (
                <div className="card">
                  <div className="card-head">
                    <h3>Response action</h3>
                  </div>
                  <div className="field">
                    <label htmlFor="notes">Response notes</label>
                    <textarea
                      id="notes"
                      value={notes}
                      onChange={(e) => setNotes(e.target.value)}
                      placeholder="Unit dispatched, ETA 8 minutes…"
                    />
                  </div>
                  <div className="row">
                    {STATUS_FLOW.filter((s) => s !== selected.status).map((status) => (
                      <button
                        key={status}
                        className={`btn ${status === 'resolved' ? 'primary' : ''}`}
                        onClick={() => advance(selected, status)}
                        disabled={busy}
                      >
                        {titleize(status)}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </>
          ) : (
            <div className="card">
              <div className="empty">Select an incident to see the response console.</div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
