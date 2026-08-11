import { useEffect, useState } from 'react'
import { api } from '../api'
import { useAuth } from '../auth'
import MapView, { CHENNAI } from '../components/MapView'
import { Notice } from '../components/common'

export default function Trip() {
  const { user, refresh } = useAuth()

  const [trip, setTrip] = useState(null)
  const [zones, setZones] = useState([])
  const [destination, setDestination] = useState('')
  const [stops, setStops] = useState([])
  const [stopName, setStopName] = useState('')
  const [profile, setProfile] = useState({
    nationality: '',
    document_no: '',
    emergency_contact_name: '',
    emergency_contact_phone: '',
    blood_group: '',
    medical_notes: '',
  })

  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    Promise.all([api.activeTrip().catch(() => null), api.zones()])
      .then(([activeTrip, zoneList]) => {
        setTrip(activeTrip)
        setZones(zoneList)
      })
      .catch((err) => setError(err.message))
  }, [])

  useEffect(() => {
    if (user?.profile) {
      setProfile({
        nationality: user.profile.nationality || '',
        document_no: user.profile.document_no || '',
        emergency_contact_name: user.profile.emergency_contact_name || '',
        emergency_contact_phone: user.profile.emergency_contact_phone || '',
        blood_group: user.profile.blood_group || '',
        medical_notes: user.profile.medical_notes || '',
      })
    }
  }, [user])

  const addStop = ([lat, lng]) => {
    setStops((prev) => [
      ...prev,
      { name: stopName || `Stop ${prev.length + 1}`, lat, lng, day: prev.length + 1 },
    ])
    setStopName('')
  }

  const saveTrip = async (event) => {
    event.preventDefault()
    setBusy(true)
    setError('')
    setInfo('')
    try {
      const created = await api.createTrip({ destination, itinerary: stops })
      setTrip(created)
      setStops([])
      setDestination('')
      setInfo('Itinerary filed. Route deviation monitoring is now active.')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const saveProfile = async (event) => {
    event.preventDefault()
    setBusy(true)
    setError('')
    setInfo('')
    try {
      await api.updateProfile(profile)
      await refresh()
      setInfo('Safety profile updated.')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const setField = (key) => (event) => setProfile({ ...profile, [key]: event.target.value })

  const plannedMarkers = [
    ...(trip?.itinerary || []).map((s) => ({
      lat: s.lat,
      lng: s.lng,
      radius: 110,
      color: '#a78bfa',
      label: `Filed: ${s.name}`,
    })),
    ...stops.map((s) => ({
      lat: s.lat,
      lng: s.lng,
      radius: 110,
      color: '#22d3ee',
      label: `Draft: ${s.name}`,
    })),
  ]

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>My Trip &amp; Digital ID</h1>
          <p>
            A filed itinerary lets the system detect when you stray far from your plan and alert
            responders early.
          </p>
        </div>
      </div>

      <Notice kind="error">{error}</Notice>
      <Notice kind="success">{info}</Notice>

      <div className="split">
        <div className="stack">
          <MapView
            height={460}
            zoom={11}
            center={CHENNAI}
            zones={zones}
            markers={plannedMarkers}
            onMapClick={addStop}
          />

          {trip && (
            <div className="card">
              <div className="card-head">
                <h3>Active itinerary — {trip.destination}</h3>
                <span className="hint">{trip.itinerary.length} stops</span>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Stop</th>
                      <th>Coordinates</th>
                    </tr>
                  </thead>
                  <tbody>
                    {trip.itinerary.map((stop, i) => (
                      <tr key={i}>
                        <td className="mono">{i + 1}</td>
                        <td>{stop.name || `Stop ${i + 1}`}</td>
                        <td className="mono small">
                          {Number(stop.lat).toFixed(4)}, {Number(stop.lng).toFixed(4)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>

        <div className="stack">
          <div className="card">
            <div className="card-head">
              <h3>Digital Tourist ID</h3>
            </div>
            <div
              className="mono"
              style={{
                padding: '13px 15px',
                background: 'var(--bg-elevated)',
                borderRadius: 8,
                border: '1px solid var(--border)',
                wordBreak: 'break-all',
                fontSize: 13,
              }}
            >
              {user?.profile?.digital_id || 'Not issued'}
            </div>
            <p className="dim small" style={{ marginTop: 10, marginBottom: 0 }}>
              Quote this ID when contacting the tourist help desk or police.
            </p>
          </div>

          <div className="card">
            <div className="card-head">
              <h3>Plan a new trip</h3>
              <span className="hint">click the map to add stops</span>
            </div>
            <form onSubmit={saveTrip}>
              <div className="field">
                <label htmlFor="destination">Destination</label>
                <input
                  id="destination"
                  value={destination}
                  onChange={(e) => setDestination(e.target.value)}
                  placeholder="Chennai Heritage Circuit"
                  required
                  minLength={2}
                />
              </div>
              <div className="field">
                <label htmlFor="stopName">Next stop name</label>
                <input
                  id="stopName"
                  value={stopName}
                  onChange={(e) => setStopName(e.target.value)}
                  placeholder="Type a name, then click the map"
                />
              </div>

              {stops.length > 0 && (
                <div className="field">
                  <label>Draft stops ({stops.length})</label>
                  {stops.map((s, i) => (
                    <div className="spread small" key={i}>
                      <span>
                        {i + 1}. {s.name}
                      </span>
                      <span className="mono dim">
                        {s.lat.toFixed(3)}, {s.lng.toFixed(3)}
                      </span>
                    </div>
                  ))}
                  <button
                    type="button"
                    className="btn ghost sm"
                    style={{ marginTop: 8 }}
                    onClick={() => setStops([])}
                  >
                    Clear
                  </button>
                </div>
              )}

              <button
                className="btn primary block"
                type="submit"
                disabled={busy || stops.length === 0}
              >
                {busy ? 'Saving…' : 'File itinerary'}
              </button>
            </form>
          </div>

          <div className="card">
            <div className="card-head">
              <h3>Emergency profile</h3>
              <span className="hint">shown to responders</span>
            </div>
            <form onSubmit={saveProfile}>
              <div className="field-row">
                <div className="field">
                  <label htmlFor="nationality">Nationality</label>
                  <input
                    id="nationality"
                    value={profile.nationality}
                    onChange={setField('nationality')}
                  />
                </div>
                <div className="field">
                  <label htmlFor="blood">Blood group</label>
                  <input
                    id="blood"
                    value={profile.blood_group}
                    onChange={setField('blood_group')}
                    placeholder="O+"
                  />
                </div>
              </div>
              <div className="field">
                <label htmlFor="doc">Passport / ID number</label>
                <input
                  id="doc"
                  value={profile.document_no}
                  onChange={setField('document_no')}
                />
              </div>
              <div className="field-row">
                <div className="field">
                  <label htmlFor="ecn">Emergency contact</label>
                  <input
                    id="ecn"
                    value={profile.emergency_contact_name}
                    onChange={setField('emergency_contact_name')}
                  />
                </div>
                <div className="field">
                  <label htmlFor="ecp">Contact number</label>
                  <input
                    id="ecp"
                    value={profile.emergency_contact_phone}
                    onChange={setField('emergency_contact_phone')}
                  />
                </div>
              </div>
              <div className="field">
                <label htmlFor="med">Medical notes</label>
                <textarea
                  id="med"
                  value={profile.medical_notes}
                  onChange={setField('medical_notes')}
                  placeholder="Allergies, conditions, medication…"
                />
              </div>
              <button className="btn primary block" type="submit" disabled={busy}>
                {busy ? 'Saving…' : 'Save profile'}
              </button>
            </form>
          </div>
        </div>
      </div>
    </div>
  )
}
