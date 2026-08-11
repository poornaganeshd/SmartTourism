import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../auth'
import { Notice } from '../components/common'

const DEMO_ACCOUNTS = [
  { label: 'Authority — Control Room', email: 'officer@safety.gov', password: 'authority123' },
  { label: 'Tourist — Vishnu Priya S', email: 'vishnupriya@tourist.com', password: 'tourist123' },
  { label: 'Tourist — Valluru Jyoshna', email: 'jyoshna@tourist.com', password: 'tourist123' },
]

export default function Login() {
  const { login, register } = useAuth()
  const navigate = useNavigate()

  const [mode, setMode] = useState('login')
  const [form, setForm] = useState({
    email: '',
    password: '',
    full_name: '',
    phone: '',
    role: 'tourist',
    nationality: '',
    emergency_contact_name: '',
    emergency_contact_phone: '',
  })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const set = (key) => (event) => setForm({ ...form, [key]: event.target.value })

  const submit = async (event) => {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      const user =
        mode === 'login'
          ? await login(form.email, form.password)
          : await register(form)
      navigate(user.role === 'authority' ? '/dashboard' : '/app', { replace: true })
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const useDemo = async (account) => {
    setError('')
    setBusy(true)
    try {
      const user = await login(account.email, account.password)
      navigate(user.role === 'authority' ? '/dashboard' : '/app', { replace: true })
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth-screen">
      <div className="auth-card">
        <div className="brand" style={{ marginBottom: 18 }}>
          <div className="brand-mark">🛡</div>
          <div className="brand-text">
            <div>Smart Tourist Safety</div>
            <small>Monitoring &amp; Emergency Response</small>
          </div>
        </div>

        <div className="tab-row">
          <button className={mode === 'login' ? 'active' : ''} onClick={() => setMode('login')}>
            Sign in
          </button>
          <button
            className={mode === 'register' ? 'active' : ''}
            onClick={() => setMode('register')}
          >
            Create account
          </button>
        </div>

        <h1>{mode === 'login' ? 'Welcome back' : 'Register for safety monitoring'}</h1>
        <p className="sub">
          {mode === 'login'
            ? 'Sign in to continue to your safety console.'
            : 'Your digital tourist ID is issued as soon as you register.'}
        </p>

        <Notice kind="error">{error}</Notice>

        <form onSubmit={submit}>
          {mode === 'register' && (
            <>
              <div className="field">
                <label htmlFor="full_name">Full name</label>
                <input
                  id="full_name"
                  value={form.full_name}
                  onChange={set('full_name')}
                  placeholder="Your name as on your ID"
                  required
                  minLength={2}
                />
              </div>
              <div className="field-row">
                <div className="field">
                  <label htmlFor="phone">Phone</label>
                  <input
                    id="phone"
                    value={form.phone}
                    onChange={set('phone')}
                    placeholder="+91-98400-00000"
                  />
                </div>
                <div className="field">
                  <label htmlFor="role">Account type</label>
                  <select id="role" value={form.role} onChange={set('role')}>
                    <option value="tourist">Tourist</option>
                    <option value="authority">Authority / Control room</option>
                  </select>
                </div>
              </div>
              {form.role === 'tourist' && (
                <>
                  <div className="field">
                    <label htmlFor="nationality">Nationality</label>
                    <input
                      id="nationality"
                      value={form.nationality}
                      onChange={set('nationality')}
                      placeholder="India"
                    />
                  </div>
                  <div className="field-row">
                    <div className="field">
                      <label htmlFor="ec_name">Emergency contact</label>
                      <input
                        id="ec_name"
                        value={form.emergency_contact_name}
                        onChange={set('emergency_contact_name')}
                        placeholder="Name"
                      />
                    </div>
                    <div className="field">
                      <label htmlFor="ec_phone">Contact number</label>
                      <input
                        id="ec_phone"
                        value={form.emergency_contact_phone}
                        onChange={set('emergency_contact_phone')}
                        placeholder="+91-..."
                      />
                    </div>
                  </div>
                </>
              )}
            </>
          )}

          <div className="field">
            <label htmlFor="email">Email</label>
            <input
              id="email"
              type="email"
              value={form.email}
              onChange={set('email')}
              placeholder="you@example.com"
              required
              autoComplete="username"
            />
          </div>

          <div className="field">
            <label htmlFor="password">Password</label>
            <input
              id="password"
              type="password"
              value={form.password}
              onChange={set('password')}
              placeholder="At least 6 characters"
              required
              minLength={6}
              autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
            />
          </div>

          <button className="btn primary block" type="submit" disabled={busy}>
            {busy ? 'Please wait…' : mode === 'login' ? 'Sign in' : 'Create account'}
          </button>
        </form>

        {mode === 'login' && (
          <div className="demo-creds">
            <strong>Demo accounts</strong>
            {DEMO_ACCOUNTS.map((account) => (
              <button key={account.email} onClick={() => useDemo(account)} disabled={busy}>
                <span>{account.label}</span>
                <span className="mono">{account.password}</span>
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
