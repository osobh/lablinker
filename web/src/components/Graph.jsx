import { useEffect, useMemo, useRef, useState } from 'react'
import { Background, Controls, Handle, MarkerType, Position, ReactFlow, ReactFlowProvider, useReactFlow } from '@xyflow/react'
import dagre from '@dagrejs/dagre'
import { useLiveData } from '../lib/live'

const W = 184
const H = 52

// How each kind of node looks. Colour carries meaning: blue = vocabulary from the
// ontology, green = cell data, ink = experiments, amber outline = needs review.
const STYLE = {
  experiment: { label: 'Experiment', cls: 'bg-ink text-white border-ink' },
  site: { label: 'Site', cls: 'bg-slide text-ink border-ink-soft' },
  cell_line: { label: 'Cell line', cls: 'bg-dapi-tint text-dapi-dark border-dapi/40' },
  treatment: { label: 'Treatment', cls: 'bg-dapi-tint text-dapi-dark border-dapi/40' },
  condition: { label: 'Condition', cls: 'bg-slide text-ink border-dapi/40' },
  cell_image: { label: 'Cell image', cls: 'bg-gfp-tint text-gfp-dark border-gfp/40' },
  note: { label: 'Notes', cls: 'bg-slide text-ink-soft border-rule' },
  plot: { label: 'Plot', cls: 'bg-slide text-ink-soft border-rule' },
  table: { label: 'Table', cls: 'bg-slide text-ink-soft border-rule' },
  paper: { label: 'Paper', cls: 'bg-slide text-ink-soft border-rule' },
  gene: { label: 'Gene', cls: 'bg-dapi-tint text-dapi-dark border-dapi/40' },
  dataset: { label: 'New results', cls: 'bg-slide text-gfp-dark border-gfp border-2' },
}

function GraphNode({ data }) {
  const s = STYLE[data.type] || { label: data.type, cls: 'bg-slide border-rule' }
  return (
    <div
      className={`rounded-md border px-2.5 py-1.5 text-left transition-shadow ${s.cls} ${data.fresh ? 'ring-2 ring-dapi ring-offset-2 ring-offset-glass' : ''} ${data.flagged ? 'outline outline-2 outline-offset-2 outline-flag' : ''}`}
      style={{ width: W, minHeight: H }}
      title={data.title}
    >
      <Handle type="target" position={Position.Left} className="!opacity-0" />
      <div className="text-[11px] opacity-75 leading-tight">{s.label}{data.note ? `, ${data.note}` : ''}</div>
      <div className="text-[13.5px] font-semibold leading-tight truncate">{data.label}</div>
      <Handle type="source" position={Position.Right} className="!opacity-0" />
    </div>
  )
}

const nodeTypes = { lab: GraphNode }

function layout(nodes, edges) {
  const g = new dagre.graphlib.Graph()
  g.setGraph({ rankdir: 'LR', nodesep: 10, ranksep: 56, marginx: 8, marginy: 8 })
  g.setDefaultEdgeLabel(() => ({}))
  nodes.forEach((n) => g.setNode(n.id, { width: W, height: H }))
  edges.forEach((e) => g.setEdge(e.source, e.target))
  dagre.layout(g)
  return nodes.map((n) => {
    const p = g.node(n.id)
    return { ...n, position: { x: p.x - W / 2, y: p.y - H / 2 } }
  })
}

function Inner({ height, focus }) {
  const [graph] = useLiveData('/graph', { nodes: [], edges: [] })
  const [flags] = useLiveData('/flags?status=open', [])
  const seen = useRef(new Set())
  const [fresh, setFresh] = useState(new Set())
  const { fitView } = useReactFlow()

  useEffect(() => {
    const ids = new Set(graph.nodes.map((n) => n.id))
    const added = [...ids].filter((id) => !seen.current.has(id))
    if (seen.current.size && added.length) {
      setFresh(new Set(added))
      const t = setTimeout(() => setFresh(new Set()), 3500)
      seen.current = ids
      return () => clearTimeout(t)
    }
    seen.current = ids
  }, [graph])

  const flagged = useMemo(() => new Set(flags.map((f) => f.target)), [flags])

  const { nodes, edges } = useMemo(() => {
    // Site nodes are left out: each experiment already names its site.
    const shown = graph.nodes.filter((n) => n.type !== 'site')
    const keep = new Set(shown.map((n) => n.id))
    const visibleEdges = graph.edges.filter((e) => e.status !== 'rejected' && keep.has(e.src) && keep.has(e.dst))
    const rawNodes = shown.map((n) => ({
      id: n.id, type: 'lab',
      data: {
        type: n.type, label: n.label, fresh: fresh.has(n.id), flagged: flagged.has(n.id),
        note: n.type === 'cell_image' && n.props?.cell_count != null ? `${n.props.cell_count} cells`
          : n.type === 'experiment' ? `Site ${n.props?.site}`
          : n.type === 'dataset' ? (n.props?.status || '').replace('_', ' ') : '',
        title: `${n.id}`,
      },
    }))
    const rf = visibleEdges.map((e) => {
      const proposed = e.status === 'proposed'
      const derived = e.rel === 'derived_from'
      const color = proposed ? '#C77A12' : derived ? '#2FA866' : '#9AA3B2'
      return {
        id: e.id, source: e.src, target: e.dst, animated: proposed,
        label: proposed || e.rel === 'same_protocol_as' ? `same protocol${proposed ? ' (proposed)' : ''}` : undefined,
        labelStyle: { fontSize: 11, fill: proposed ? '#9A5D0C' : '#3A4458' },
        labelBgStyle: { fill: '#EDF1F3' },
        style: { stroke: color, strokeDasharray: proposed ? '5 4' : undefined },
        markerEnd: { type: MarkerType.ArrowClosed, color, width: 14, height: 14 },
      }
    })
    return { nodes: layout(rawNodes, rf), edges: rf }
  }, [graph, fresh, flagged])

  useEffect(() => {
    const t = setTimeout(() => fitView({ padding: 0.06, duration: 400, ...(focus ? { nodes: [{ id: focus }] } : {}) }), 60)
    return () => clearTimeout(t)
  }, [nodes.length, edges.length, fitView, focus])

  return (
    <div style={{ height }} className="rounded-[10px] border border-rule bg-glass">
      <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} fitView minZoom={0.2} maxZoom={1.6}
        nodesDraggable nodesConnectable={false} proOptions={{ hideAttribution: true }}>
        <Background gap={22} size={1} color="#D5DCE1" />
        <Controls showInteractive={false} position="bottom-right" />
      </ReactFlow>
    </div>
  )
}

export default function Graph({ height = 520, focus }) {
  return (
    <ReactFlowProvider>
      <Inner height={height} focus={focus} />
    </ReactFlowProvider>
  )
}

export function GraphKey() {
  const items = [
    ['bg-ink', 'Experiment'], ['bg-dapi-tint border border-dapi/40', 'Agreed name'],
    ['bg-gfp-tint border border-gfp/40', 'Cell image'], ['bg-slide border border-rule', 'Notes, plot, table'],
    ['bg-slide border-2 border-gfp', 'New results'],
  ]
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-ink-muted">
      {items.map(([cls, label]) => (
        <span key={label} className="flex items-center gap-1.5"><span className={`h-3 w-4 rounded-sm ${cls}`} />{label}</span>
      ))}
      <span className="flex items-center gap-1.5"><span className="w-5 border-t-2 border-dashed border-flag" />Suggested match</span>
      <span className="flex items-center gap-1.5"><span className="h-3 w-4 rounded-sm outline outline-2 outline-flag" />Waiting for a person</span>
    </div>
  )
}
