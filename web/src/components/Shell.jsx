import { useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { ChevronLeft, ChevronRight, RotateCcw } from 'lucide-react'
import { post } from '../lib/api'
import { useLive } from '../lib/live'
import ActivityTray from './ActivityTray'

export const STEPS = [
  { path: '/upload', n: 1, title: 'Upload', hint: 'Messy files from Site B' },
  { path: '/process', n: 2, title: 'Sort, connect, check', hint: 'The helpers go to work' },
  { path: '/agents', n: 3, title: 'Meet the helpers', hint: 'Who does what' },
  { path: '/talk', n: 4, title: 'Ask questions', hint: 'In plain English' },
  { path: '/collaborate', n: 5, title: 'Re-run it safely', hint: 'Originals stay untouched' },
]

function Mark() {
  return (
    <svg width="26" height="26" viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="6" fill="#172033" />
      <circle cx="11" cy="13" r="4" fill="#2FA866" />
      <circle cx="21" cy="19" r="4" fill="#2FA866" />
      <path d="M11 13L21 19" stroke="#FAFBFB" strokeWidth="2" />
    </svg>
  )
}

function StatusDot({ ok, label, title }) {
  return (
    <span className="flex items-center gap-1.5 text-xs text-ink-muted" title={title}>
      <span className={`h-2 w-2 rounded-full ${ok ? 'bg-gfp' : 'bg-ink-faint'}`} aria-hidden="true" />
      {label}
    </span>
  )
}

export default function Shell({ signOut }) {
  const { status, connected, actor, setActor, loginRequired } = useLive()
  const [resetting, setResetting] = useState(false)
  const location = useLocation()
  const navigate = useNavigate()
  const index = STEPS.findIndex((s) => s.path === location.pathname)
  const oc = status?.openclaw

  async function reset() {
    if (!window.confirm('Start over? This clears Site B and every decision, and puts Site A back as it was.')) return
    setResetting(true)
    try { await post('/demo/reset'); navigate('/') } finally { setResetting(false) }
  }

  return (
    <div className="min-h-screen flex flex-col">
      <header className="h-14 shrink-0 border-b border-rule bg-slide/80 backdrop-blur sticky top-0 z-30">
        <div className="h-full px-5 flex items-center gap-6">
          <NavLink to="/" className="flex items-center gap-2.5 font-semibold tracking-tight text-[1.05rem]">
            <Mark /> Lab Linker
          </NavLink>
          <div className="hidden md:flex items-center gap-4 ml-2">
            <StatusDot ok={connected} label={connected ? 'Live' : 'Connecting'} title="Live event stream from the API" />
            <StatusDot
              ok={oc?.reachable}
              label={oc?.reachable ? 'OpenClaw connected' : oc?.configured ? 'OpenClaw unreachable' : 'OpenClaw: built-in helper'}
              title={oc?.reachable ? `Agents: ${oc.agent}` : 'Without OpenClaw, a built-in helper answers using the same tools'}
            />
            {status && (
              <span className="text-xs text-ink-muted">
                {status.experiments} {status.experiments === 1 ? 'experiment' : 'experiments'}, {status.nodes} items mapped, {status.open_flags} waiting for a person
              </span>
            )}
          </div>
          <div className="ml-auto flex items-center gap-3">
            {loginRequired ? (
              <span className="flex items-center gap-2 text-xs text-ink-muted">
                Signed in as <span className="text-sm font-medium text-ink">{actor}</span>
                <button onClick={signOut} className="underline hover:text-ink">Sign out</button>
              </span>
            ) : (
              <label className="flex items-center gap-2 text-xs text-ink-muted">
                Acting as
                <input
                  value={actor}
                  onChange={(e) => setActor(e.target.value)}
                  className="w-28 rounded-md border border-rule bg-slide px-2 py-1 text-sm text-ink"
                  aria-label="Your name, recorded on approvals"
                />
              </label>
            )}
            <button onClick={reset} disabled={resetting} className="btn-quiet py-1.5 text-xs" title="Clear Site B and put Site A back">
              <RotateCcw size={14} /> {resetting ? 'Resetting' : 'Start over'}
            </button>
          </div>
        </div>
      </header>

      <div className="flex flex-1 min-h-0">
        <nav aria-label="Demo steps" className="hidden lg:flex w-60 shrink-0 flex-col border-r border-rule px-3 py-6 gap-1 sticky top-14 h-[calc(100vh-3.5rem-2.75rem)]">
          <NavLink to="/" end className={({ isActive }) => `rounded-md px-3 py-2 text-sm ${isActive ? 'bg-slide text-ink font-medium shadow-[inset_2px_0_0_#2F4BD8]' : 'text-ink-muted hover:text-ink'}`}>
            Overview
          </NavLink>
          <ol className="mt-3 flex flex-col gap-1">
            {STEPS.map((s) => (
              <li key={s.path}>
                <NavLink
                  to={s.path}
                  className={({ isActive }) => `group flex gap-3 rounded-md px-3 py-2.5 ${isActive ? 'bg-slide shadow-[inset_2px_0_0_#2F4BD8]' : 'hover:bg-slide/60'}`}
                >
                  {({ isActive }) => (
                    <>
                      <span className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold ${isActive ? 'bg-dapi text-white' : 'border border-ink-faint text-ink-muted'}`}>
                        {s.n}
                      </span>
                      <span className="flex flex-col">
                        <span className={`text-sm ${isActive ? 'font-semibold text-ink' : 'text-ink-soft'}`}>{s.title}</span>
                        <span className="text-xs text-ink-faint">{s.hint}</span>
                      </span>
                    </>
                  )}
                </NavLink>
              </li>
            ))}
          </ol>
          <p className="mt-auto px-3 text-xs leading-relaxed text-ink-faint">
            Generated data only. No real patient or donor information.
          </p>
        </nav>

        <main className="flex-1 min-w-0 px-5 lg:px-10 py-8 pb-28">
          <Outlet />
          {index >= 0 && (
            <div className="mt-10 flex items-center justify-between border-t border-rule pt-5">
              {index > 0 ? (
                <button className="btn-quiet" onClick={() => navigate(STEPS[index - 1].path)}>
                  <ChevronLeft size={16} /> {STEPS[index - 1].title}
                </button>
              ) : <span />}
              {index < STEPS.length - 1 && (
                <button className="btn-primary" onClick={() => navigate(STEPS[index + 1].path)}>
                  Next: {STEPS[index + 1].title} <ChevronRight size={16} />
                </button>
              )}
            </div>
          )}
        </main>
      </div>
      <ActivityTray />
    </div>
  )
}
