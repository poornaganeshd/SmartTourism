import { NavLink, Navigate, Route, Routes, useNavigate } from 'react-router-dom'
import { AuthProvider, useAuth } from './auth'
import Login from './pages/Login'
import TouristApp from './pages/TouristApp'
import Dashboard from './pages/Dashboard'
import Incidents from './pages/Incidents'
import Zones from './pages/Zones'
import RiskModel from './pages/RiskModel'
import Trip from './pages/Trip'

const AUTHORITY_NAV = [
  { to: '/dashboard', label: 'Control Room' },
  { to: '/incidents', label: 'Emergencies' },
  { to: '/zones', label: 'Geo-Fences' },
  { to: '/model', label: 'AI Model' },
]

const TOURIST_NAV = [
  { to: '/app', label: 'My Safety' },
  { to: '/trip', label: 'My Trip' },
]

function TopBar() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const links = user?.role === 'authority' ? AUTHORITY_NAV : TOURIST_NAV

  return (
    <header className="topbar">
      <div className="brand">
        <div className="brand-mark">🛡</div>
        <div className="brand-text">
          <div>Smart Tourist Safety</div>
          <small>Monitoring &amp; Emergency Response</small>
        </div>
      </div>

      <nav className="nav">
        {links.map((link) => (
          <NavLink
            key={link.to}
            to={link.to}
            className={({ isActive }) => (isActive ? 'active' : '')}
          >
            {link.label}
          </NavLink>
        ))}
      </nav>

      <div className="topbar-right">
        <div className="user-chip">
          <strong>{user?.full_name}</strong>
          <span>{user?.role}</span>
        </div>
        <button
          className="btn ghost sm"
          onClick={() => {
            logout()
            navigate('/login', { replace: true })
          }}
        >
          Sign out
        </button>
      </div>
    </header>
  )
}

function Protected({ role, children }) {
  const { user, loading } = useAuth()
  if (loading) {
    return <div className="empty" style={{ paddingTop: 80 }}>Loading your console…</div>
  }
  if (!user) return <Navigate to="/login" replace />
  if (role && user.role !== role) {
    return <Navigate to={user.role === 'authority' ? '/dashboard' : '/app'} replace />
  }
  return (
    <div className="app-shell">
      <TopBar />
      {children}
    </div>
  )
}

function LandingRedirect() {
  const { user, loading } = useAuth()
  if (loading) return <div className="empty" style={{ paddingTop: 80 }}>Loading…</div>
  if (!user) return <Navigate to="/login" replace />
  return <Navigate to={user.role === 'authority' ? '/dashboard' : '/app'} replace />
}

export default function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route path="/login" element={<Login />} />

        <Route
          path="/app"
          element={
            <Protected role="tourist">
              <TouristApp />
            </Protected>
          }
        />
        <Route
          path="/trip"
          element={
            <Protected role="tourist">
              <Trip />
            </Protected>
          }
        />

        <Route
          path="/dashboard"
          element={
            <Protected role="authority">
              <Dashboard />
            </Protected>
          }
        />
        <Route
          path="/incidents"
          element={
            <Protected role="authority">
              <Incidents />
            </Protected>
          }
        />
        <Route
          path="/zones"
          element={
            <Protected role="authority">
              <Zones />
            </Protected>
          }
        />
        <Route
          path="/model"
          element={
            <Protected role="authority">
              <RiskModel />
            </Protected>
          }
        />

        <Route path="*" element={<LandingRedirect />} />
      </Routes>
    </AuthProvider>
  )
}
