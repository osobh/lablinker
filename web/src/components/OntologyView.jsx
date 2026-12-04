import { useLiveData } from '../lib/live'

const KIND_LABEL = { cell_lines: 'Cell lines', treatments: 'Treatments', conditions: 'Conditions', sample_types: 'File types' }

// Plain-word labels for the rulebook's internal names. Anything not listed falls back to its own name.
const PLAIN = {
  rel: { ran_at: 'was run at', has_file: 'includes file', uses_cell_line: 'uses cell line', uses_treatment: 'uses treatment',
    has_condition: 'has condition', has_image: 'has picture', image_of: 'picture of', plot_of: 'chart of',
    same_protocol_as: 'same method as', derived_from: 'worked out from' },
  type: { Image: 'Picture', CellLine: 'Cell line', Dataset: 'New results', Plot: 'Chart' },
  rule: { every_condition_has_images: 'Every condition has pictures', reported_matches_measured: 'Table numbers match the pictures',
    units_are_canonical: 'Doses use one standard unit', required_fields_present: 'Basics are filled in',
    relationships_are_valid: 'Connections make sense', names_are_canonical: 'Names are the official ones' },
  approval: { link_experiments: 'match experiments across sites', apply_correction: 'apply a correction',
    redact_sensitive: 'blank out private details', publish_derived_dataset: 'share new results', share_report: 'share a report' },
}
const nice = (map, k) => map[k] || k.replace(/_/g, ' ')
const niceType = (t) => PLAIN.type[t] || t

function Row({ term, children }) {
  return (
    <div className="grid grid-cols-[8.5rem_1fr] gap-4 py-2.5 border-b border-rule last:border-0">
      <dt className="text-sm font-medium">{term}</dt>
      <dd className="text-sm text-ink-muted">{children}</dd>
    </div>
  )
}

// The lab's rulebook as people see it: the agreed names, units and rules every helper must follow.
export default function OntologyView() {
  const [o] = useLiveData('/ontology', null)
  if (!o) return <p className="text-sm text-ink-muted">Loading the rulebook.</p>

  return (
    <div className="grid gap-8 max-w-3xl">
      <section>
        <h3 className="panel-title">Agreed names</h3>
        <p className="mt-1 text-sm text-ink-muted">Every spelling a lab uses is matched to one official name, so the two sites can be compared.</p>
        <dl className="mt-3">
          {Object.entries(o.vocabulary).filter(([k]) => k !== 'sample_types').map(([kind, terms]) => (
            <Row key={kind} term={KIND_LABEL[kind] || kind}>
              {Object.entries(terms).map(([name, spec]) => (
                <span key={name} className="block">
                  <span className="text-ink">{name}</span>
                  {spec?.aliases?.length ? <span>, also written {spec.aliases.join(', ')}</span> : null}
                </span>
              ))}
            </Row>
          ))}
        </dl>

        <h3 className="panel-title mt-7">Units</h3>
        <dl className="mt-2">
          {Object.entries(o.units).map(([kind, spec]) => (
            <Row key={kind} term={kind[0].toUpperCase() + kind.slice(1)}>
              Stored in <span className="text-ink">{spec.canonical}</span>; converts from {Object.keys(spec.conversions).filter((u) => u !== spec.canonical).join(', ')}
            </Row>
          ))}
        </dl>
      </section>

      <section>
        <h3 className="panel-title">Rules the checking helper follows</h3>
        <dl className="mt-2">
          {Object.entries(o.rules).map(([name, rule]) => (
            <Row key={name} term={nice(PLAIN.rule, name)}>
              {rule.description}
            </Row>
          ))}
        </dl>

        <h3 className="panel-title mt-7">Allowed connections</h3>
        <p className="mt-1 text-sm text-ink-muted">A connection is made only if both ends are the right kind of thing. Anything else is refused and sent to a person.</p>
        <dl className="mt-2">
          {o.relationships.map((r) => {
            const to = Array.isArray(r.to) ? r.to.map(niceType).join(' / ') : niceType(r.to)
            const traits = [r.functional && 'only one allowed', r.symmetric && 'works in both directions', r.transitive && 'follows the trail back to the source', r.requires_approval && 'needs approval'].filter(Boolean)
            return (
              <Row key={r.name} term={nice(PLAIN.rel, r.name)}>
                <span className="text-ink">{niceType(r.from)}</span> to <span className="text-ink">{to}</span>
                {traits.length ? <span>, {traits.join(', ')}</span> : null}
              </Row>
            )
          })}
        </dl>

        <h3 className="panel-title mt-7">Sensitive information</h3>
        <dl className="mt-2">
          {o.sensitivity.patterns.map((p) => (
            <Row key={p.name} term={p.name.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase())}>
              {p.action === 'quarantine' ? 'Original locked away; helpers only see a blanked-out copy' : 'Blanked out before any helper reads it'}
            </Row>
          ))}
        </dl>

        <h3 className="panel-title mt-7">Always needs a person's approval</h3>
        <ul className="mt-2 flex flex-wrap gap-1.5">
          {o.approvals.map((a) => <li key={a} className="pill bg-flag-tint text-flag">{nice(PLAIN.approval, a)}</li>)}
        </ul>
        <p className="mt-4 text-xs text-ink-faint">This rulebook is a plain text file the lab can read and edit.</p>
      </section>
    </div>
  )
}
