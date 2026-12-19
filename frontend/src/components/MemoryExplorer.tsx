import { useEffect, useState, type FormEvent } from 'react'
import { apiRequest, type ComponentRecord, type Incident } from '@/lib/api'

type Outcome = { id: string; project_id: string; incident_id: string; component_id: string; root_cause: string; remediation: string; outcome: string; lessons: string; memory_status: string; memory_id: string | null; memory_error: string | null; memory_attempt_count: number; memory_next_attempt_at: string | null; memory_version: number; structured_memory: Record<string, unknown> | null; confirmed_at: string }
type Overview = { project_id: string; memories: Record<string, number>; total_confirmed_outcomes: number; open_conflicts: number; resolved_conflicts: number; analytics?: { timeline?: Array<{period:string;count:number}>; by_environment?:Record<string,number>; by_component?:Record<string,number>; by_record_type?:Record<string,number>; retention_timeline?:Array<Record<string,number|string>>; confidence?:number|null }; remediation: { records: number; verified_records: number; effective: number; partially_effective: number; ineffective: number; regressed: number; effectiveness_rate: number | null; recurrence_rate: number | null; recurrence_window_days?:number; mean_time_to_recovery_seconds: number | null; analytics?:{effectiveness_by_type?:Record<string,number>;effectiveness_by_component?:Record<string,Record<string,number>>;recovery_time_distribution?:Record<string,number>;recurrence_observed_records?:number} } }
type Conflict = { id: string; conflict_type: string; memory_ids: string[]; finding: { explanation?: string; recommended_resolution?: string; confidence?:number|null;confidence_semantics?:string;human_review_required?:boolean;evidence_ids?:string[];outcome_variants?: Array<{ outcome_id: string; root_cause: string; remediation: string; outcome: string }> }; status: string; resolution_note: string | null; selected_outcome_id?: string|null;reviewed_by?:string|null;reviewed_at?:string|null }
type Effect = { id: string; remediation_id: string; incident_id: string; component_id: string; applied_at: string; recovery_status: string; effectiveness: string; evidence_ids: string[]; review_note: string | null; time_to_recovery_seconds: number | null; recurred_at: string | null }
type Tab = 'Overview' | 'Library' | 'Conflicts' | 'Retention' | 'Architecture' | 'Remediation'
const TABS: Tab[] = ['Overview', 'Library', 'Conflicts', 'Retention', 'Architecture', 'Remediation']

function Bars({ values }: { values: Record<string, number> }) {
  const maximum = Math.max(1, ...Object.values(values))
  return <div className="tl-memory-bars">{Object.entries(values).length ? Object.entries(values).sort((a,b)=>b[1]-a[1]).map(([label,value])=><div key={label}><span title={`${label}: ${value}`}><i style={{width:`${value/maximum*100}%`}}/></span><small>{label}</small><b>{value}</b></div>) : <p className="tl-empty">No recorded values.</p>}</div>
}

export function MemoryExplorer({ token, projectId, components, incidents, canWrite, canAdmin, onEvidenceClick }: { token: string; projectId: string; components: ComponentRecord[]; incidents: Incident[]; canWrite: boolean; canAdmin: boolean; onEvidenceClick?: (id:string)=>void }) {
  const [tab, setTab] = useState<Tab>('Overview')
  const [overview, setOverview] = useState<Overview | null>(null)
  const [outcomes, setOutcomes] = useState<Outcome[]>([])
  const [conflicts, setConflicts] = useState<Conflict[]>([])
  const [effects, setEffects] = useState<Effect[]>([])
  const [selected, setSelected] = useState<Outcome | null>(null)
  const [versions, setVersions] = useState<Array<{version:number;created_at:string;change_reason:string;snapshot:Record<string,unknown>}>>([])
  const [architecture, setArchitecture] = useState<Record<string, unknown> | null>(null)
  const [componentId, setComponentId] = useState('')
  const [query, setQuery] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [reviewId, setReviewId] = useState('')
  const [reviewEvidence, setReviewEvidence] = useState('')
  const [reviewNote, setReviewNote] = useState('')
  const [reviewClass, setReviewClass] = useState('effective')
  const [recurrenceId, setRecurrenceId] = useState('')
  const [recurrenceEvidence, setRecurrenceEvidence] = useState('')
  const [recurrenceIncidentId, setRecurrenceIncidentId] = useState('')
  const [authoritativeChoice, setAuthoritativeChoice] = useState<Record<string,string>>({})
  const [correctionOpen, setCorrectionOpen] = useState(false)
  const [remediationCandidates, setRemediationCandidates] = useState<Array<{id:string;title:string;strategy:string}>>([])
  const [selectedComponentId, setSelectedComponentId] = useState('')
  const [environment, setEnvironment] = useState('')
  const [libraryStatus, setLibraryStatus] = useState('')
  const [sortOrder, setSortOrder] = useState<'newest' | 'oldest' | 'cause'>('newest')
  const [page, setPage] = useState(0)
  const pageSize = 25

  useEffect(() => { setComponentId(current => components.some(item => item.id === current) ? current : components[0]?.id ?? '') }, [components, projectId])
  useEffect(() => { setSelectedComponentId(current => components.some(item => item.id === current) ? current : components[0]?.id ?? '') }, [components, projectId])
  useEffect(() => {
    const component = components.find(item => item.id === selectedComponentId)
    if (!component || !projectId) { setRemediationCandidates([]); return }
    let active = true
    const params = new URLSearchParams({ project_id: projectId, component_id: component.id, environment: component.environment, q: '' })
    apiRequest<Array<{id:string;title:string;strategy:string}>>(`/api/v1/remediations/search?${params}`, token)
      .then(rows => { if (active) setRemediationCandidates(rows) })
      .catch(() => { if (active) setRemediationCandidates([]) })
    return () => { active = false }
  }, [token, projectId, selectedComponentId, components])
  const load = async (isCurrent: () => boolean = () => true) => {
    if (!projectId) return
    setError(''); setBusy(true)
    try {
      const p = encodeURIComponent(projectId)
      if (tab === 'Overview') { const result = await apiRequest<Overview>(`/api/v1/memory/overview?project_id=${p}`, token); if (isCurrent()) setOverview(result) }
      if (tab === 'Library' || tab === 'Retention') {
        const params = new URLSearchParams({ project_id: projectId, limit: String(pageSize), offset: String(page * pageSize) })
        if (environment) params.set('environment', environment)
        if (componentId) params.set('component_id', componentId)
        if (tab === 'Library' && libraryStatus) params.set('status', libraryStatus)
        params.set('sort_by', sortOrder === 'cause' ? 'root_cause' : 'confirmed_at')
        params.set('sort_order', sortOrder === 'oldest' ? 'asc' : 'desc')
        if (tab === 'Retention') params.set('status', query || 'failed')
        else if (query) params.set('query', query)
        const result = await apiRequest<Outcome[]>(`/api/v1/memory/library?${params}`, token); if (isCurrent()) setOutcomes(result)
      }
      if (tab === 'Conflicts') { const result = await apiRequest<Conflict[]>(`/api/v1/memory/conflicts?project_id=${p}`, token); if (isCurrent()) setConflicts(result) }
      if (tab === 'Remediation') { const result = await apiRequest<Effect[]>(`/api/v1/memory/remediation?project_id=${p}`, token); if (isCurrent()) setEffects(result) }
      if (tab === 'Architecture' && componentId) { const result = await apiRequest<Record<string, unknown>>(`/api/v1/memory/architecture?project_id=${p}&component_id=${encodeURIComponent(componentId)}`, token); if (isCurrent()) setArchitecture(result) }
    } catch (reason) { if (isCurrent()) setError(reason instanceof Error ? reason.message : 'Memory data could not be loaded') }
    finally { if (isCurrent()) setBusy(false) }
  }
  useEffect(() => { let active = true; void load(() => active); return () => { active = false } }, [token, projectId, tab, componentId, query, environment, libraryStatus, sortOrder, page])
  // A project switch must not leave another project's rows on screen while the new request is pending.
  useEffect(() => { setOverview(null); setOutcomes([]); setConflicts([]); setEffects([]); setSelected(null); setArchitecture(null); setError('') }, [projectId])

  async function refresh() { await load() }
  async function inspectOutcome(outcome: Outcome) {
    setSelected(outcome); setError('')
    try { setVersions(await apiRequest(`/api/v1/memory/outcomes/${outcome.id}/versions`, token)) }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Memory versions unavailable') }
  }
  async function correctMemory(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!selected) return
    const form = new FormData(event.currentTarget); setBusy(true); setError(''); setNotice('')
    try {
      const updated = await apiRequest<Outcome>(`/api/v1/memory/outcomes/${selected.id}/correct`, token, {
        method: 'POST', body: JSON.stringify({ root_cause: form.get('root_cause'), remediation: form.get('remediation'), outcome: form.get('outcome'), lessons: form.get('lessons'), change_reason: form.get('change_reason') }),
      })
      setSelected(updated); setCorrectionOpen(false); setNotice(`Memory correction saved as version ${updated.memory_version}.`); await refresh()
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Memory correction failed') }
    finally { setBusy(false) }
  }
  async function retry(outcome: Outcome) {
    if (!window.confirm(`Retry Hindsight retention for this confirmed outcome? Attempt ${outcome.memory_attempt_count + 1} will be recorded.`)) return
    setBusy(true); setError(''); setNotice('')
    try { await apiRequest(`/api/v1/outcomes/${outcome.id}/retain`, token, { method: 'POST' }); setNotice('Retention retry submitted.'); await refresh() }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Retention retry failed') }
    finally { setBusy(false) }
  }
  async function runCritic() {
    setBusy(true); setError(''); setNotice('')
    try { await apiRequest(`/api/v1/memory/critic?project_id=${encodeURIComponent(projectId)}`, token, { method: 'POST' }); setNotice('Memory Critic completed using persisted confirmed outcomes.'); await refresh() }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Memory Critic failed') }
    finally { setBusy(false) }
  }
  async function resolveConflict(conflict: Conflict) {
    const note = window.prompt('Record the human review and resolution rationale (minimum 8 characters).')?.trim()
    if (!note || note.length < 8) return
    setBusy(true); setError('')
    try { await apiRequest(`/api/v1/memory/conflicts/${conflict.id}/resolve`, token, { method: 'POST', body: JSON.stringify({ resolution_note: note, selected_outcome_id: authoritativeChoice[conflict.id]||null }) }); setNotice('Conflict resolution recorded.'); await refresh() }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Conflict resolution failed') }
    finally { setBusy(false) }
  }
  async function recordExecution(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = new FormData(event.currentTarget); setBusy(true); setError(''); setNotice('')
    try {
      if (!remediationCandidates.some(item => item.id === String(form.get('remediation_id')))) throw new Error('Choose a remediation returned for this service from the project API.')
      await apiRequest('/api/v1/memory/remediation?project_id='+encodeURIComponent(projectId), token, { method: 'POST', body: JSON.stringify({ remediation_id: form.get('remediation_id'), incident_id: form.get('incident_id'), component_id: form.get('component_id'), applied_at: new Date(String(form.get('applied_at'))).toISOString(), recovery_status: form.get('recovery_status') }) })
      setNotice('Execution recorded as unverified. Review with authoritative evidence to classify effectiveness.'); await refresh()
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Execution could not be recorded') }
    finally { setBusy(false) }
  }
  async function submitReview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(''); setNotice('')
    try {
      const evidenceIds = reviewEvidence.split(/[\s,]+/).map(value => value.trim()).filter(Boolean)
      await apiRequest(`/api/v1/memory/remediation/${reviewId}/review`, token, { method: 'POST', body: JSON.stringify({ effectiveness: reviewClass, evidence_ids: evidenceIds, review_note: reviewNote }) })
      setReviewId(''); setReviewEvidence(''); setReviewNote(''); setNotice('Effectiveness review saved with verified evidence.'); await refresh()
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Effectiveness review failed') }
    finally { setBusy(false) }
  }
  async function submitRecurrence(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!recurrenceId) return
    const form = new FormData(event.currentTarget); setBusy(true); setError(''); setNotice('')
    try {
      const evidenceIds = recurrenceEvidence.split(/[\s,]+/).map(value=>value.trim()).filter(Boolean)
      await apiRequest(`/api/v1/memory/remediation/${recurrenceId}/recurrence`, token, { method: 'POST', body: JSON.stringify({ observed_through: new Date(String(form.get('observed_through'))).toISOString(), recurrence_incident_id: recurrenceIncidentId||null, evidence_ids: evidenceIds }) })
      setRecurrenceId(''); setRecurrenceEvidence(''); setRecurrenceIncidentId(''); setNotice('Recurrence observation saved with verified authoritative evidence.'); await refresh()
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Recurrence observation failed') }
    finally { setBusy(false) }
  }

  return <section className="tl-memory-explorer" aria-label="Memory Explorer">
    <div className="tl-section-intro"><div><h2>Operational Memory Explorer</h2><p>PostgreSQL is the durable record; Hindsight is retrieval only. Historical memory never determines Arbiter verdicts.</p></div></div>
    <nav className="tl-memory-tabs" aria-label="Memory Explorer sections">{TABS.map(item => <button key={item} className={tab===item?'active':''} aria-pressed={tab===item} onClick={() => { setTab(item); setSelected(null) }}>{item}</button>)}</nav>
    {error&&<p className="tl-error" role="alert">{error}</p>}{notice&&<p className="tl-notice" role="status">{notice}</p>}{busy&&<p role="status" className="tl-loading">Loading operational memory…</p>}
    {tab==='Overview'&&<>{overview?<><div className="tl-memory-grid"><article className="tl-card"><h3>Confirmed memories</h3><b>{overview.total_confirmed_outcomes}</b><p>PostgreSQL confirmed outcomes across all retention states.</p></article>{Object.entries(overview.memories).map(([key,value])=><article className="tl-card" key={key}><h3>{key.replaceAll('_',' ')}</h3><b>{value}</b></article>)}<article className="tl-card"><h3>Open conflicts</h3><b>{overview.open_conflicts}</b><p>Human review required; no automatic conflict resolution.</p></article><article className="tl-card"><h3>Effectiveness rate</h3><b>{overview.remediation.effectiveness_rate===null?'Not measured':`${(overview.remediation.effectiveness_rate*100).toFixed(1)}%`}</b><p>{overview.remediation.verified_records} evidence-reviewed records; unverified execution is excluded.</p></article><article className="tl-card"><h3>Recurrence rate</h3><b>{overview.remediation.recurrence_rate===null?'Not measured':`${(overview.remediation.recurrence_rate*100).toFixed(1)}%`}</b></article><article className="tl-card"><h3>Confidence</h3><b>{overview.analytics?.confidence==null?'Not measured':`${((overview.analytics?.confidence??0)*100).toFixed(1)}%`}</b><p>Shown only when confidence measurements exist.</p></article></div><div className="tl-memory-charts"><article className="tl-card"><h3>Memory growth timeline</h3><div className="tl-bars">{(overview.analytics?.timeline??[]).map(row=><div key={row.period}><span style={{height:`${Math.max(4,row.count/Math.max(1,...(overview.analytics?.timeline??[]).map(item=>item.count))*100)}%`}} title={`${row.period}: ${row.count}`}/><small>{row.period}</small><b>{row.count}</b></div>)}</div></article><article className="tl-card"><h3>Distribution by environment</h3><Bars values={overview.analytics?.by_environment??{}}/></article><article className="tl-card"><h3>Distribution by record type</h3><Bars values={overview.analytics?.by_record_type??{}}/></article><article className="tl-card"><h3>Component-level memory distribution</h3><Bars values={overview.analytics?.by_component??{}}/></article><article className="tl-card"><h3>Retention outcomes by month</h3>{(overview.analytics?.retention_timeline??[]).map(row=><p className="tl-memory-row" key={String(row.period)}><b>{String(row.period)}</b><small>{Object.entries(row).filter(([key])=>key!=='period').map(([key,value])=>`${key}: ${value}`).join(' · ')}</small></p>)}</article></div><div className="tl-memory-charts"><article className="tl-card"><h3>Verified remediation effectiveness</h3><Bars values={overview.remediation.analytics?.effectiveness_by_type??{}}/><small>Only evidence-reviewed records are counted.</small></article><article className="tl-card"><h3>Recovery time distribution</h3><Bars values={overview.remediation.analytics?.recovery_time_distribution??{}}/><small>Measured recovery durations from reviewed records.</small></article><article className="tl-card"><h3>Effectiveness by component</h3>{Object.entries(overview.remediation.analytics?.effectiveness_by_component??{}).map(([name,values])=><div key={name} className="tl-memory-row"><b>{name}</b><small>{Object.entries(values).map(([kind,count])=>`${kind}: ${count}`).join(" · ")}</small></div>)}{!Object.keys(overview.remediation.analytics?.effectiveness_by_component??{}).length&&<p className="tl-empty">No reviewed component classifications.</p>}</article></div></>:<p>No memory overview is available.</p>}</>}
    {tab==='Library'&&<><div className="tl-memory-filters"><label className="tl-label">Search confirmed memories<input value={query} onChange={e=>{setPage(0);setQuery(e.target.value)}} onKeyDown={e=>{if(e.key==='Enter')void refresh()}} placeholder="Root cause, remediation, outcome"/></label><label className="tl-label">Environment<select value={environment} onChange={e=>{setPage(0);setEnvironment(e.target.value)}}><option value="">All environments</option>{[...new Set(components.map(item=>item.environment))].map(value=><option key={value}>{value}</option>)}</select></label><label className="tl-label">Retention status<select value={libraryStatus} onChange={e=>{setPage(0);setLibraryStatus(e.target.value)}}><option value="">All states</option>{['pending','processing','retained','failed','not_configured'].map(value=><option key={value}>{value}</option>)}</select></label><label className="tl-label">Sort<select value={sortOrder} onChange={e=>setSortOrder(e.target.value as typeof sortOrder)}><option value="newest">Newest first</option><option value="oldest">Oldest first</option><option value="cause">Root cause A–Z</option></select></label><button className="tl-secondary" onClick={()=>void refresh()}>Search</button></div><div className="tl-memory-columns"><div className="tl-card"><h3>Memory library</h3>{outcomes.map(outcome=><button className="tl-list-row" key={outcome.id} onClick={()=>void inspectOutcome(outcome)}><span><b>{outcome.root_cause}</b><small>{outcome.memory_status} · version {outcome.memory_version} · {new Date(outcome.confirmed_at).toLocaleString()}</small></span></button>)}{!outcomes.length&&<p className="tl-empty">No confirmed memories match this project and filter.</p>}<div className="tl-actions"><button className="tl-secondary" disabled={page===0||busy} onClick={()=>setPage(value=>value-1)}>Previous</button><span className="tl-muted">Page {page+1}</span><button className="tl-secondary" disabled={outcomes.length<pageSize||busy} onClick={()=>setPage(value=>value+1)}>Next</button></div></div>{selected&&<article className="tl-card tl-memory-drawer" aria-label="Memory detail"><button className="tl-secondary" onClick={()=>setSelected(null)}>Close detail</button><h3>Memory detail · {selected.id}</h3><p><b>Root cause:</b> {selected.root_cause}</p><p><b>Remediation:</b> {selected.remediation}</p><p><b>Outcome:</b> {selected.outcome}</p><p><b>Lessons:</b> {selected.lessons||'Not recorded'}</p><p><b>Hindsight retention:</b> {selected.memory_status} · attempts {selected.memory_attempt_count}</p><p><b>Provenance:</b></p><pre>{JSON.stringify(selected.structured_memory?.provenance??{},null,2)}</pre>{(()=>{const refs=selected.structured_memory?.evidence_ids??(selected.structured_memory?.provenance as { evidence_ids?: string[] }|undefined)?.evidence_ids;return Array.isArray(refs)&&<p><b>Evidence IDs:</b> {(refs as string[]).map((id,index)=><span key={id}>{index>0?', ':''}<button type="button" className="tl-link-button" onClick={()=>onEvidenceClick?.(id)}>{id}</button></span>)}</p>})()}{canWrite&&<button className="tl-secondary" onClick={()=>setCorrectionOpen(value=>!value)}>Correct confirmed memory</button>}<details><summary>Version history ({versions.length})</summary>{versions.map(version=><p key={version.version}>v{version.version} · {version.change_reason} · {new Date(version.created_at).toLocaleString()}</p>)}</details></article>}</div>{selected&&correctionOpen&&<form className="tl-card tl-form-grid" onSubmit={event=>void correctMemory(event)}><h3>Append a memory correction</h3><label>Root cause<input name="root_cause" defaultValue={selected.root_cause} required minLength={5}/></label><label>Remediation<input name="remediation" defaultValue={selected.remediation} required minLength={3}/></label><label>Outcome<input name="outcome" defaultValue={selected.outcome} required minLength={3}/></label><label>Lessons<input name="lessons" defaultValue={selected.lessons}/></label><label>Correction reason<input name="change_reason" required minLength={8}/></label><button className="tl-primary" disabled={busy}>Save version and retry retention</button></form>}</>}
    {tab==='Conflicts'&&<><div className="tl-actions"><button className="tl-primary" disabled={!canWrite||busy} onClick={()=>void runCritic()}>Run Memory Critic</button><span className="tl-muted">Advisory findings only; review and resolution history remain separate from Arbiter.</span></div><div className="tl-card">{conflicts.map(conflict=><article className="tl-memory-row" key={conflict.id}><b>{conflict.conflict_type} · {conflict.status}</b><p>{conflict.finding.explanation}</p><small>Confidence: {conflict.finding.confidence==null?"Not measured":conflict.finding.confidence} · {conflict.finding.confidence_semantics??"Rule-based advisory; not a probability"}</small>{(conflict.finding.evidence_ids??[]).length>0&&<p>Evidence references: {(conflict.finding.evidence_ids??[]).join(", ")}</p>}{conflict.finding.recommended_resolution&&<p>Recommended review: {conflict.finding.recommended_resolution}</p>}{conflict.finding.outcome_variants?.map(variant=><p key={variant.outcome_id}><small>{variant.outcome_id}</small><br/>Cause: {variant.root_cause}<br/>Remediation: {variant.remediation}<br/>Outcome: {variant.outcome}</p>)}{conflict.status==='open'&&canAdmin&&<><label className="tl-label">Authoritative memory selection<select value={authoritativeChoice[conflict.id]||''} onChange={event=>setAuthoritativeChoice(current=>({...current,[conflict.id]:event.target.value}))}><option value="">No authoritative selection</option>{conflict.memory_ids.map(id=><option key={id} value={id}>{id}</option>)}</select></label><button className="tl-secondary" disabled={busy} onClick={()=>void resolveConflict(conflict)}>Record human resolution</button></>}{conflict.status!=='open'&&<p><b>Resolution history:</b> selected {conflict.selected_outcome_id||'none'} · {conflict.resolution_note||'No note recorded'} · reviewed {conflict.reviewed_at?new Date(conflict.reviewed_at).toLocaleString():'time unavailable'} · reviewer {conflict.reviewed_by||'unknown'}</p>}</article>)}{!conflicts.length&&<p className="tl-empty">No persisted conflicts found for this project.</p>}</div></>}
    {tab==='Retention'&&<><label className="tl-label">Job state<select value={query||'failed'} onChange={event=>setQuery(event.target.value)}><option value="pending">Pending</option><option value="processing">Processing</option><option value="failed">Failed</option><option value="not_configured">Not configured</option><option value="retained">Retained</option></select></label><div className="tl-card">{outcomes.map(outcome=><article className="tl-memory-row" key={outcome.id}><b>{outcome.root_cause}</b><small>Status {outcome.memory_status} · attempts {outcome.memory_attempt_count} · last {outcome.memory_next_attempt_at?new Date(outcome.memory_next_attempt_at).toLocaleString():'no scheduled retry'}</small>{outcome.memory_error&&<small>Failure category: {outcome.memory_error}</small>}{canWrite&&outcome.memory_status!=='retained'&&<button className="tl-secondary" disabled={busy} onClick={()=>void retry(outcome)}>Retry retention</button>}</article>)}{!outcomes.length&&<p className="tl-empty">No retention operations match this state.</p>}</div></>}
    {tab==='Architecture'&&<><label className="tl-label">Component<select value={componentId} onChange={event=>setComponentId(event.target.value)}>{components.map(component=><option key={component.id} value={component.id}>{component.name} · {component.environment}</option>)}</select></label>{architecture&&<><div className="tl-two-col"><article className="tl-card"><h3>Current architecture snapshot</h3><pre>{JSON.stringify(architecture.current_architecture??null,null,2)}</pre><small>Fingerprint: {String(architecture.current_fingerprint??'not available')}</small></article><article className="tl-card"><h3>Historical comparisons</h3>{(architecture.history as Array<Record<string,unknown>>|undefined)?.map(row=><details key={String(row.outcome_id)}><summary>{String(row.incident_title||row.outcome_id)} · {row.changed===true?'structural change':'no structural change'}</summary><p>{String(row.relevance_explanation??'Historical association requires evidence review.')}</p><p>Changed fields: {Array.isArray(row.changed_fields)?row.changed_fields.join(', '):'unavailable'}</p><p><b>Dependencies added:</b> {Array.isArray(row.added_dependencies)?row.added_dependencies.map(String).join(', ')||'none':'not recorded'}</p><p><b>Dependencies removed:</b> {Array.isArray(row.removed_dependencies)?row.removed_dependencies.map(String).join(', ')||'none':'not recorded'}</p><p><b>Remediation applicability:</b> Not evaluated from structural change alone.</p><p>Historical response: {String(row.remediation)} · {String(row.outcome)}</p><p><b>Evidence:</b> {Array.isArray(row.evidence_ids)?row.evidence_ids.join(', ')||'not recorded':'not recorded'}</p><pre>{JSON.stringify(row.historical_snapshot,null,2)}</pre></details>)}</article></div><article className="tl-card"><h3>Architecture event timeline</h3>{(architecture.architecture_events as Array<Record<string,unknown>>|undefined)?.map(event=><div className="tl-memory-row" key={String(event.id)}><b>{String(event.event_kind)} · {String(event.valid_from)}</b><small>{String(event.related_component_name||event.attribute_path||'Structural event')} · evidence {String(event.evidence_id)}</small>{typeof event.note==='string'&&<p>{event.note}</p>}</div>)}</article></>}{!components.length&&<p className="tl-empty">No project components are available for comparison.</p>}</>}
    {tab==='Remediation'&&<><div className="tl-card"><h3>Record actual remediation execution</h3><p className="tl-muted">The record remains unverified until a reviewer attaches current authoritative evidence.</p><form className="tl-form-grid" onSubmit={event=>void recordExecution(event)}><label>Service<select name="component_id" required value={selectedComponentId} onChange={event=>setSelectedComponentId(event.target.value)}>{components.map(component=><option key={component.id} value={component.id}>{component.name} · {component.environment}</option>)}</select></label><label>Persisted remediation<select name="remediation_id" required>{remediationCandidates.map(remediation=><option key={remediation.id} value={remediation.id}>{remediation.title}</option>)}</select></label><label>Incident<select name="incident_id" required>{incidents.map(incident=><option key={incident.id} value={incident.id}>{incident.title}</option>)}</select></label><label>Applied at<input name="applied_at" type="datetime-local" required/></label><label>Recovery status<select name="recovery_status"><option value="unknown">Unknown</option><option value="recovered">Recovered</option><option value="not_recovered">Not recovered</option></select></label><button className="tl-primary" disabled={!canWrite||busy||!remediationCandidates.length}>Record as unverified</button>{!remediationCandidates.length&&<small>No persisted remediation candidates for the selected service.</small>}</form></div><div className="tl-card">{effects.map(effect=><article className="tl-memory-row" key={effect.id}><b>{effect.effectiveness} · {effect.recovery_status}</b><small>{effect.id} · applied {new Date(effect.applied_at).toLocaleString()} · evidence {effect.evidence_ids.length}</small>{effect.review_note&&<p>{effect.review_note}</p>}{effect.effectiveness==='unverified'&&canWrite&&<button className="tl-secondary" onClick={()=>setReviewId(effect.id)}>Review with evidence</button>}{canWrite&&<button className="tl-secondary" onClick={()=>setRecurrenceId(effect.id)}>Record 30-day recurrence observation</button>}</article>)}{!effects.length&&<p className="tl-empty">No remediation execution records. Suggested remediations are not counted as executed.</p>}</div>{recurrenceId&&<form className="tl-card tl-form-grid" onSubmit={event=>void submitRecurrence(event)}><h3>Evidence-backed recurrence observation</h3><p>Observation window is 30 days after application. No-recurrence is only measurable after the full window and requires authoritative evidence.</p><label>Observed through<input name="observed_through" type="datetime-local" required/></label><label>Recurrence incident<select value={recurrenceIncidentId} onChange={event=>setRecurrenceIncidentId(event.target.value)}><option value="">No recurrence observed (complete window)</option>{incidents.map(incident=><option key={incident.id} value={incident.id}>{incident.title}</option>)}</select></label><label>Authoritative evidence UUIDs<input value={recurrenceEvidence} onChange={event=>setRecurrenceEvidence(event.target.value)} required placeholder="UUIDs separated by commas"/></label><button className="tl-primary" disabled={busy}>Save recurrence observation</button><button type="button" className="tl-secondary" onClick={()=>setRecurrenceId('')}>Cancel</button></form>}{reviewId&&<form className="tl-card tl-form-grid" onSubmit={event=>void submitReview(event)}><h3>Evidence-backed effectiveness review</h3><label>Effectiveness<select value={reviewClass} onChange={event=>setReviewClass(event.target.value)}><option value="effective">Effective</option><option value="partially_effective">Partially effective</option><option value="ineffective">Ineffective</option><option value="regressed">Regressed</option></select></label><label>Authoritative evidence UUIDs<input value={reviewEvidence} onChange={event=>setReviewEvidence(event.target.value)} required placeholder="UUIDs separated by commas"/></label><label>Review rationale<textarea value={reviewNote} onChange={event=>setReviewNote(event.target.value)} required minLength={8}/></label><button className="tl-primary" disabled={busy}>Save evidence review</button><button type="button" className="tl-secondary" onClick={()=>setReviewId('')}>Cancel</button></form>}</>}
  </section>
}
