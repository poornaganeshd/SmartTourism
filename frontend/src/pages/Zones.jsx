import { useEffect, useState } from 'react'
import { api } from '../api'
import MapView, { CHENNAI } from '../components/MapView'
import { Badge, Notice, ZONE_COLORS, titleize } from '../components/common'

const CATEGORIES = ['safe', 'tourist_spot', 'caution', 'high_risk', 'restricted']

const BLANK = {
  name: '',
  description: '',
  category: 'caution',
  shape: 'circle',
  center_lat: '',
  center_lng: '',
  radius_m: 800,
}

export default function Zones() {
  const [zones, setZones] = useState([])
  const [form, setForm] = useState(BLANK)
  const [vertices, setVertices] = useState([])
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [busy, setBusy] = useState(false)

  const load = async () => {
    try {
      setZones(await api.zones({ active_only: false }))
    } catch (err) {
      setError(err.message)
    }
  }

  useEffect(() => {
    load()
  }, [])

  const set = (key) => (event) => setForm({ ...form, [key]: event.target.value })

  const handleMapClick = ([lat, lng]) => {
    if (form.shape === 'circle') {
      setForm((f) => ({ ...f, center_lat: lat.toFixed(5), center_lng: lng.toFixed(5) }))
    } else {
      setVertices((v) => [...v, [lat, lng]])
    }
  }

  const submit = async (event) => {
    event.preventDefault()
    setError('')
    setInfo('')
    setBusy(true)
    try {
      const payload = {
        name: form.name,
        description: form.description || null,
        category: form.category,
        shape: form.shape,
      }
      if (form.shape === 'circle') {
        payload.center_lat = Number(form.center_lat)
        payload.center_lng = Number(form.center_lng)
        payload.radius_m = Number(form.radius_m)
      } else {
        payload.polygon = vertices
      }

      const created = await api.createZone(payload)
      setZones((prev) => [...prev, created])
      setForm(BLANK)
      setVertices([])
      setInfo(`Geo-fence “${created.name}” is now armed.`)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const toggle = async (zone) => {
    try {
      const updated = await api.updateZone(zone.id, { is_active: !zone.is_active })
      setZones((prev) => prev.map((z) => (z.id === zone.id ? updated : z)))
    } catch (err) {
      setError(err.message)
    }
  }

  const remove = async (zone) => {
    if (!window.confirm(`Delete the geo-fence “${zone.name}”?`)) return
    try {
      await api.deleteZone(zone.id)
      setZones((prev) => prev.filter((z) => z.id !== zone.id))
      setInfo(`Deleted “${zone.name}”.`)
    } catch (err) {
      setError(err.message)
    }
  }

  // Show the in-progress shape on the map alongside the saved fences.
  const draft = []
  if (form.shape === 'circle' && form.center_lat && form.center_lng) {
    draft.push({
      id: 'draft',
      name: form.name || 'New zone',
      category: form.category,
      shape: 'circle',
      risk_weight: 0.5,
      center_lat: Number(form.center_lat),
      center_lng: Number(form.center_lng),
      radius_m: Number(form.radius_m) || 500,
    })
  } else if (form.shape === 'polygon' && vertices.length >= 3) {
    draft.push({
      id: 'draft',
      name: form.name || 'New zone',
      category: form.category,
      shape: 'polygon',
      risk_weight: 0.5,
      polygon: vertices,
    })
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Geo-Fence Management</h1>
          <p>Define the virtual boundaries that drive entry alerts and the AI risk score.</p>
        </div>
      </div>

      <Notice kind="error">{error}</Notice>
      <Notice kind="success">{info}</Notice>

      <div className="split">
        <div className="stack">
          <MapView
            height={520}
            zoom={11}
            center={CHENNAI}
            zones={[...zones.filter((z) => z.is_active), ...draft]}
            markers={
              form.shape === 'polygon'
                ? vertices.map((v, i) => ({
                    lat: v[0],
                    lng: v[1],
                    radius: 45,
                    color: '#a78bfa',
                    label: `Vertex ${i + 1}`,
                  }))
                : []
            }
            onMapClick={handleMapClick}
          />

          <div className="card">
            <div className="card-head">
              <h3>All geo-fences</h3>
              <span className="hint">{zones.length} defined</span>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Zone</th>
                    <th>Category</th>
                    <th className="right">Risk</th>
                    <th>Shape</th>
                    <th>Status</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {zones.map((zone) => (
                    <tr key={zone.id}>
                      <td>
                        <div className="row" style={{ gap: 8 }}>
                          <i
                            className="legend-swatch"
                            style={{ background: ZONE_COLORS[zone.category] }}
                          />
                          <div>
                            <div style={{ fontWeight: 600 }}>{zone.name}</div>
                            {zone.description && (
                              <div className="dim" style={{ fontSize: 11.5 }}>
                                {zone.description}
                              </div>
                            )}
                          </div>
                        </div>
                      </td>
                      <td className="small">{titleize(zone.category)}</td>
                      <td className="right tabnum">{(zone.risk_weight * 100).toFixed(0)}%</td>
                      <td className="small muted">
                        {zone.shape === 'circle'
                          ? `${(zone.radius_m / 1000).toFixed(1)} km radius`
                          : `${zone.polygon?.length || 0} vertices`}
                      </td>
                      <td>
                        <Badge level={zone.is_active ? 'safe' : 'muted'}>
                          {zone.is_active ? 'Armed' : 'Disabled'}
                        </Badge>
                      </td>
                      <td className="right nowrap">
                        <button className="btn ghost sm" onClick={() => toggle(zone)}>
                          {zone.is_active ? 'Disable' : 'Arm'}
                        </button>{' '}
                        <button className="btn ghost sm" onClick={() => remove(zone)}>
                          Delete
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <div className="card">
          <div className="card-head">
            <h3>Create a geo-fence</h3>
            <span className="hint">
              {form.shape === 'circle' ? 'click map to set centre' : 'click map to add vertices'}
            </span>
          </div>

          <form onSubmit={submit}>
            <div className="field">
              <label htmlFor="name">Zone name</label>
              <input
                id="name"
                value={form.name}
                onChange={set('name')}
                placeholder="e.g. Old Quarry Trail"
                required
                minLength={2}
              />
            </div>

            <div className="field">
              <label htmlFor="description">Description</label>
              <textarea
                id="description"
                value={form.description}
                onChange={set('description')}
                placeholder="Why is this area flagged?"
              />
            </div>

            <div className="field-row">
              <div className="field">
                <label htmlFor="category">Category</label>
                <select id="category" value={form.category} onChange={set('category')}>
                  {CATEGORIES.map((c) => (
                    <option key={c} value={c}>
                      {titleize(c)}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="shape">Shape</label>
                <select
                  id="shape"
                  value={form.shape}
                  onChange={(e) => {
                    setForm({ ...form, shape: e.target.value })
                    setVertices([])
                  }}
                >
                  <option value="circle">Circle</option>
                  <option value="polygon">Polygon</option>
                </select>
              </div>
            </div>

            {form.shape === 'circle' ? (
              <>
                <div className="field-row">
                  <div className="field">
                    <label htmlFor="lat">Centre latitude</label>
                    <input
                      id="lat"
                      value={form.center_lat}
                      onChange={set('center_lat')}
                      placeholder="13.08270"
                      required
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="lng">Centre longitude</label>
                    <input
                      id="lng"
                      value={form.center_lng}
                      onChange={set('center_lng')}
                      placeholder="80.27070"
                      required
                    />
                  </div>
                </div>
                <div className="field">
                  <label htmlFor="radius">Radius: {form.radius_m} m</label>
                  <input
                    id="radius"
                    type="range"
                    min="100"
                    max="5000"
                    step="50"
                    value={form.radius_m}
                    onChange={set('radius_m')}
                  />
                </div>
              </>
            ) : (
              <div className="field">
                <label>Vertices ({vertices.length})</label>
                <div className="small muted" style={{ marginBottom: 8 }}>
                  {vertices.length < 3
                    ? `Click the map to add at least ${3 - vertices.length} more point(s).`
                    : 'Polygon ready.'}
                </div>
                {vertices.length > 0 && (
                  <button
                    type="button"
                    className="btn ghost sm"
                    onClick={() => setVertices([])}
                  >
                    Clear vertices
                  </button>
                )}
              </div>
            )}

            <button
              className="btn primary block"
              type="submit"
              disabled={busy || (form.shape === 'polygon' && vertices.length < 3)}
            >
              {busy ? 'Saving…' : 'Create geo-fence'}
            </button>
          </form>
        </div>
      </div>
    </div>
  )
}
