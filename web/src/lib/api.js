// Thin client for the Lab Linker API. All paths are relative, so the same build works
// behind the Vite dev proxy and when served by the API itself.

async function handle(res) {
  if (!res.ok) {
    let detail = ''
    try { detail = (await res.json()).detail } catch { detail = await res.text() }
    throw new Error(detail || `Request failed (${res.status})`)
  }
  const type = res.headers.get('content-type') || ''
  return type.includes('application/json') ? res.json() : res.text()
}

// The session token is issued by the server after login; the person's name lives inside it,
// so the browser cannot claim to be someone else.
const TOKEN_KEY = 'lablinker.token'
export const getToken = () => { try { return localStorage.getItem(TOKEN_KEY) || '' } catch { return '' } }
export const setToken = (t) => { try { t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY) } catch { /* storage unavailable */ } }
const authHeaders = () => (getToken() ? { Authorization: `Bearer ${getToken()}` } : {})

export const get = (path) => fetch(`/api${path}`, { headers: authHeaders() }).then(handle)
export const post = (path, body) =>
  fetch(`/api${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json', ...authHeaders() }, body: JSON.stringify(body || {}) }).then(handle)

export const authInfo = () => get('/auth')
// A person who holds a data-use agreement gets a one-time code to paste in chat (the server decides, and says no otherwise).
export const createDataUseCode = () => post('/grants/code')
// A person's verdict on an answer (right or not right, and why); the server records who from the login.
export const sendFeedback = (row) => post('/feedback', row)
export async function login(name, password) {
  const res = await fetch('/api/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name, password }) }).then(handle)
  setToken(res.token)
  return res
}
export const logout = () => setToken('')

export async function uploadFiles(files, site, actor) {
  const form = new FormData()
  files.forEach((f) => form.append('files', f, f.name))
  form.append('site', site)
  form.append('actor', actor)
  return fetch('/api/uploads', { method: 'POST', headers: authHeaders(), body: form }).then(handle)
}

export async function fetchSampleFiles(set = 'site_b') {
  const list = await get(`/demo/sample-files?set=${encodeURIComponent(set)}`)
  return Promise.all(
    list.map(async (f) => {
      const blob = await fetch(f.url, { headers: authHeaders() }).then((r) => r.blob())
      return new File([blob], f.name, { type: blob.type })
    }),
  )
}

export const fileUrl = (id) => `/api/files/${id}/content${getToken() ? `?token=${encodeURIComponent(getToken())}` : ''}`
export const eventsUrl = () => `/api/events${getToken() ? `?token=${encodeURIComponent(getToken())}` : ''}`
