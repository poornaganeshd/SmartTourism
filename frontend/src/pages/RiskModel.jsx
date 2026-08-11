import { useEffect, useState } from 'react'
import { api } from '../api'
import MapView, { CHENNAI } from '../components/MapView'
import { Badge, FactorBars, Notice, RiskGauge, Stat, titleize } from '../components/common'

export default function RiskModel() {
  const [model, setModel] = useState(null)
  const [zones, setZones] = useState([])
  const [sim, setSim] = useState({
    lat: 13.22,
    lng: 80.32,
    hour: 2,
    speed_kmh: 0,
    battery_pct: 15,
    minutes_since_last_ping: 20,
  })
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    Promise.all([api.modelFeatures(), api.zones()])
      .then(([features, zoneList]) => {
        setModel(features)
        setZones(zoneList)
      })
      .catch((err) => setError(err.message))
  }, [])

  const run = async (override) => {
    const payload = { ...sim, ...override }
    setBusy(true)
    try {
      setResult(await api.simulateRisk(payload))
      setError('')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const retrain = async () => {
    setBusy(true)
    try {
      await api.retrainModel()
      setModel(await api.modelFeatures())
      setError('')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const set = (key) => (event) => {
    const value = Number(event.target.value)
    setSim((s) => ({ ...s, [key]: value }))
  }

  const maxWeight = Math.max(...(model?.features?.map((f) => Math.abs(f.weight)) || [1]))

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>AI Risk Model</h1>
          <p>
            Logistic-regression classifier predicting the probability that a tourist's current
            situation escalates into a safety incident.
          </p>
        </div>
        <button className="btn" onClick={retrain} disabled={busy}>
          {busy ? 'Working…' : 'Retrain model'}
        </button>
      </div>

      <Notice kind="error">{error}</Notice>

      <div className="grid stat-grid" style={{ marginBottom: 16 }}>
        <Stat label="Training samples" value={model?.training_samples ?? '—'} sub="synthetic corpus" />
        <Stat
          label="Accuracy"
          value={model ? `${(model.accuracy * 100).toFixed(1)}%` : '—'}
          sub="at 0.5 threshold"
        />
        <Stat
          label="ROC AUC"
          value={model ? model.auc.toFixed(3) : '—'}
          sub="ranking quality"
        />
        <Stat label="Features" value={model?.features?.length ?? '—'} sub="normalised 0–1" />
        <Stat label="Bias" value={model ? model.bias.toFixed(2) : '—'} sub="intercept term" />
      </div>

      <div className="split-wide">
        <div className="stack">
          <div className="card">
            <div className="card-head">
              <h3>Learned feature weights</h3>
              <span className="hint">higher weight = stronger risk driver</span>
            </div>
            {model?.features?.map((f) => (
              <div className="factor" key={f.name}>
                <div className="factor-head">
                  <span className="name">{titleize(f.name)}</span>
                  <span className="pct">{f.weight.toFixed(3)}</span>
                </div>
                <div className="bar">
                  <span style={{ width: `${(Math.abs(f.weight) / maxWeight) * 100}%` }} />
                </div>
                <div className="dim" style={{ fontSize: 11.5, marginTop: 3 }}>
                  {f.label}
                </div>
              </div>
            ))}
          </div>

          <div className="card">
            <div className="card-head">
              <h3>Risk thresholds</h3>
              <span className="hint">score → level</span>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Level</th>
                    <th>Risk probability</th>
                    <th>Response</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td><Badge level="safe" /></td>
                    <td className="mono">&lt; 0.28</td>
                    <td className="small muted">Routine monitoring only</td>
                  </tr>
                  <tr>
                    <td><Badge level="caution" /></td>
                    <td className="mono">0.28 – 0.50</td>
                    <td className="small muted">Safety guidance shown to the tourist</td>
                  </tr>
                  <tr>
                    <td><Badge level="high" /></td>
                    <td className="mono">0.50 – 0.75</td>
                    <td className="small muted">Warning alert raised to the control room</td>
                  </tr>
                  <tr>
                    <td><Badge level="critical" /></td>
                    <td className="mono">&ge; 0.75</td>
                    <td className="small muted">Critical alert, responder attention required</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <div className="stack">
          <div className="card">
            <div className="card-head">
              <h3>What-if simulator</h3>
              <span className="hint">click the map to move the test point</span>
            </div>

            <div className="field-row">
              <div className="field">
                <label>Hour of day: {sim.hour}:00</label>
                <input type="range" min="0" max="23" value={sim.hour} onChange={set('hour')} />
              </div>
              <div className="field">
                <label>Battery: {sim.battery_pct}%</label>
                <input
                  type="range"
                  min="0"
                  max="100"
                  value={sim.battery_pct}
                  onChange={set('battery_pct')}
                />
              </div>
            </div>

            <div className="field-row">
              <div className="field">
                <label>Speed: {sim.speed_kmh} km/h</label>
                <input
                  type="range"
                  min="0"
                  max="120"
                  value={sim.speed_kmh}
                  onChange={set('speed_kmh')}
                />
              </div>
              <div className="field">
                <label>Silence: {sim.minutes_since_last_ping} min</label>
                <input
                  type="range"
                  min="0"
                  max="60"
                  value={sim.minutes_since_last_ping}
                  onChange={set('minutes_since_last_ping')}
                />
              </div>
            </div>

            <button className="btn primary block" onClick={() => run()} disabled={busy}>
              Run prediction
            </button>
          </div>

          {result && (
            <div className="card">
              <div className="card-head">
                <h3>Prediction</h3>
                <Badge level={result.level} />
              </div>
              <div className="gauge">
                <RiskGauge safetyScore={result.safety_score} level={result.level} />
                <div>
                  <div className="small muted">Risk probability</div>
                  <div style={{ fontSize: 22, fontWeight: 700 }} className="tabnum">
                    {(result.score * 100).toFixed(1)}%
                  </div>
                  <div className="small dim" style={{ marginTop: 6 }}>
                    {result.zones.length
                      ? result.zones.map((z) => z.name).join(', ')
                      : 'No zone at this point'}
                  </div>
                </div>
              </div>
              <div style={{ marginTop: 16 }}>
                <FactorBars factors={result.top_factors} />
              </div>
            </div>
          )}

          <MapView
            height={300}
            zoom={11}
            center={CHENNAI}
            zones={zones}
            showLegend={false}
            markers={[
              { lat: sim.lat, lng: sim.lng, radius: 150, color: '#22d3ee', label: 'Test point' },
            ]}
            onMapClick={([lat, lng]) => {
              setSim((s) => ({ ...s, lat, lng }))
              run({ lat, lng })
            }}
          />
        </div>
      </div>
    </div>
  )
}
