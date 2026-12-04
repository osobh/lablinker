import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { eventsUrl, get } from './api'

// One live connection to the API's event stream, shared by every page.
// `version` bumps whenever data changes, so panels can refetch.
const LiveContext = createContext(null)

const DATA_EVENTS = new Set([
  'file.status', 'graph.update', 'flag.new', 'flag.resolved', 'batch.finished', 'dataset.new',
  'job.progress', 'job.running', 'job.queued', 'job.failed', 'report.draft', 'demo.reset',
])

export function LiveProvider({ children, me = null }) {
  const [events, setEvents] = useState([])
  const [version, setVersion] = useState(0)
  const [connected, setConnected] = useState(false)
  const [status, setStatus] = useState(null)
  const [actor, setActorState] = useState(() => {
    try { return localStorage.getItem('lablinker.actor') || 'Omar' } catch { return 'Omar' }
  })
  const bumpTimer = useRef(null)

  const setActor = useCallback((name) => {
    setActorState(name)
    try { localStorage.setItem('lablinker.actor', name) } catch { /* storage unavailable */ }
  }, [])

  const refreshStatus = useCallback(() => get('/status').then(setStatus).catch(() => setStatus(null)), [])

  useEffect(() => {
    refreshStatus()
    const source = new EventSource(eventsUrl())
    source.onopen = () => setConnected(true)
    source.onerror = () => setConnected(false)
    source.onmessage = (msg) => {
      const evt = JSON.parse(msg.data)
      if (evt.type === 'demo.reset') setEvents([evt])
      else setEvents((prev) => [...prev.slice(-400), evt])
      if (DATA_EVENTS.has(evt.type)) {
        clearTimeout(bumpTimer.current)
        bumpTimer.current = setTimeout(() => { setVersion((v) => v + 1); refreshStatus() }, 120)
      }
    }
    return () => source.close()
  }, [refreshStatus])

  // With login, the server decides who you are; the typed name only exists when auth is off.
  const loginRequired = Boolean(me?.required)
  const who = loginRequired ? me.name : actor
  const value = useMemo(
    () => ({ events, version, connected, status, refreshStatus, actor: who, setActor, loginRequired }),
    [events, version, connected, status, refreshStatus, who, setActor, loginRequired],
  )
  return <LiveContext.Provider value={value}>{children}</LiveContext.Provider>
}

export const useLive = () => useContext(LiveContext)

// Fetch a path, and fetch again whenever live data changes.
export function useLiveData(path, initial = null) {
  const { version } = useLive()
  const [data, setData] = useState(initial)
  const [error, setError] = useState(null)
  useEffect(() => {
    let alive = true
    get(path).then((d) => { if (alive) { setData(d); setError(null) } }).catch((e) => alive && setError(e.message))
    return () => { alive = false }
  }, [path, version])
  return [data, error]
}
