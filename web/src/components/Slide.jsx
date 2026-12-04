import { useEffect, useState } from 'react'
import { get, fileUrl } from '../lib/api'

// A fluorescence image with the agent's detected cells marked on it, one by one.
// This is the signature element of the app: the moment a file becomes data.
export default function Slide({ file, size = 'lg', play = true, caption = true, factor = null, label = 'cells counted' }) {
  const [cells, setCells] = useState([])
  const [shown, setShown] = useState(0)

  useEffect(() => {
    if (!file) return
    let alive = true
    get(`/files/${file.id}/cells${factor ? `?factor=${factor}` : ''}`).then((d) => alive && setCells(d.centroids || []))
    return () => { alive = false }
  }, [file?.id, factor])

  useEffect(() => {
    if (!cells.length) return
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    if (!play || reduce) { setShown(cells.length); return }
    setShown(0)
    const step = Math.max(1, Math.round(cells.length / 60))
    const t = setInterval(() => setShown((n) => (n + step >= cells.length ? (clearInterval(t), cells.length) : n + step)), 28)
    return () => clearInterval(t)
  }, [cells, play])

  if (!file) return <div className="aspect-square rounded-slide bg-scope" />
  const big = size === 'lg'

  return (
    <figure className="flex flex-col gap-2">
      <div className={`relative overflow-hidden rounded-slide bg-scope ring-1 ring-black/10 ${big ? 'shadow-[0_24px_48px_-24px_rgba(23,32,51,0.55)]' : ''}`}>
        <img src={fileUrl(file.id)} alt={`Fluorescence image ${file.filename}`} className="block w-full h-auto" />
        <svg viewBox="0 0 512 512" className="absolute inset-0 w-full h-full" aria-hidden="true">
          {cells.slice(0, shown).map(([x, y], i) => (
            <circle key={i} cx={x} cy={y} r={big ? 10 : 11} fill="none" stroke="#B9F5CF" strokeWidth={big ? 1.4 : 2} className="cell-mark" />
          ))}
        </svg>
        {big && (
          <div className="absolute left-3 bottom-3 rounded-md bg-scope/80 px-3 py-2 text-white backdrop-blur-sm">
            <div className="text-[2rem] font-semibold leading-none tracking-tight tabular-nums">{shown}</div>
            <div className="mt-1 text-xs text-white/70">{label}</div>
          </div>
        )}
      </div>
      {caption && (
        <figcaption className="text-xs text-ink-muted">
          {file.filename}
          {file.extracted?.cell_count != null && !big ? `, ${file.extracted.cell_count} cells` : ''}
        </figcaption>
      )}
    </figure>
  )
}
