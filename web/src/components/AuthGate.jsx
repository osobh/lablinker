import { useEffect, useState } from 'react'
import { authInfo, login, logout } from '../lib/api'

// Shows a login form when the API requires one. The name you give is baked into a signed session,
// and every approval is recorded under it; nobody can approve "as" someone else.
export default function AuthGate({ children }) {
  const [me, setMe] = useState(undefined)
  const [name, setName] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const refresh = () => authInfo().then(setMe).catch(() => setMe({ required: true, name: null }))
  useEffect(() => { refresh() }, [])

  async function submit(e) {
    e.preventDefault(); setBusy(true); setError('')
    try { await login(name, password); await refresh() } catch (err) { setError(err.message) } finally { setBusy(false) }
  }

  if (me === undefined) return null
  if (me.required && !me.name) {
    return (
      <main className="min-h-screen grid place-items-center bg-paper px-4">
        <form onSubmit={submit} className="w-full max-w-sm rounded-slide border border-rule bg-slide p-6 shadow-sm">
          <h1 className="text-lg font-semibold">Lab Linker</h1>
          <p className="mt-1 text-sm text-ink-muted">Sign in. Your name is recorded on every approval you make.</p>
          <label className="mt-4 block text-sm">Your name
            <input className="mt-1 w-full rounded-md border border-rule bg-paper px-3 py-2" value={name} onChange={(e) => setName(e.target.value)} autoFocus autoComplete="name" />
          </label>
          <label className="mt-3 block text-sm">Lab password
            <input type="password" className="mt-1 w-full rounded-md border border-rule bg-paper px-3 py-2" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
          </label>
          {error && <p role="alert" className="mt-3 text-sm text-alert">{error}</p>}
          <button className="btn-primary mt-4 w-full justify-center" disabled={busy || !name.trim() || !password}>Sign in</button>
        </form>
      </main>
    )
  }
  return children({ me, signOut: () => { logout(); setMe(undefined); refresh() } })
}
