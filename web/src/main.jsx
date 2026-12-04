import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import './index.css'
import { LiveProvider } from './lib/live'
import Shell from './components/Shell'
import AuthGate from './components/AuthGate'
import Overview from './pages/Overview'
import Upload from './pages/Upload'
import Process from './pages/Process'
import Agents from './pages/Agents'
import Talk from './pages/Talk'
import Collaborate from './pages/Collaborate'

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <AuthGate>
      {({ me, signOut }) => (
    <LiveProvider me={me}>
      <BrowserRouter>
        <Routes>
          <Route element={<Shell signOut={signOut} />}>
            <Route index element={<Overview />} />
            <Route path="upload" element={<Upload />} />
            <Route path="process" element={<Process />} />
            <Route path="agents" element={<Agents />} />
            <Route path="talk" element={<Talk />} />
            <Route path="collaborate" element={<Collaborate />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </LiveProvider>
      )}
    </AuthGate>
  </React.StrictMode>,
)
