export const RISK_COLORS = {
  safe: '#22c55e',
  caution: '#facc15',
  high: '#fb923c',
  critical: '#f43f5e',
}

export const ZONE_COLORS = {
  safe: '#22c55e',
  tourist_spot: '#22d3ee',
  caution: '#facc15',
  high_risk: '#fb923c',
  restricted: '#f43f5e',
}

export const SERVICE_ICONS = {
  hospital: '🏥',
  police: '🚓',
  fire: '🚒',
  tourist_helpdesk: 'ℹ️',
  embassy: '🏛️',
  shelter: '🏠',
}

export const titleize = (value = '') =>
  value.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())

export function timeAgo(iso) {
  if (!iso) return 'never'
  // Timestamps arrive as naive UTC from SQLite; mark them so Date parses as UTC.
  const stamp = /Z|[+-]\d{2}:\d{2}$/.test(iso) ? iso : `${iso}Z`
  const seconds = Math.floor((Date.now() - new Date(stamp).getTime()) / 1000)
  if (Number.isNaN(seconds)) return '—'
  if (seconds < 10) return 'just now'
  if (seconds < 60) return `${seconds}s ago`
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`
  return `${Math.floor(seconds / 86400)}d ago`
}

export function Badge({ level, children }) {
  return (
    <span className={`badge ${level}`}>
      <i className="dot" />
      {children ?? titleize(level)}
    </span>
  )
}

export function Stat({ label, value, sub, color }) {
  return (
    <div className="stat">
      <div className="label">{label}</div>
      <div className="value" style={color ? { color } : undefined}>
        {value}
      </div>
      {sub && <div className="sub">{sub}</div>}
    </div>
  )
}

export function Notice({ kind = 'info', children }) {
  if (!children) return null
  return <div className={`notice ${kind}`}>{children}</div>
}

export function LivePill({ status }) {
  const label = { live: 'Live', reconnecting: 'Reconnecting', connecting: 'Connecting' }[status]
  const cls = status === 'live' ? '' : status === 'reconnecting' ? 'offline' : 'connecting'
  return (
    <span className={`live-pill ${cls}`}>
      <i className="dot" />
      {label || 'Offline'}
    </span>
  )
}

/** Circular safety-score gauge (0-100, higher is safer). */
export function RiskGauge({ safetyScore = 100, level = 'safe', size = 116 }) {
  const radius = size / 2 - 8
  const circumference = 2 * Math.PI * radius
  const pct = Math.max(0, Math.min(100, safetyScore))
  const color = RISK_COLORS[level] || RISK_COLORS.safe

  return (
    <div className="gauge-ring" style={{ width: size, height: size }}>
      <svg width={size} height={size}>
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="#1d2d48"
          strokeWidth="9"
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={color}
          strokeWidth="9"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={circumference * (1 - pct / 100)}
          style={{ transition: 'stroke-dashoffset 0.6s ease, stroke 0.4s' }}
        />
      </svg>
      <div className="gauge-center">
        <div>
          <div className="num" style={{ color }}>
            {pct}
          </div>
          <div className="cap">Safety</div>
        </div>
      </div>
    </div>
  )
}

export function FactorBars({ factors = [] }) {
  if (!factors.length) {
    return <p className="dim small">No elevated risk factors detected.</p>
  }
  return (
    <div>
      {factors.map((f) => (
        <div className="factor" key={f.feature}>
          <div className="factor-head">
            <span className="name">{titleize(f.feature)}</span>
            <span className="pct">{f.contribution_pct}%</span>
          </div>
          <div className="bar">
            <span style={{ width: `${Math.min(100, f.contribution_pct)}%` }} />
          </div>
          <div className="dim" style={{ fontSize: 11.5, marginTop: 3 }}>
            {f.label}
          </div>
        </div>
      ))}
    </div>
  )
}

export function AlertList({ alerts = [], onAcknowledge, emptyText = 'No alerts yet.' }) {
  if (!alerts.length) return <div className="empty">{emptyText}</div>
  return (
    <div className="alert-list">
      {alerts.map((alert) => (
        <div
          key={alert.id}
          className={`alert-item ${alert.severity} ${alert.acknowledged ? 'ack' : ''}`}
        >
          <div className="alert-body">
            <div className="msg">{alert.message}</div>
            <div className="alert-meta">
              <Badge level={alert.severity} />
              <span>{titleize(alert.alert_type)}</span>
              <span>·</span>
              <span>{timeAgo(alert.created_at)}</span>
              {alert.acknowledged && <span>· acknowledged</span>}
            </div>
          </div>
          {onAcknowledge && !alert.acknowledged && (
            <button className="btn ghost sm" onClick={() => onAcknowledge(alert.id)}>
              Ack
            </button>
          )}
        </div>
      ))}
    </div>
  )
}
