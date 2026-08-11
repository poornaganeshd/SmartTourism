# Smart Tourist Safety Monitoring System

A real-time tourist safety platform that combines **GPS tracking**, **dynamic geo-fencing**,
**AI-based risk prediction**, **SOS emergency response** and **location-based emergency
services** into a single system with two front ends: a tourist safety app and an authority
control room.

> Department of Computer Science & Engineering, Chennai Institute of Technology (Autonomous)
> Project Review – I · Team: Vishnu Priya S (23CS248), Valluru Jyoshna (23CS241)
> Supervisor: Ms. Rajeshwari

---

## Quick start

```bash
./run.sh
```

That installs both halves, seeds demo data, and starts everything:

| Surface | URL |
|---|---|
| Web app | http://127.0.0.1:5173 |
| API | http://127.0.0.1:8000 |
| Interactive API docs | http://127.0.0.1:8000/docs |

Other commands: `./run.sh setup` (install only), `./run.sh seed` (reset demo data),
`./run.sh test` (backend test suite).

### Demo logins

| Role | Email | Password |
|---|---|---|
| Authority / control room | `officer@safety.gov` | `authority123` |
| Tourist | `vishnupriya@tourist.com` | `tourist123` |
| Tourist | `jyoshna@tourist.com` | `tourist123` |

The login screen has one-click buttons for each.

### Trying it end to end

1. Sign in as a **tourist**. The map opens in *Simulated* location mode.
2. Click **Harbour perimeter (restricted)**. The safety score collapses, a critical
   geo-fence alert fires, and the "Why this score" panel breaks down the model's reasoning.
3. Press **EMERGENCY SOS**.
4. In another browser (or a private window), sign in as the **authority**. The control room
   shows the tourist turning critical and the SOS arriving **live, without a refresh**.
5. Open **Emergencies**, select the incident, add notes and move it through
   *Acknowledged → Dispatched → Resolved*. The tourist's banner clears in real time.

---

## Architecture

```
┌────────────────────┐         ┌────────────────────┐
│  Tourist web app   │         │ Authority console  │
│  React + Leaflet   │         │  React + Leaflet   │
└─────────┬──────────┘         └─────────┬──────────┘
          │  REST + WebSocket             │
          └───────────────┬───────────────┘
                          ▼
              ┌───────────────────────┐
              │  FastAPI application  │
              │  JWT auth, role gates │
              └───────────┬───────────┘
                          ▼
   ┌──────────────────────────────────────────────┐
   │            Monitoring pipeline               │
   │  geo-fence eval → AI risk model → anomaly    │
   │  detection → alerting → live broadcast       │
   └──────────────────────┬───────────────────────┘
                          ▼
              ┌───────────────────────┐
              │  SQLite (SQLAlchemy)  │
              └───────────────────────┘
```

Every GPS ping runs the full pipeline in `backend/app/services/monitoring.py`:

1. **Geo-fence evaluation** — which virtual boundaries enclose the point (circle or polygon);
   entry/exit is diffed against stored occupancy so an alert fires once, not on every ping.
2. **Risk scoring** — the seven-feature context is assembled and scored by the AI model.
3. **Anomaly detection** — inactivity, prolonged stillness, implausible speed, route deviation.
4. **Persistence** — the ping is stored with its full explainable risk breakdown.
5. **Alerting and broadcast** — alerts are raised and pushed to every connected console.

---

## The AI risk model

A **logistic-regression classifier** (`backend/app/services/risk_engine.py`) estimates the
probability that a tourist's current situation escalates into a safety incident. It is
trained by batch gradient descent on a synthetic, rule-generated incident corpus and
persisted to `backend/risk_model.json`.

### Features

All seven are normalised to `[0, 1]`:

| Feature | Signal |
|---|---|
| `zone_risk` | Highest risk weight among the geo-fences containing the point |
| `night_factor` | Zero by day, ramping across the evening to a peak at 02:00 |
| `isolation` | Distance to the nearest hospital / police station / help desk |
| `speed_anomaly` | Deviation from normal tourist movement (stationary, or implausibly fast) |
| `inactivity` | Time elapsed since the previous location update |
| `route_deviation` | Distance strayed from the filed itinerary |
| `battery_risk` | Risk of losing contact, weighted quadratically as charge drops |

### Why it is trained rather than hand-tuned

The corpus is generated from a latent hazard function plus a night×isolation interaction the
linear model *cannot* represent, and labels are drawn as a **Bernoulli sample** of the true
probability rather than thresholded. That keeps the fitted model **calibrated** — the score
is a genuine likelihood suitable for display as a safety percentage, not a saturated 0/1
verdict — and forces the classifier to generalise. Recovered weights land close to the
latent ones (`zone_risk` 3.02 vs 3.10 ground truth), which is the check that training worked.

Because labels are stochastic, accuracy is capped well below 100% by design; **ROC AUC** is
the metric that matters for a ranked risk score. Both are reported live on the *AI Model*
page, alongside every learned weight and a what-if simulator.

### Score bands

| Level | Probability | Response |
|---|---|---|
| Safe | `< 0.28` | Routine monitoring |
| Caution | `0.28 – 0.50` | Safety guidance shown to the tourist |
| High | `0.50 – 0.75` | Warning alert raised to the control room |
| Critical | `≥ 0.75` | Critical alert, responder attention required |

Every prediction returns per-feature contributions, so the app can always answer
*"why is my score this?"* — visible in the tourist's **Why this score** panel and quoted in
the alert text sent to responders.

---

## Features by module

**Tourist app**
- Live map with all geo-fences, own position, movement trail and nearby services
- Safety score gauge with explainable risk-factor breakdown
- One-press SOS that captures position and snapshots the nearest responders
- Contextual safety guidance driven by the active risk factors
- Nearest hospitals, police, fire, help desks and shelters ranked by distance
- Trip planner — a filed itinerary enables route-deviation monitoring
- Digital Tourist ID and an emergency profile (contact, blood group, medical notes)
- Simulated location mode so the whole pipeline is demonstrable without real GPS

**Authority console**
- Live roster of every tourist, sorted by urgency (SOS first, then risk)
- Real-time map with risk-coloured tourist pins and all active zones
- Live alert feed with acknowledgement
- Full responder dossier per tourist: profile, emergency contacts, track, nearest units
- SOS incident console with an Open → Acknowledged → Dispatched → Resolved workflow
- Geo-fence management: draw circles or polygons on the map, arm/disable, delete
- AI model transparency page: weights, metrics, thresholds and a what-if simulator
- Aggregate statistics and a risk-grid heatmap endpoint

---

## Project layout

```
backend/
  app/
    main.py             FastAPI app, CORS, router registration
    config.py           Settings (env-driven, STS_ prefix)
    database.py         Engine, session factory, declarative base
    models.py           SQLAlchemy ORM models
    schemas.py          Pydantic request/response models
    security.py         bcrypt hashing + JWT issue/verify
    deps.py             Auth dependencies and role gates
    realtime.py         WebSocket connection hub (pub/sub)
    seed.py             Demo data loader
    services/
      geo.py            Haversine, point-in-circle, point-in-polygon
      geofence.py       Zone containment and risk resolution
      risk_engine.py    AI model: features, training, inference
      lbs.py            Location-based service lookup
      monitoring.py     The per-ping pipeline
    routers/            auth, tracking, zones, sos, alerts, services, trips,
                        dashboard, ws
  tests/                72 tests across geometry, model and API
frontend/
  src/
    api.js              Typed API client
    auth.jsx            Session context
    useLiveFeed.js      WebSocket subscription with reconnect backoff
    components/         MapView, gauges, badges, alert list
    pages/              Login, TouristApp, Trip, Dashboard, Incidents,
                        Zones, RiskModel
```

---

## API reference

All routes are prefixed `/api`. Authenticate with `Authorization: Bearer <token>`.

| Method | Route | Role | Purpose |
|---|---|---|---|
| POST | `/auth/register` | — | Create an account, issue a digital ID |
| POST | `/auth/login` | — | Exchange credentials for a JWT |
| GET | `/auth/me` | any | Current user + profile |
| PATCH | `/auth/me/profile` | tourist | Update the emergency profile |
| POST | `/tracking/ping` | tourist | Submit GPS, receive a full assessment |
| GET | `/tracking/history` | tourist | Own movement history |
| GET | `/tracking/history/{id}` | owner/authority | A tourist's track |
| GET | `/zones` | any | List geo-fences |
| GET | `/zones/at` | any | Fences enclosing a point |
| POST/PATCH/DELETE | `/zones` | authority | Manage geo-fences |
| POST | `/sos` | tourist | Raise an emergency |
| POST | `/sos/{id}/cancel` | tourist | Stand down own SOS |
| GET | `/sos/active` | authority | Open incidents |
| PATCH | `/sos/{id}` | authority | Advance incident status |
| GET | `/alerts` | any | Alert feed (tourists see only their own) |
| POST | `/alerts/{id}/acknowledge` | authority | Acknowledge an alert |
| GET | `/services/nearby` | any | Nearest emergency services |
| GET/POST | `/trips` | tourist | Itinerary planning |
| GET | `/dashboard/tourists` | authority | Live monitoring roster |
| GET | `/dashboard/stats` | authority | Aggregate statistics |
| GET | `/dashboard/tourists/{id}` | authority | Responder dossier |
| GET | `/dashboard/model/features` | authority | Live model weights and metrics |
| POST | `/dashboard/model/simulate` | authority | What-if risk prediction |
| POST | `/dashboard/model/retrain` | authority | Retrain and persist |
| GET | `/dashboard/heatmap` | authority | Risk aggregated per grid cell |
| WS | `/ws?token=<jwt>` | any | Live event stream |

### WebSocket events

Authorities receive all events; tourists receive only those addressed to them.

`connected` · `tourist.location` · `alert.new` · `alert.acknowledged` ·
`sos.new` · `sos.updated` · `zone.created` · `zone.updated` · `zone.deleted`

---

## Testing

```bash
./run.sh test
```

72 tests covering geometry (haversine, ray-casting including concave polygons and
degenerate input), the risk model (feature normalisation, weight recovery, calibration,
monotonicity, persistence round-trip) and the API (auth, role enforcement, geo-fence
entry/exit de-duplication, SOS lifecycle, route deviation, dashboard access control).

---

## Configuration

Copy `backend/.env.example` to `backend/.env`. Every key uses the `STS_` prefix —
`STS_SECRET_KEY`, `STS_DATABASE_URL`, `STS_INACTIVITY_THRESHOLD_MINUTES`,
`STS_ROUTE_DEVIATION_METRES`, `STS_ACCESS_TOKEN_EXPIRE_MINUTES`.

**Before deploying anywhere public, set `STS_SECRET_KEY`** — the default is a
development placeholder and anyone who knows it can mint valid tokens.

## Notes and limitations

- The map uses OpenStreetMap tiles, so the tile layer needs outbound internet access. All
  overlays (zones, tourists, tracks, service pins) are drawn client-side and render even
  when tiles do not.
- The risk model is trained on a **synthetic corpus**, not real incident data. It
  demonstrates the full ML pipeline — feature engineering, training, calibration,
  persistence, explainability, retraining — and would be retrained on real reports before
  any operational use.
- SQLite is the default store, which suits a single-node deployment. The WebSocket hub is
  likewise in-process; running multiple API workers would need a shared broker such as Redis.
