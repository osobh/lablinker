import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { FileImage, FileSpreadsheet, FileText, FileQuestion, Lock, LineChart, Loader2, CheckCircle2, UploadCloud } from 'lucide-react'
import { fetchSampleFiles, fileUrl, get, uploadFiles } from '../lib/api'
import { useLive, useLiveData } from '../lib/live'

const KIND = {
  cell_image: { label: 'Cell image', icon: FileImage, cls: 'text-gfp-dark bg-gfp-tint' },
  note: { label: 'Notes', icon: FileText, cls: 'text-ink-soft bg-glass' },
  plot: { label: 'Plot', icon: LineChart, cls: 'text-dapi-dark bg-dapi-tint' },
  table: { label: 'Table', icon: FileSpreadsheet, cls: 'text-ink-soft bg-glass' },
  plate_map: { label: 'Plate map', icon: FileSpreadsheet, cls: 'text-ink-soft bg-glass' },
  registered: { label: 'Recognised, not analysed', icon: FileQuestion, cls: 'text-ink-soft bg-glass' },
  unknown: { label: 'Unknown', icon: FileText, cls: 'text-ink-muted bg-glass' },
}

function size(bytes) {
  if (bytes < 1024) return `${bytes} bytes`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(bytes < 10240 ? 1 : 0)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

function guess(name) {
  const ext = name.split('.').pop().toLowerCase()
  if (['csv', 'tsv'].includes(ext)) return 'Table'
  if (['txt', 'md'].includes(ext)) return 'Text'
  if (['png', 'jpg', 'jpeg', 'tif', 'tiff'].includes(ext)) return 'Image'
  if (ext === 'xlsx') return 'Spreadsheet'
  if (['dcm', 'nii', 'gz', 'json', 'mrc', 'h5ad', 'star', 'parquet'].includes(ext)) return 'Research file'
  return 'Unknown'
}

export default function Upload() {
  const { actor, events } = useLive()
  const navigate = useNavigate()
  const [site, setSite] = useState('B')
  // Site A arrives as the lab's existing records when the app starts. Once it is in, this page uploads Site B only.
  const [allFiles] = useLiveData('/files', [])
  const siteALoaded = allFiles.some((f) => f.site === 'A')
  const siteACount = allFiles.filter((f) => f.site === 'A').length
  useEffect(() => { if (siteALoaded) setSite('B') }, [siteALoaded])
  const [staged, setStaged] = useState([])
  const [batch, setBatch] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [over, setOver] = useState(false)
  const input = useRef(null)
  const [files] = useLiveData('/files', [])
  const [sets, setSets] = useState([])
  useEffect(() => { get('/demo/sample-sets').then(setSets).catch(() => setSets([])) }, [])
  const otherSets = sets.filter((s) => s.id !== 'site_b')

  const previews = useMemo(() => staged.map((f) => ({ file: f, url: f.type.startsWith('image/') ? URL.createObjectURL(f) : null })), [staged])
  useEffect(() => () => previews.forEach((p) => p.url && URL.revokeObjectURL(p.url)), [previews])

  const mine = batch ? files.filter((f) => f.batch_id === batch) : []
  const finished = batch && events.some((e) => e.type === 'batch.finished' && e.data?.batch_id === batch)

  async function loadSamples(set = 'site_b', siteLetter = 'B') {
    setError('')
    try { setStaged(await fetchSampleFiles(set)); setSite(siteLetter) } catch (e) { setError(e.message) }
  }

  async function send() {
    setBusy(true); setError('')
    try {
      const res = await uploadFiles(staged, site, actor)
      setBatch(res.batch_id); setStaged([])
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  function addFiles(list) { setStaged((s) => [...s, ...Array.from(list)]) }

  return (
    <div className="max-w-5xl">
      <p className="text-sm font-medium text-dapi">Step 1</p>
      <h1 className="h-step mt-1">Drop in today's files from Site B</h1>
      <p className="lede mt-3">
        A real lab produces a mix: microscope pictures, typed notes, charts and the number tables behind them, each named
        however the person at the bench felt like. Nothing here needs tidying first. The helpers will sort it out.
      </p>

      {!batch && (
        <div className="mt-7 grid gap-6 lg:grid-cols-[1fr_300px]">
          <div
            onDragOver={(e) => { e.preventDefault(); setOver(true) }}
            onDragLeave={() => setOver(false)}
            onDrop={(e) => { e.preventDefault(); setOver(false); addFiles(e.dataTransfer.files) }}
            className={`rounded-[10px] border-2 border-dashed p-6 transition-colors ${over ? 'border-dapi bg-dapi-tint/50' : 'border-rule bg-slide'}`}
          >
            {staged.length === 0 ? (
              <div className="flex flex-col items-center text-center py-10">
                <UploadCloud size={34} className="text-ink-faint" />
                <p className="mt-3 font-medium">Drag files here</p>
                <p className="mt-1 text-sm text-ink-muted">Images, notes, plots and tables, in any combination</p>
                <div className="mt-5 flex gap-2">
                  <button className="btn-primary" onClick={() => loadSamples()}>Use Site B's files</button>
                  <button className="btn-quiet" onClick={() => input.current?.click()}>Choose files</button>
                </div>
                <input ref={input} type="file" multiple hidden onChange={(e) => addFiles(e.target.files)} />
                {otherSets.length > 0 && (
                  <div className="mt-6 w-full max-w-md border-t border-rule pt-4 text-left">
                    <p className="text-xs font-medium text-ink-muted">Other sample sets</p>
                    <ul className="mt-2 flex flex-col gap-1.5">
                      {otherSets.map((s) => (
                        <li key={s.id}>
                          <button className="text-left text-sm text-ink underline decoration-rule underline-offset-4 hover:decoration-ink"
                            onClick={() => loadSamples(s.id, s.site)}>
                            {s.label}
                          </button>
                          <span className="text-xs text-ink-faint"> · {s.count} files. {s.about}.</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            ) : (
              <>
                <ul className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                  {previews.map(({ file, url }) => (
                    <li key={file.name} className="rounded-md border border-rule bg-slide p-2">
                      {url ? <img src={url} alt="" className="aspect-[4/3] w-full rounded-slide object-cover bg-scope" />
                        : <div className="aspect-[4/3] w-full rounded-slide bg-glass flex items-center justify-center"><FileText className="text-ink-faint" /></div>}
                      <p className="mt-2 text-[13px] font-medium truncate">{file.name}</p>
                      <p className="text-xs text-ink-faint">{guess(file.name)}, {size(file.size)}</p>
                    </li>
                  ))}
                </ul>
                <div className="mt-5 flex items-center gap-3">
                  <button className="btn-primary" disabled={busy} onClick={send}>
                    {busy ? <Loader2 size={16} className="animate-spin" /> : <UploadCloud size={16} />} Upload {staged.length} files
                  </button>
                  <button className="btn-quiet" onClick={() => setStaged([])}>Clear</button>
                  {error && <span className="text-sm text-alert">{error}</span>}
                </div>
              </>
            )}
          </div>

          <aside className="flex flex-col gap-5">
            {siteALoaded ? (
              <div>
                <h3 className="panel-title">Uploading as Site B</h3>
                <p className="mt-2 text-sm text-ink-muted">
                  Site A's data is already in the system ({siteACount} files, loaded when the app started), so there is nothing to upload for it.
                  The helpers will compare what you add here against it.
                </p>
              </div>
            ) : (
              <fieldset>
              <legend className="panel-title">Which site are these from?</legend>
              <div className="mt-2 inline-flex rounded-md border border-rule bg-slide p-0.5" role="radiogroup">
                {['A', 'B'].map((s) => (
                  <button key={s} role="radio" aria-checked={site === s} onClick={() => setSite(s)}
                    className={`rounded px-4 py-1.5 text-sm ${site === s ? 'bg-ink text-white' : 'text-ink-muted'}`}>
                    Site {s}
                  </button>
                ))}
              </div>
              </fieldset>
            )}
            <div>
              <h3 className="panel-title">What's in Site B's set</h3>
              <ul className="mt-2 flex flex-col gap-1.5 text-sm text-ink-muted">
                <li>Three cell images from treated wells</li>
                <li>A notes file typed at the bench</li>
                <li>A bar chart and the table behind it</li>
              </ul>
              <p className="mt-3 text-sm text-ink-muted">
                Like real uploads, it has mistakes no one has noticed yet. The helpers will find them in step 2.
              </p>
            </div>
          </aside>
        </div>
      )}

      {batch && (
        <section className="mt-7">
          <div className="flex items-center gap-3">
            {finished ? <CheckCircle2 className="text-gfp" size={20} /> : <Loader2 className="text-dapi motion-safe:animate-spin" size={20} />}
            <h2 className="text-lg font-semibold">{finished ? 'Every file is stored, read and linked' : 'Agents are working on the upload'}</h2>
          </div>
          <ul className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {mine.map((f) => {
              const k = KIND[f.kind] || KIND.unknown
              const Icon = k.icon
              return (
                <li key={f.id} className="arrive rounded-md border border-rule bg-slide p-3">
                  {f.kind === 'cell_image' || f.kind === 'plot'
                    ? <img src={fileUrl(f.id)} alt="" className="aspect-[4/3] w-full rounded-slide object-cover bg-scope" />
                    : f.kind === 'table' && f.extracted?.rows ? (
                      <div className="aspect-[4/3] w-full rounded-slide bg-glass p-2 overflow-hidden">
                        <table className="w-full text-[11px]">
                          <thead><tr className="text-left text-ink-faint">{f.extracted.columns.map((c) => <th key={c} className="px-1 py-0.5 font-medium">{c.replace(/_/g, ' ')}</th>)}</tr></thead>
                          <tbody>{f.extracted.rows.map((r, i) => <tr key={i} className="border-t border-rule">{f.extracted.columns.map((c) => <td key={c} className="px-1 py-1 text-ink-soft tabular-nums">{r[c]}</td>)}</tr>)}</tbody>
                        </table>
                      </div>
                    ) : f.kind === 'registered' ? (
                      <div className="flex h-24 w-full items-center rounded-slide bg-glass p-3 text-[11px] leading-snug text-ink-muted">
                        {f.extracted?.family === 'dicom'
                          ? (f.extracted.identifying_fields?.length
                            ? `Header fields that identify a person were found (${f.extracted.identifying_fields.join(', ')}). Locked; only the field names are shown.`
                            : 'Header has no identifying fields.')
                          : f.extracted?.family === 'bids_sidecar' && f.extracted.checked
                            ? (f.extracted.missing.length ? `Missing scan settings: ${f.extracted.missing.join(', ')}` : `All required ${f.extracted.modality} scan settings are present.`) + (f.extracted.name_problem ? ' The file name does not follow BIDS.' : '')
                            : f.extracted?.family === 'nifti' && f.extracted.dim
                              ? (f.extracted.problems.length ? `Header problems: ${f.extracted.problems.join('; ')}` : `Header read: ${f.extracted.dim.join(' x ')} voxels, orientation stored.`)
                              : f.extracted?.family === 'dicom' && f.extracted.series_uid
                                ? `One slice of a scan series (${f.extracted.rows} x ${f.extracted.columns} pixels, spacing ${(f.extracted.pixel_spacing || []).join(' x ')}).`
                                : 'Stored read-only. Recognised, but not analysed here.'}
                      </div>
                    ) : <div className="aspect-[4/3] w-full rounded-slide bg-glass p-3 overflow-hidden text-[11px] leading-snug text-ink-muted whitespace-pre-wrap">{f.extracted?.text?.slice(0, 460)}</div>}
                  <div className="mt-2 flex items-center gap-2">
                    <span className={`pill ${k.cls}`}><Icon size={12} /> {k.label}</span>
                    {f.status === 'quarantined' && <span className="pill bg-alert-tint text-alert"><Lock size={12} /> Locked</span>}
                  </div>
                  <p className="mt-1.5 text-[13px] font-medium truncate">{f.filename}</p>
                  <p className="text-xs text-ink-muted">
                    {f.kind === 'cell_image' && f.extracted?.cell_count != null ? `${f.extracted.cell_count} cells counted`
                      : f.kind === 'plot' && f.extracted?.table ? `Drawn from ${f.extracted.table}`
                      : f.kind === 'note' && f.extracted?.cell_line ? `Read: ${f.extracted.cell_line}, ${f.extracted.dose}, ${f.extracted.incubation}`
                      : f.kind === 'table' && f.extracted?.rows ? `${f.extracted.rows.length} rows read`
                      : f.kind === 'plate_map' && f.extracted?.wells ? `${f.extracted.wells.length} wells read`
                      : f.kind === 'registered' && f.extracted?.label ? `${f.extracted.label}${f.extracted.analysed ? '' : '. Stored and labelled, not analysed here'}`
                      : f.status}
                  </p>
                </li>
              )
            })}
          </ul>
          {finished && (
            <div className="mt-6 flex items-center gap-3">
              <button className="btn-primary" onClick={() => navigate('/process')}>See what the agents found</button>
              <button className="btn-quiet" onClick={() => setBatch(null)}>Upload more</button>
            </div>
          )}
        </section>
      )}
    </div>
  )
}
