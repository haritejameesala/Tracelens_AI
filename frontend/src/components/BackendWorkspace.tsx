import { FormEvent, useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { Activity, AlertTriangle, Bell, Boxes, Brain, CheckCircle2, FileText, Gauge, Network, Radio, Settings, ShieldCheck, Siren, Users, Search, X, Clock3, Workflow, ScrollText, FolderKanban } from 'lucide-react'
import { acceptProjectInvitation, apiRequest, login, registerOrganization, type ComponentRecord, type ComponentTelemetry, type Incident, type Investigation, type Organization, type Project } from '@/lib/api'
import { ArchitectureDependencyGraph, IncidentTrendChart, InvestigationTimeline, MemoryRecallFlow, StatusBadge, TelemetrySignalSamples } from '@/components/WorkspaceVisuals'
import { SreAnalyticsDashboard } from '@/components/SreAnalyticsDashboard'
import { ServiceObservabilityWorkspace } from '@/components/ServiceObservabilityWorkspace'
import { IncidentWorkspacePanel } from '@/components/IncidentWorkspacePanel'
import { MemoryExplorer } from '@/components/MemoryExplorer'

type Session = { token: string; organizationSlug: string; email: string }
type Page = 'Overview' | 'Projects' | 'Incidents' | 'Alerts' | 'Follow-ups' | 'Services' | 'Architecture' | 'Evidence' | 'Telemetry' | 'Investigations' | 'Verification' | 'Experience memory' | 'Memory Explorer' | 'Post-mortems' | 'Analytics' | 'Team & settings'
type Evidence = { id: string; component_id: string | null; incident_id: string | null; provider: string; source_ref: string; evidence_type: string; payload: Record<string, unknown>; observed_at: string; authority: string; source_kind: string; verified_at: string | null; environment: string | null; region: string | null }
type Outcome = { id: string; incident_id: string; component_id: string; root_cause: string; remediation: string; outcome: string; lessons: string; memory_status: string; memory_error: string | null; confirmed_at: string }
type AlertRecord = { id: string; incident_id: string | null; component_id: string; external_id: string; title: string; description: string; severity: string; status: string; occurrence_count: number; provider: string; last_seen_at: string }
type FollowUpRecord = { id: string; incident_id: string; title: string; description: string; status: string; due_at: string | null; assignee_id: string | null }
type ArchEvent = { id: string; component_id: string; event_kind: string; attribute_path: string | null; value: unknown; valid_from: string; note: string | null; evidence_id: string }
type ArchitectureState = { environment: string; region: string | null; valid_time: string; known_at: string; attributes: Record<string, unknown>; dependencies: string[]; conflicts: Record<string,string[]>; event_ids: string[]; identity: string | null }
type Memory = { id: string; text: string; source?: string; incident_id?: string | null; project_id?: string | null; component_id?: string | null; environment?: string | null; historical_at?: string | null; relevance?: number | null; provenance?: Record<string, unknown> }
type Profile = { id: string; organization_id: string; email: string; role: string }
type Verify = { verdict: string; explanation: { decision_reason: string; evaluated_preconditions: Array<{key:string;state:string;reason:string|null;evidence_refs:string[];architecture_event_refs:string[]}>; valid_time:string; known_at:string; policy_version:string } }
type DiscoveredServices = { status: string; services: Array<{component_id:string;service_name:string;environment:string;region:string|null;counts:{traces:number;metrics:number;logs:number}}> }
const SESSION_KEY = 'tracelens.session.v1'
const NAV_SECTIONS: Array<{title:string;items:Array<{name:Page;label:string;icon:typeof Activity}>}> = [
  { title:'Workspace', items:[{name:'Overview',label:'Overview',icon:Gauge},{name:'Projects',label:'Project settings',icon:FolderKanban}] },
  { title:'Operations', items:[{name:'Incidents',label:'Incidents',icon:Siren},{name:'Alerts',label:'Alerts',icon:Bell},{name:'Follow-ups',label:'Follow-ups',icon:CheckCircle2},{name:'Evidence',label:'Evidence',icon:ShieldCheck}] },
  { title:'Signals & system', items:[{name:'Telemetry',label:'Observability',icon:Radio},{name:'Services',label:'Service map',icon:Boxes},{name:'Architecture',label:'Architecture history',icon:Network}] },
  { title:'Intelligence', items:[{name:'Investigations',label:'Investigations',icon:Workflow},{name:'Verification',label:'Verification',icon:ShieldCheck},{name:'Memory Explorer',label:'Memory Explorer',icon:Brain},{name:'Experience memory',label:'Memory retrieval',icon:Brain},{name:'Post-mortems',label:'Post-mortems',icon:FileText},{name:'Analytics',label:'Analytics',icon:ScrollText}] },
  { title:'Administration', items:[{name:'Team & settings',label:'Organization settings',icon:Users}] },
]
function storedSession(): Session | null { try { const raw = sessionStorage.getItem(SESSION_KEY); return raw ? JSON.parse(raw) as Session : null } catch { return null } }
function date(value?: string) { return value ? new Date(value).toLocaleString() : '—' }
function AppCard({children, className=''}:{children:ReactNode;className?:string}) { return <section className={`tl-card ${className}`}>{children}</section> }

export function BackendWorkspace() {
  const [session, setSession] = useState<Session | null>(storedSession)
  const [org, setOrg] = useState<Organization | null>(null)
  const [profile, setProfile] = useState<Profile | null>(null)
  const [projects, setProjects] = useState<Project[]>([])
  const [components, setComponents] = useState<ComponentRecord[]>([])
  const [incidents, setIncidents] = useState<Incident[]>([])
  const [evidence, setEvidence] = useState<Evidence[]>([])
  const [outcomes, setOutcomes] = useState<Outcome[]>([])
  const [page, setPage] = useState<Page>('Overview')
  const [projectId, setProjectId] = useState('')
  const [projectSearch, setProjectSearch] = useState('')
  const [componentId, setComponentId] = useState('')
  const [incidentId, setIncidentId] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [registerMode, setRegisterMode] = useState(false)
  const [invitationMode, setInvitationMode] = useState(false)
  const [investigation, setInvestigation] = useState<Investigation | null>(null)
  const [telemetry, setTelemetry] = useState<ComponentTelemetry | null>(null)
  const [discoveredServices, setDiscoveredServices] = useState<DiscoveredServices | null>(null)
  const [telemetryWindow, setTelemetryWindow] = useState('1')
  const [events, setEvents] = useState<ArchEvent[]>([])
  const [architectureState, setArchitectureState] = useState<ArchitectureState | null>(null)
  const [memories, setMemories] = useState<Memory[]>([])
  const [memoryStatus, setMemoryStatus] = useState('not queried')
  const [query, setQuery] = useState('connection pool')
  const [verdicts, setVerdicts] = useState<Record<string, Verify>>({})
  const [remediations, setRemediations] = useState<Array<{id:string;title:string;strategy:string}>>([])
  const [showNewComponent, setShowNewComponent] = useState(false)
  const [globalSearch, setGlobalSearch] = useState('')
  const [evidenceFilter, setEvidenceFilter] = useState('')
  const [searchOpen, setSearchOpen] = useState(false)
  const [investigations, setInvestigations] = useState<Investigation[]>([])
  const [alerts, setAlerts] = useState<AlertRecord[]>([])
  const [followups, setFollowups] = useState<FollowUpRecord[]>([])
  const [newIngestKey, setNewIngestKey] = useState('')
  const [workspaceLoaded, setWorkspaceLoaded] = useState(false)
  const [apiConnection, setApiConnection] = useState<'checking'|'connected'|'unavailable'>('checking')
  const [incidentSearch, setIncidentSearch] = useState('')
  const [incidentStatusFilter, setIncidentStatusFilter] = useState('all')
  const [incidentSeverityFilter, setIncidentSeverityFilter] = useState('all')
  const [incidentServiceFilter, setIncidentServiceFilter] = useState('all')
  const [incidentRangeFilter, setIncidentRangeFilter] = useState('all')

  const activeProject = projects.find(x => x.id === projectId)
  const filteredProjects = useMemo(() => {
    const needle = projectSearch.trim().toLowerCase()
    return projects.filter(project => !needle || `${project.name} ${project.slug}`.toLowerCase().includes(needle))
  }, [projects, projectSearch])
  const projectComponents = useMemo(() => components.filter(x => x.project_id === projectId), [components, projectId])
  const activeComponent = components.find(x => x.id === componentId && x.project_id === projectId)
  const projectIncidents = useMemo(() => incidents.filter(x => x.project_id === projectId), [incidents, projectId])
  const selectedIncident = projectIncidents.find(x => x.id === incidentId)
  const projectIncidentIds = new Set(incidents.filter(x => x.project_id === projectId).map(x => x.id))
  const projectEvidence = evidence.filter(x => x.component_id
    ? projectComponents.some(c => c.id === x.component_id)
    : Boolean(x.incident_id && projectIncidentIds.has(x.incident_id)))
  const visibleEvidence = projectEvidence.filter(item =>
    `${item.id} ${item.provider} ${item.source_ref} ${item.evidence_type} ${item.authority}`
      .toLowerCase().includes(evidenceFilter.trim().toLowerCase()))

  const refresh = useCallback(async (token: string, quiet = false) => {
    if (!quiet) setBusy(true)
    setError('')
    try {
      const [nextOrg, nextProfile, nextProjects, nextComponents, nextIncidents, nextEvidence, nextOutcomes] = await Promise.all([
        apiRequest<Organization>('/api/v1/organizations/me', token), apiRequest<Profile>('/api/v1/auth/me', token), apiRequest<Project[]>('/api/v1/projects', token),
        apiRequest<ComponentRecord[]>('/api/v1/components', token), apiRequest<Incident[]>('/api/v1/incidents', token),
        apiRequest<Evidence[]>('/api/v1/evidence', token), apiRequest<Outcome[]>('/api/v1/outcomes', token),
      ])
      setOrg(nextOrg); setProfile(nextProfile); setProjects(nextProjects); setComponents(nextComponents); setIncidents(nextIncidents); setEvidence(nextEvidence); setOutcomes(nextOutcomes)
      setApiConnection('connected')
      setProjectId(current => nextProjects.some(x => x.id === current) ? current : nextProjects[0]?.id ?? '')
      setComponentId(current => nextComponents.some(x => x.id === current) ? current : nextComponents[0]?.id ?? '')
      setIncidentId(current => nextIncidents.some(x => x.id === current) ? current : nextIncidents[0]?.id ?? '')
    } catch (e) { setApiConnection('unavailable'); setError(e instanceof Error ? e.message : 'Workspace could not be loaded') }
    finally { setWorkspaceLoaded(true); if (!quiet) setBusy(false) }
  }, [])
  useEffect(() => { if (session) void refresh(session.token) }, [session, refresh])
  useEffect(() => { if (!session) return; const timer = window.setInterval(() => void refresh(session.token, true), 30_000); return () => window.clearInterval(timer) }, [session, refresh])
  useEffect(() => {
    setComponentId(current => projectComponents.some(component => component.id === current)
      ? current : projectComponents[0]?.id ?? '')
    setIncidentId(current => projectIncidents.some(incident => incident.id === current)
      ? current : projectIncidents[0]?.id ?? '')
  }, [projectComponents, projectIncidents])
  useEffect(() => { document.documentElement.scrollTop = 0; document.body.scrollTop = 0 }, [page])
  useEffect(() => {
    if (!session || !projectId) { setAlerts([]); setFollowups([]); return }
    let active = true
    const params = `?project_id=${encodeURIComponent(projectId)}`
    Promise.all([
      apiRequest<AlertRecord[]>(`/api/v1/alerts${params}`, session.token),
      apiRequest<FollowUpRecord[]>(`/api/v1/follow-ups${params}`, session.token),
    ]).then(([nextAlerts, nextFollowups]) => { if (active) { setAlerts(nextAlerts); setFollowups(nextFollowups) } })
      .catch(e => { if (active) setError(e instanceof Error ? e.message : 'Project workflows could not be loaded') })
    return () => { active = false }
  }, [session, projectId])
  useEffect(() => { setInvestigation(null); setTelemetry(null); setEvents([]); setArchitectureState(null); setVerdicts({}); setRemediations([]) }, [componentId, incidentId])
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); setSearchOpen(true) }
      if (event.key === 'Escape') setSearchOpen(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  async function loadInvestigations() {
    if (!session) return
    setBusy(true); setError('')
    try {
      const runs = await Promise.all(projectIncidents.map(i => apiRequest<Investigation[]>(`/api/v1/incidents/${i.id}/investigations`, session.token)))
      setInvestigations(runs.flat().sort((a,b)=>new Date(b.created_at).getTime()-new Date(a.created_at).getTime()))
    } catch (e) { setError(e instanceof Error ? e.message : 'Investigation history could not be loaded') }
    finally { setBusy(false) }
  }

  async function submitAuth(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); const fd = new FormData(e.currentTarget); setBusy(true); setError('')
    const slug = String(fd.get('organization_slug') ?? '').trim(), email = String(fd.get('email') ?? '').trim(), password = String(fd.get('password') ?? '')
    try {
      if (registerMode) await registerOrganization(String(fd.get('organization_name') ?? '').trim(), slug, email, password)
      const token = await login(slug, email, password); const next = { token, organizationSlug: slug, email }
      sessionStorage.setItem(SESSION_KEY, JSON.stringify(next)); setSession(next); setNotice('Signed in successfully.')
    } catch (e) { setError(e instanceof Error ? e.message : 'Authentication failed') } finally { setBusy(false) }
  }
  async function submitInvitation(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const fd = new FormData(e.currentTarget)
    const invitationToken = String(fd.get('invitation_token') ?? '').trim()
    const password = String(fd.get('password') ?? '')
    const confirmation = String(fd.get('confirm_password') ?? '')
    setBusy(true); setError(''); setNotice('')
    if (password !== confirmation) { setBusy(false); setError('Passwords do not match.'); return }
    try {
      const result = await acceptProjectInvitation(invitationToken, password)
      if (result.access_token) {
        const next = { token: result.access_token, organizationSlug: result.organization_slug, email: result.email }
        sessionStorage.setItem(SESSION_KEY, JSON.stringify(next))
        setSession(next)
        setNotice('Invitation accepted. Your account is ready.')
      } else {
        setInvitationMode(false)
        setError('Invitation accepted. This email already has an account in the organization; sign in using its existing password.')
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not accept invitation.')
    } finally { setBusy(false) }
  }
  function signOut() { sessionStorage.removeItem(SESSION_KEY); setSession(null); setOrg(null); setProjects([]); setComponents([]); setIncidents([]); setEvidence([]); setOutcomes([]); setWorkspaceLoaded(false); setNotice('') }
  async function formPost<T>(e: FormEvent<HTMLFormElement>, path: string, body: (fd: FormData) => unknown, success: string, after?: (result:T)=>void) {
    e.preventDefault(); if (!session) return; const form = e.currentTarget; setBusy(true); setError(''); setNotice('')
    try { const result = await apiRequest<T>(path, session.token, { method: 'POST', body: JSON.stringify(body(new FormData(form))) }); after?.(result); form.reset(); await refresh(session.token, true); setNotice(success) }
    catch (e) { setError(e instanceof Error ? e.message : 'Request failed') } finally { setBusy(false) }
  }
  async function investigate(incident = selectedIncident, component = activeComponent) {
    if (!session || !incident || !component) return; setBusy(true); setError(''); setInvestigation(null)
    try {
      const job = await apiRequest<{id:string;status:string}>(`/api/v1/incidents/${incident.id}/investigation-jobs`, session.token, { method:'POST', body:JSON.stringify({component_id:component.id,environment:component.environment,region:component.region,query}) })
      setNotice(`Investigation queued for ${component.name}.`)
      for (let attempt=0; attempt<180; attempt++) {
        if (attempt>0) await new Promise(resolve=>window.setTimeout(resolve, 1000))
        const current = await apiRequest<{status:string;investigation_id:string|null;error:string|null}>(`/api/v1/investigation-jobs/${job.id}`,session.token)
        if (current.status==='completed' && current.investigation_id) {
          const result = await apiRequest<Investigation>(`/api/v1/investigations/${current.investigation_id}`,session.token)
          setInvestigation(result); setPage('Incidents'); setIncidentId(incident.id); setNotice(`Investigation completed for ${component.name}.`); return
        }
        if (current.status==='failed') throw new Error(current.error||'Investigation failed after retries')
      }
      throw new Error('Investigation is still running. Check the Investigations page shortly.')
    }
    catch (e) { setError(e instanceof Error ? e.message : 'Investigation failed') } finally { setBusy(false) }
  }
  async function updateAlert(alert: AlertRecord, action: 'acknowledge'|'resolve'|'reopen') {
    if (!session) return
    try { const updated=await apiRequest<AlertRecord>(`/api/v1/alerts/${alert.id}/${action}`,session.token,{method:'POST'}); setAlerts(items=>items.map(item=>item.id===updated.id?updated:item)); setNotice(`Alert ${action}d.`) }
    catch(e) { setError(e instanceof Error?e.message:'Alert update failed') }
  }
  async function updateFollowup(item: FollowUpRecord, status: string) {
    if (!session) return
    try { const updated=await apiRequest<FollowUpRecord>(`/api/v1/follow-ups/${item.id}`,session.token,{method:'PATCH',body:JSON.stringify({status})}); setFollowups(items=>items.map(row=>row.id===updated.id?updated:row)) }
    catch(e) { setError(e instanceof Error?e.message:'Follow-up update failed') }
  }

  async function updateActiveProject(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!session || !activeProject) return
    const form = new FormData(event.currentTarget)
    setBusy(true); setError(''); setNotice('')
    try {
      const updated = await apiRequest<Project>(`/api/v1/projects/${activeProject.id}`, session.token, {
        method: 'PUT', body: JSON.stringify({ name: form.get('name'), slug: form.get('slug') }),
      })
      setProjects(items => items.map(item => item.id === updated.id ? { ...item, ...updated } : item))
      setNotice('Project details updated.')
    } catch (e) { setError(e instanceof Error ? e.message : 'Project update failed') }
    finally { setBusy(false) }
  }
  async function loadArchitecture(component = activeComponent) {
    if (!session || !component) return
    setBusy(true); setError('')
    try {
      const query = `environment=${encodeURIComponent(component.environment)}${component.region ? `&region=${encodeURIComponent(component.region)}` : ''}`
      const [nextEvents, state] = await Promise.all([
        apiRequest<ArchEvent[]>(`/api/v1/architecture/components/${component.id}/events?${query}`, session.token),
        apiRequest<ArchitectureState>(`/api/v1/architecture/components/${component.id}/state?${query}`, session.token),
      ])
      setEvents(nextEvents)
      setArchitectureState(state)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Architecture history could not be loaded')
    } finally {
      setBusy(false)
    }
  }
  async function loadTelemetry() { if (!session || !activeComponent) return; setBusy(true); setError(''); try { const end=new Date(), start=new Date(end.getTime()-Number(telemetryWindow)*60*60*1000); const params=new URLSearchParams({start:start.toISOString(),end:end.toISOString()}); setTelemetry(await apiRequest<ComponentTelemetry>(`/api/v1/telemetry/components/${activeComponent.id}?${params}`,session.token)) } catch(e) { setError(e instanceof Error ? e.message : 'Telemetry query failed') } finally { setBusy(false) } }
  useEffect(() => { if(!session||!activeProject)return; let active=true; const end=new Date(), start=new Date(end.getTime()-Number(telemetryWindow)*60*60*1000); const params=new URLSearchParams({start:start.toISOString(),end:end.toISOString()}); apiRequest<DiscoveredServices>(`/api/v1/projects/${activeProject.id}/telemetry/services?${params}`,session.token).then(v=>{if(active)setDiscoveredServices(v)}).catch(e=>{if(active){setDiscoveredServices(null);setError(e instanceof Error?e.message:'Service discovery failed')}}); return()=>{active=false} },[session,activeProject?.id,telemetryWindow])
  async function retrieve() { if (!session || !activeComponent || !activeProject) return; setBusy(true); setError(''); try { const q = new URLSearchParams({project_id:activeProject.id,component_id:activeComponent.id,environment:activeComponent.environment,q:query}); if(activeComponent.region) q.set('region',activeComponent.region); setRemediations(await apiRequest(`/api/v1/remediations/search?${q}`,session.token)) } catch(e) { setError(e instanceof Error ? e.message : 'History retrieval failed') } finally { setBusy(false) } }
  async function verify(id: string) { if (!session || !activeComponent) return; setBusy(true); setError(''); try { const v = await apiRequest<Verify>('/api/v1/verification',session.token,{method:'POST',body:JSON.stringify({remediation_id:id,component_id:activeComponent.id,environment:activeComponent.environment,region:activeComponent.region})}); setVerdicts(old=>({...old,[id]:v})) } catch(e) { setError(e instanceof Error ? e.message : 'Verification failed') } finally { setBusy(false) } }
  async function recall() { if (!session || !activeProject) return; setBusy(true); setError(''); try { const data=await apiRequest<{status:string;memories:Memory[]}>('/api/v1/memory/recall',session.token,{method:'POST',body:JSON.stringify({query,project_id:activeProject.id})}); setMemories(data.memories);setMemoryStatus(data.status) } catch(e) {setError(e instanceof Error?e.message:'Recall failed')} finally {setBusy(false)} }

  if (!session) return <main className="tl-auth"><div className="tl-auth-brand"><span className="tl-mark"><Activity size={20}/></span><div><b>TraceLens</b><small>Architecture-aware SRE</small></div></div><section className="tl-auth-card"><div className="eyebrow">TRACE LENS 2.0 · SECURE WORKSPACE</div><h1>{invitationMode ? 'Accept an invitation' : registerMode ? 'Create your workspace' : 'Welcome back'}</h1><p>{invitationMode ? 'Enter the one-time invitation secret shared by your project administrator. New accounts need a password of at least 12 characters; if you already have an account in this organization, enter your existing password.' : 'Investigate incidents with the architecture and evidence they depend on.'}</p>
    {invitationMode
      ? <form onSubmit={submitInvitation} className="tl-form"><label>Invitation secret<input name="invitation_token" required minLength={32} maxLength={128} autoComplete="one-time-code" placeholder="Paste the invitation secret"/></label><label>Password<input name="password" type="password" required minLength={1} maxLength={128} autoComplete="new-password"/></label><label>Confirm password<input name="confirm_password" type="password" required minLength={1} maxLength={128} autoComplete="new-password"/></label><button className="tl-primary" disabled={busy}>{busy?'Accepting invitation…':'Accept invitation'}</button></form>
      : <form onSubmit={submitAuth} className="tl-form">{registerMode&&<label>Organization name<input name="organization_name" required minLength={2}/></label>}<label>Organization slug<input name="organization_slug" required pattern="[a-z0-9]+(?:-[a-z0-9]+)*" placeholder="acme-platform"/></label><label>Email<input name="email" type="email" required autoComplete="email"/></label><label>Password<input name="password" type="password" required minLength={registerMode?12:1} autoComplete={registerMode?'new-password':'current-password'}/></label><button className="tl-primary" disabled={busy}>{busy?'Connecting…':registerMode?'Create organization':'Sign in'}</button></form>}
    <div className="tl-auth-actions">{!invitationMode&&<button className="tl-link" onClick={()=>{setRegisterMode(x=>!x);setError('')}}>{registerMode?'Already registered? Sign in':'Create an organization'}</button>}<button className="tl-link" onClick={()=>{setInvitationMode(x=>!x);setRegisterMode(false);setError('')}}>{invitationMode?'Back to sign in':'Have an invitation secret? Accept invitation'}</button></div>{error&&<div className="tl-error" role="alert">{error}</div>}</section></main>

  const openCount = projectIncidents.filter(i=>i.status!=='resolved').length
  const visibleIncidents = projectIncidents.filter(incident => {
    const linkedAlerts=alerts.filter(alert=>alert.incident_id===incident.id)
    const needle=incidentSearch.trim().toLowerCase()
    const hours=incidentRangeFilter==='all'?null:Number(incidentRangeFilter)
    return (!needle||`${incident.title} ${incident.description} ${incident.id}`.toLowerCase().includes(needle))
      &&(incidentStatusFilter==='all'||incident.status===incidentStatusFilter)
      &&(incidentSeverityFilter==='all'||linkedAlerts.some(alert=>alert.severity===incidentSeverityFilter))
      &&(incidentServiceFilter==='all'||linkedAlerts.some(alert=>alert.component_id===incidentServiceFilter))
      &&(!hours||Date.now()-new Date(incident.occurred_at).getTime()<=hours*3600_000)
  })
  const searchTerm = globalSearch.trim().toLowerCase()
  const searchIncidents = searchTerm ? projectIncidents.filter(i=>`${i.title} ${i.description}`.toLowerCase().includes(searchTerm)).slice(0,4) : []
  const searchServices = searchTerm ? projectComponents.filter(c=>`${c.name} ${c.external_id}`.toLowerCase().includes(searchTerm)).slice(0,4) : []
  const incidentTrend = Array.from({length:7},(_,index)=>{
    const day = new Date(); day.setHours(0,0,0,0); day.setDate(day.getDate()-(6-index))
    const count = projectIncidents.filter(i=>{const created=new Date(i.occurred_at);return created.getFullYear()===day.getFullYear()&&created.getMonth()===day.getMonth()&&created.getDate()===day.getDate()}).length
    return {label:day.toLocaleDateString(undefined,{weekday:'short'}),count}
  })
  if (session && !workspaceLoaded) return <main className="tl-auth"><section className="tl-workspace-skeleton" aria-label="Loading workspace" aria-busy="true"><div className="tl-skeleton-line wide"/><div className="tl-skeleton-line"/><div className="tl-skeleton-grid"><i/><i/><i/><i/></div><div className="tl-skeleton-panel"/><span className="tl-loading">Loading your organization workspace…</span></section></main>
  return <div className="tl-shell"><aside className="tl-sidebar"><div className="tl-brand"><span className="tl-mark"><Activity size={18}/></span><div><b>TraceLens</b><small>AI SRE workspace</small></div></div><label className="tl-project-select">PROJECT<select value={projectId} onChange={e=>setProjectId(e.target.value)}><option value="">Select project</option>{projects.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></label><nav className="tl-nav" aria-label="Main navigation">{NAV_SECTIONS.map(section=><div className="tl-nav-section" key={section.title}><span className="tl-nav-section-title">{section.title}</span>{section.items.map(({name,label,icon:Icon})=><button key={name} className={page===name?'active':''} aria-label={label} aria-current={page===name?'page':undefined} onClick={()=>setPage(name)}><Icon size={16}/><span>{label}</span>{name==='Incidents'&&openCount>0&&<i>{openCount}</i>}</button>)}</div>)}</nav><div className="tl-sidebar-foot"><div className={`tl-provider tl-provider-${apiConnection}`} role="status"><span className="tl-live-dot"/>{apiConnection==='connected'?'API connected':apiConnection==='unavailable'?'API unavailable':'Checking API…'}<small>{components.length} services · {openCount} open incidents</small></div><button className="tl-user" onClick={()=>setPage('Team & settings')}><span className="tl-avatar">{session.email.slice(0,2).toUpperCase()}</span><span><b>{session.email}</b><small>{org?.name??session.organizationSlug}</small></span><Settings size={15}/></button></div></aside>
  <main className="tl-main"><header className="tl-header"><div><span className="eyebrow">{org?.name??session.organizationSlug} / {activeProject?.name??'No project selected'}</span><h1>{page}</h1></div><div className="tl-header-right"><button className={`tl-global-search ${searchOpen?'expanded':''}`} aria-label="Search workspace" onClick={()=>setSearchOpen(true)}><Search size={15}/><kbd>⌘ K</kbd></button><span className="tl-mode">{telemetry?.sources.prometheus.status==='synthetic'?'SYNTHETIC TELEMETRY': 'DATA SOURCES'}</span><button className="tl-header-refresh" onClick={()=>void refresh(session.token,true)} aria-label="Refresh workspace">Refresh</button><button className="tl-header-signout" title="Sign out" onClick={signOut}>Sign out</button></div></header>
  {searchOpen&&<div className="tl-search-layer" onMouseDown={e=>{if(e.target===e.currentTarget)setSearchOpen(false)}}><section className="tl-search-popover" role="dialog" aria-label="Workspace search"><div className="tl-search-title"><b>Search workspace</b><button aria-label="Close search" onClick={()=>setSearchOpen(false)}><X size={15}/></button></div><input autoFocus value={globalSearch} onChange={e=>setGlobalSearch(e.target.value)} placeholder="Search incidents and services" aria-label="Search incidents and services"/><div className="tl-search-results">{searchIncidents.map(i=><button key={i.id} onClick={()=>{setIncidentId(i.id);setPage('Incidents');setSearchOpen(false)}}><Siren size={14}/><span><b>{i.title}</b><small>Incident · {i.status}</small></span></button>)}{searchServices.map(c=><button key={c.id} onClick={()=>{setComponentId(c.id);setPage('Services');setSearchOpen(false)}}><Boxes size={14}/><span><b>{c.name}</b><small>Service · {c.environment}</small></span></button>)}{searchTerm&&!searchIncidents.length&&!searchServices.length&&<div className="tl-search-empty">No matching incidents or services in this project.</div>}{!searchTerm&&<div className="tl-search-empty">Search persisted project incidents and services. Press Esc to close.</div>}</div></section></div>}
  {(busy||error||notice)&&<div className="tl-feedback">{busy&&<div className="tl-loading" role="status">Working…</div>}{notice&&<div className="tl-notice" role="status">{notice}</div>}{error&&<div className="tl-error" role="alert">{error}</div>}</div>}
  {activeProject&&page==='Experience memory'&&<MemoryRecallFlow query={query} status={memoryStatus} returnedCount={memories.length}/>}
  {activeProject&&page==='Memory Explorer'&&session&&<MemoryExplorer key={activeProject.id} token={session.token} projectId={activeProject.id} components={projectComponents} incidents={projectIncidents} canWrite={profile?.role==='admin'||activeProject.membership_role==='project_admin'||activeProject.membership_role==='engineer'} canAdmin={profile?.role==='admin'||activeProject.membership_role==='project_admin'} onEvidenceClick={id=>{setEvidenceFilter(id);setPage('Evidence')}}/>}
  {page==='Projects'&&<>
    <div className="tl-section-intro"><div><h2>Project management</h2><p>Projects listed here are limited to the authenticated organization and the memberships returned by the API.</p></div></div>
    <AppCard><label className="tl-label">Search accessible projects<input aria-label="Search projects" value={projectSearch} onChange={e=>setProjectSearch(e.target.value)} placeholder="Search by project name or slug"/></label>
      <div className="tl-project-list">{filteredProjects.map(project=><button key={project.id} className={`tl-project-card ${project.id===projectId?'selected':''}`} aria-label={`${project.name}, ${project.slug}, ${project.membership_role??'accessible member'}`} aria-pressed={project.id===projectId} onClick={()=>setProjectId(project.id)}><span><b>{project.name}</b><small>{project.slug}</small></span><small>{project.membership_role??'Accessible member'}</small></button>)}</div>
      {!filteredProjects.length&&<Empty text={projects.length?'No accessible projects match this search.':'No projects are available to this account.'}/>}
    </AppCard>
    {activeProject&&<AppCard><div className="tl-card-head"><div><h3>{activeProject.name}</h3><p className="tl-muted">Project details from the active, authorized project scope.</p></div></div>
      <dl className="tl-project-details"><div><dt>Project ID</dt><dd>{activeProject.id}</dd></div><div><dt>Slug</dt><dd>{activeProject.slug}</dd></div><div><dt>Organization</dt><dd>{org?.name??'—'} · {org?.slug??'—'}</dd></div><div><dt>Your role</dt><dd>{activeProject.membership_role??profile?.role??'—'}</dd></div><div><dt>Registered services</dt><dd>{projectComponents.length}</dd></div><div><dt>Incidents</dt><dd>{projectIncidents.length}</dd></div></dl>
      {(activeProject.membership_role==='organization_admin'||activeProject.membership_role==='project_admin'||profile?.role==='admin')&&<form className="tl-form-grid" key={activeProject.id} onSubmit={e=>void updateActiveProject(e)}><label>Project name<input name="name" defaultValue={activeProject.name} required minLength={1} maxLength={200}/></label><label>Project slug<input name="slug" defaultValue={activeProject.slug} required pattern="[a-z0-9]+(?:-[a-z0-9]+)*" maxLength={100}/></label><button className="tl-primary" disabled={busy}>Save project details</button></form>}
      <p className="tl-muted">Project deletion and archival are not offered: this release has no safe operational-history lifecycle policy, so existing incidents, evidence, outcomes and credentials are preserved.</p>
    </AppCard>}
    {profile?.role==='admin'&&<AppCard><h3>Create project</h3><form className="tl-inline-form" onSubmit={e=>void formPost<Project>(e,'/api/v1/projects',fd=>({name:fd.get('name'),slug:fd.get('slug')}),'Project created.',created=>{setProjectId(created.id);setPage('Projects')})}><input name="name" required minLength={1} maxLength={200} placeholder="Project name"/><input name="slug" required pattern="[a-z0-9]+(?:-[a-z0-9]+)*" maxLength={100} placeholder="project-slug"/><button disabled={busy}>Create project</button></form></AppCard>}
  </>}
  {!activeProject&&page!=='Projects'&&<AppCard><h2>Create a project to begin</h2><form className="tl-inline-form" onSubmit={e=>void formPost<Project>(e,'/api/v1/projects',fd=>({name:fd.get('name'),slug:fd.get('slug')}),'Project created.',created=>setProjectId(created.id))}><input name="name" required minLength={1} maxLength={200} placeholder="Project name"/><input name="slug" required pattern="[a-z0-9]+(?:-[a-z0-9]+)*" maxLength={100} placeholder="project-slug"/><button disabled={busy}>Create project</button></form></AppCard>}
  {activeProject&&page==='Overview'&&<>
    <SreAnalyticsDashboard compact project={activeProject} token={session.token} components={projectComponents}
      onOpenService={id=>{setComponentId(id);setPage('Services')}}
      onOpenIncident={id=>{setIncidentId(id);setPage('Incidents')}}
      onOpenAnalytics={()=>setPage('Analytics')}/>
    <details className="tl-card tl-demo-walkthrough">
      <summary><span><b>Run the architecture-aware incident demo</b><small>Telemetry → incident → independent investigation → Arbiter verification → confirmed learning</small></span></summary>
      <p>Use the isolated Orders API / Legacy Worker lab. Read the <a className="tl-link" href="https://github.com/haritejameesala/Tracelens_AI/blob/feat/demo-excellence-minimal-improvements/examples/tracelens-e2e-lab/TRACE_LENS_GUIDE.md" target="_blank" rel="noreferrer">workload setup</a> and <a className="tl-link" href="https://github.com/haritejameesala/Tracelens_AI/blob/feat/demo-excellence-minimal-improvements/examples/tracelens-e2e-lab/DEMO_GUIDE.md" target="_blank" rel="noreferrer">canonical product walkthrough</a>. The workload and seeded architecture evidence are synthetic.</p>
      <pre className="tl-demo-commands">export TRACE_LENS_DEMO_PASSWORD='unique-local-password-at-least-16-chars'
examples/tracelens-e2e-lab/scripts/demo-prepare.sh
examples/tracelens-e2e-lab/scripts/demo-verify.sh</pre>
      <ol>
        <li><b>Observe the baseline.</b> Query project-scoped OTLP data and distinguish the selected synthetic/production classification. <button className="tl-link" onClick={()=>setPage('Telemetry')}>Open observability</button></li>
        <li><b>Trigger the controlled fault.</b> Run the lab’s exhaustion scenario, then open its correlated alert or incident. <button className="tl-link" onClick={()=>setPage('Incidents')}>Open incidents</button></li>
        <li><b>Compare independent views.</b> Start an investigation from the incident. Review the Lead hypothesis, Blind and Falsification Challenger findings, evidence provenance, then the deterministic Arbiter verdict separately. <button className="tl-link" onClick={()=>setPage('Investigations')}>Open investigations</button></li>
        <li><b>Re-check historical assumptions.</b> Review recorded architecture and run the deterministic verifier; a prior fix is not applicable merely because it worked before. <button className="tl-link" onClick={()=>setPage('Verification')}>Open verification</button></li>
        <li><b>Confirm and learn.</b> Resolve the incident with an engineer-confirmed outcome, inspect its retention state and evidence in Memory Explorer, then repeat the scenario to compare history. <button className="tl-link" onClick={()=>setPage('Memory Explorer')}>Open Memory Explorer</button></li>
      </ol>
      <p className="tl-muted">Memory and model hypotheses remain advisory; only recorded evidence and the deterministic Arbiter determine verification. Hindsight retention requires credentials; PostgreSQL remains the durable record.</p>
    </details>
  </>}
  {activeProject&&page==='Incidents'&&<><div className="tl-section-intro"><div><h2>Incident response</h2><p>Search, filter and inspect persisted incident evidence, investigation history, architecture context and follow-ups. The list is bounded to the 100 latest accessible incidents.</p></div></div><AppCard><h3>Record an incident</h3><form className="tl-form-grid" onSubmit={e=>void formPost<Incident>(e,'/api/v1/incidents',fd=>({project_id:projectId,title:fd.get('title'),description:fd.get('description')}),'Incident created.',r=>setIncidentId(r.id))}><input name="title" required placeholder="Incident title"/><input name="description" placeholder="Impact and symptoms"/><button disabled={busy}>{busy?'Saving…':'Create incident'}</button></form></AppCard><div className="tl-two-col tl-incident-layout"><AppCard><CardHead title={`${visibleIncidents.length} matching incidents`}/><div className="tl-incident-filters"><label>Search<input aria-label="Search incidents" value={incidentSearch} onChange={e=>setIncidentSearch(e.target.value)} placeholder="Title, description, or ID"/></label><label>Status<select aria-label="Incident status filter" value={incidentStatusFilter} onChange={e=>setIncidentStatusFilter(e.target.value)}><option value="all">All statuses</option><option value="open">Open</option><option value="resolved">Resolved</option></select></label><label>Severity from linked alerts<select aria-label="Incident severity filter" value={incidentSeverityFilter} onChange={e=>setIncidentSeverityFilter(e.target.value)}><option value="all">All severities</option><option value="critical">Critical</option><option value="warning">Warning</option><option value="info">Info</option></select></label><label>Linked service<select aria-label="Incident service filter" value={incidentServiceFilter} onChange={e=>setIncidentServiceFilter(e.target.value)}><option value="all">All services</option>{projectComponents.map(component=><option key={component.id} value={component.id}>{component.name}</option>)}</select></label><label>Occurred within<select aria-label="Incident time filter" value={incidentRangeFilter} onChange={e=>setIncidentRangeFilter(e.target.value)}><option value="all">All loaded dates</option><option value="1">1 hour</option><option value="6">6 hours</option><option value="24">24 hours</option><option value="168">7 days</option></select></label></div><div className="tl-list">{visibleIncidents.map(i=><button className={`tl-list-row ${incidentId===i.id?'selected':''}`} key={i.id} onClick={()=>setIncidentId(i.id)}><span className={i.status==='resolved'?'tl-check':'tl-warning'}>{i.status==='resolved'?<CheckCircle2 size={16}/>:<AlertTriangle size={16}/>}</span><span><b>{i.title}</b><small>{i.status} · {date(i.occurred_at)} · {alerts.filter(alert=>alert.incident_id===i.id).map(alert=>alert.severity).join(', ')||'severity not recorded'}</small><small>Incident ID {i.id}</small></span></button>)}{!visibleIncidents.length&&<Empty text={projectIncidents.length?'No incidents match the selected filters.':'Create an incident to start an investigation.'}/>}</div></AppCard><div className="tl-stack">{selectedIncident?<><AppCard><div className="tl-detail-heading"><div><span className="eyebrow">{selectedIncident.status.toUpperCase()}</span><h2>{selectedIncident.title}</h2><p>{selectedIncident.description||'No description provided.'}</p><small>Occurred {date(selectedIncident.occurred_at)} · {selectedIncident.status==='resolved'?'resolution time is not recorded':`currently open for ${Math.max(0,Math.floor((Date.now()-new Date(selectedIncident.occurred_at).getTime())/60000))} minutes`}</small></div></div><label className="tl-label">Service for investigation<select value={componentId} onChange={e=>setComponentId(e.target.value)}><option value="">Choose service</option>{projectComponents.map(c=><option key={c.id} value={c.id}>{c.name} · {c.environment}</option>)}</select></label><div className="tl-actions"><button className="tl-primary" disabled={busy||!activeComponent} aria-busy={busy} onClick={()=>void investigate()}>{busy?<><span className="tl-spinner"/> Investigating…</>:'Run AI investigation'}</button><button className="tl-secondary" disabled={!activeComponent} onClick={()=>setPage('Verification')}>Open remediation verification →</button></div></AppCard><EvidenceForm session={session} incident={selectedIncident} component={activeComponent} busy={busy} onDone={()=>void refresh(session.token,true)}/>{selectedIncident.status!=='resolved'&&<ResolveForm session={session} incident={selectedIncident} component={activeComponent} busy={busy} onDone={()=>void refresh(session.token,true)}/ >}{investigation&&investigation.incident_id===selectedIncident.id&&<InvestigationView data={investigation}/>}<IncidentWorkspacePanel incident={selectedIncident} token={session.token} onOpenInvestigation={id=>{void apiRequest<Investigation>(`/api/v1/investigations/${id}`,session.token).then(setInvestigation).catch(reason=>setError(reason instanceof Error?reason.message:'Saved investigation unavailable'))}}/></>:<AppCard><Empty text="Select an incident from the list or create one above."/></AppCard>}</div></div></>}
  {activeProject&&page==='Verification'&&<><div className="tl-section-intro"><div><h2>Independent remediation verification</h2><p>Historical strategies are re-evaluated against selected incident scope, current architecture and authoritative evidence. The Arbiter verdict is deterministic; prior success alone is not proof of applicability.</p></div></div><AppCard><div className="tl-analytics-filters"><label>Incident<select aria-label="Verification incident" value={incidentId} onChange={event=>{setIncidentId(event.target.value);setRemediations([])}}><option value="">Choose an incident</option>{projectIncidents.map(item=><option key={item.id} value={item.id}>{item.title} · {item.status}</option>)}</select></label><label>Service and environment<select aria-label="Verification service" value={componentId} onChange={event=>setComponentId(event.target.value)}><option value="">Choose a service</option>{projectComponents.map(item=><option key={item.id} value={item.id}>{item.name} · {item.environment}</option>)}</select></label><label>Historical query<input value={query} onChange={event=>setQuery(event.target.value)} placeholder="Search prior remediations"/></label><button className="tl-primary" disabled={busy||!selectedIncident||!activeComponent} aria-busy={busy} onClick={()=>void retrieve()}>{busy?<><span className="tl-spinner"/> Searching…</>:'Find historical remediations'}</button></div>{!selectedIncident&&<p className="tl-analytics-chart-empty">Select an incident to scope the historical remediation search.</p>}{remediations.map(item=><article className="tl-remediation" key={item.id}><div><b>{item.title}</b><p>{item.strategy}</p><small>Historical recommendation · current applicability not yet evaluated</small></div><button className="tl-secondary" disabled={busy||!activeComponent} onClick={()=>void verify(item.id)}>Run deterministic verification</button>{verdicts[item.id]&&<VerificationView verification={verdicts[item.id]}/>}</article>)}{selectedIncident&&activeComponent&&!remediations.length&&!busy&&<p className="tl-analytics-chart-empty">No historical remediations loaded for this incident. Run the scoped search above.</p>}</AppCard><AppCard><div className="tl-card-head"><div><h3>Current architecture facts</h3><p className="tl-muted">Recorded architecture and supporting evidence are inspectable before trusting a verdict.</p></div><button className="tl-secondary" disabled={!activeComponent||busy} onClick={()=>void loadArchitecture()}>Refresh architecture history</button></div>{events.map(event=><article className="tl-event" key={event.id}><Network size={15}/><span><b>{event.event_kind.replaceAll('_',' ')}{event.attribute_path?`: ${event.attribute_path}`:''}</b><small>{String(event.value??'')} · valid {date(event.valid_from)} · evidence {event.evidence_id}</small></span></article>)}{!events.length&&<p className="tl-analytics-chart-empty">No architecture events have been loaded for this service.</p>}</AppCard></>}
  {activeProject&&page==='Alerts'&&<><div className="tl-section-intro"><div><h2>Alert ingestion & correlation</h2><p>Authenticated alert events are persisted, deduplicated by provider ID and correlated by service fingerprint into incidents.</p></div></div><AppCard><CardHead title="Create provider ingest key"/><form className="tl-inline-form" onSubmit={e=>void formPost<{ingest_key:string}>(e,'/api/v1/alert-ingest-keys',fd=>({project_id:projectId,name:fd.get('name')}),'Ingest key created.',r=>setNewIngestKey(r.ingest_key))}><input name="name" required minLength={2} placeholder="prometheus-alertmanager"/><button disabled={busy}>Generate key</button></form>{newIngestKey&&<div className="tl-callout"><ShieldCheck size={15}/>Copy this key now; it is only returned once. <code>{newIngestKey}</code><button className="tl-link" onClick={()=>void navigator.clipboard?.writeText(newIngestKey)}>Copy key</button></div>}<p className="tl-muted">For Alertmanager, POST webhook JSON to <code>/api/v1/alerts/alertmanager</code> with this value as a Bearer token. Alert labels must identify a registered service as <code>service.name</code>, <code>service_name</code>, <code>service</code>, or <code>app</code>; firing groups create or correlate incidents and resolved notifications close matching alerts. Normalized integrations may also POST to <code>/api/v1/alerts/ingest</code>.</p></AppCard><AppCard><CardHead title={`${alerts.filter(a=>a.status!=='resolved').length} active alerts`}/>{alerts.map(alert=><div className="tl-alert-row" key={alert.id}><span className="tl-warning"><Bell size={15}/></span><div className="tl-alert-copy"><b>{alert.title}</b><small>{alert.severity} · {alert.status} · {alert.provider} · {alert.occurrence_count} occurrence(s) · last seen {date(alert.last_seen_at)}</small><small>{alert.description||'No description supplied'} · {projectComponents.find(c=>c.id===alert.component_id)?.name??'Service'}</small></div>{alert.incident_id&&<button className="tl-link" onClick={()=>{setIncidentId(alert.incident_id!);setPage('Incidents')}}>Open incident</button>}{alert.status==='active'&&<button className="tl-secondary" onClick={()=>void updateAlert(alert,'acknowledge')}>Acknowledge</button>}{alert.status!=='resolved'&&<button className="tl-secondary" onClick={()=>void updateAlert(alert,'resolve')}>Resolve alert</button>}</div>)}{!alerts.length&&<Empty text="No ingested alerts for this project. Generate a provider key and send an alert to begin."/>}</AppCard></>}
  {activeProject&&page==='Follow-ups'&&<>
    <div className="tl-section-intro"><div><h2>Follow-up work</h2><p>Track actions agreed after an incident. Changing a status updates the project record; it does not change production systems.</p></div></div>
    <div className="tl-workflow-summary">
      {['open','in_progress','done','cancelled'].map(status=><div key={status}><b>{followups.filter(item=>item.status===status).length}</b><span>{status.replace('_',' ')}</span></div>)}
    </div>
    <AppCard><h3>Create a follow-up action</h3><form className="tl-form-grid" onSubmit={e=>void formPost<FollowUpRecord>(e,'/api/v1/follow-ups',fd=>({incident_id:fd.get('incident_id'),title:fd.get('title'),description:fd.get('description'),due_at:fd.get('due_at')?new Date(String(fd.get('due_at'))).toISOString():null}),'Follow-up created.',created=>setFollowups(items=>[created,...items.filter(item=>item.id!==created.id)]))}>
      <label><span>Related incident</span><select name="incident_id" required defaultValue=""><option value="" disabled>Select an incident</option>{projectIncidents.map(i=><option key={i.id} value={i.id}>{i.title}</option>)}</select></label>
      <label><span>Action to complete</span><input name="title" required minLength={2} placeholder="Action item"/></label>
      <label><span>Details or acceptance criteria</span><input name="description" placeholder="Details / acceptance criteria"/></label>
      <label><span>Due date (optional)</span><input name="due_at" type="datetime-local"/></label>
      <button className="tl-primary" disabled={busy||!projectIncidents.length}>Create follow-up</button>
    </form>{!projectIncidents.length&&<p className="tl-visual-empty">Create an incident before adding follow-up work.</p>}</AppCard>
    <AppCard><CardHead title="Tracked work" /><p className="tl-muted">Items are scoped to this project. Use each status menu to record progress.</p>
      {followups.map(item=><div className="tl-alert-row" key={item.id}><CheckCircle2 size={18}/><div className="tl-alert-copy"><b>{item.title}</b><small>{incidents.find(i=>i.id===item.incident_id)?.title??'Incident'} · {item.due_at?`due ${date(item.due_at)} · `:''}<StatusBadge value={item.status}/></small><small>{item.description||'No additional details.'}</small></div><label className="tl-followup-status"><span className="sr-only">Update {item.title} status</span><select aria-label={`Update ${item.title} status`} value={item.status} onChange={e=>void updateFollowup(item,e.target.value)}>{['open','in_progress','done','cancelled'].map(status=><option key={status} value={status}>{status.replace('_',' ')}</option>)}</select></label></div>)}
      {!followups.length&&<Empty text="No follow-up actions yet. Create one above to track work linked to an incident."/>}
    </AppCard>
  </>}
  {activeProject&&(page==='Services'||page==='Architecture')&&<>
    <div className="tl-section-intro"><div><h2>{page==='Architecture'?'Architecture history':'Service architecture'}</h2><p>Temporal state and dependency edges are reconstructed from recorded architecture events.</p></div><div className="tl-actions">{page==='Services'&&<button className="tl-primary" onClick={()=>setShowNewComponent(x=>!x)}>Add service</button>}<button className="tl-secondary" onClick={()=>void loadArchitecture()} disabled={!activeComponent||busy}>Refresh architecture</button></div></div>
    {showNewComponent&&<AppCard><form className="tl-form-grid" onSubmit={e=>void formPost<ComponentRecord>(e,'/api/v1/components',fd=>({project_id:projectId,external_id:fd.get('external_id'),name:fd.get('name'),kind:fd.get('kind'),environment:fd.get('environment')||'production',region:fd.get('region')||null,attributes:{}}),'Service added.',r=>{setComponentId(r.id);setShowNewComponent(false)})}><input name="name" required placeholder="Service name"/><input name="external_id" required placeholder="orders-api"/><input name="kind" required placeholder="api / worker / database"/><input name="environment" defaultValue="production"/><input name="region" placeholder="Region (optional)"/><button disabled={busy}>Save service</button></form></AppCard>}
    {page==='Services'&&activeComponent&&<ServiceObservabilityWorkspace component={activeComponent} token={session.token}/>}
    <div className="tl-two-col"><AppCard><CardHead title="Services"/>{projectComponents.map(c=><button className={`tl-list-row ${componentId===c.id?'selected':''}`} key={c.id} onClick={()=>setComponentId(c.id)}><span className="tl-service-icon"><Activity size={15}/></span><span><b>{c.name}</b><small>{c.external_id} · {c.kind} · {c.environment}</small></span><em>›</em></button>)}{!projectComponents.length&&<Empty text="Register a service to begin architecture tracking."/>}</AppCard>
      <AppCard>{activeComponent?<><CardHead title={activeComponent.name} action="Load current state & history" onClick={()=>void loadArchitecture()}/><p className="tl-muted">Identity {activeComponent.external_id} · {activeComponent.environment}{activeComponent.region?` / ${activeComponent.region}`:''}</p>
        {architectureState&&<><h4>Recorded dependencies</h4><ArchitectureDependencyGraph service={activeComponent} dependencies={architectureState.dependencies} components={projectComponents} onSelect={id=>{const target=projectComponents.find(component=>component.id===id);if(target){setComponentId(target.id);void loadArchitecture(target)}}}/><p className="tl-architecture-scope">State valid at {date(architectureState.valid_time)} · known at {date(architectureState.known_at)} · environment {architectureState.environment}{architectureState.region?` · ${architectureState.region}`:''}</p><h4>Current recorded attributes</h4>{Object.entries(architectureState.attributes).map(([key,value])=><div className="tl-attribute" key={key}><code>{key}</code><b>{JSON.stringify(value)}</b></div>)}{Object.keys(architectureState.conflicts).length>0&&<div className="tl-error"><b>Conflicting architecture evidence</b><p>More than one recorded value exists for: {Object.keys(architectureState.conflicts).join(', ')}. Review event provenance before relying on this state.</p></div>}</>}
        <h4>Append-only architecture history</h4><div className="tl-event-list">{events.map(ev=><div className="tl-event" key={ev.id}><Network size={15}/><span><b>{ev.event_kind.replaceAll('_',' ')}{ev.attribute_path?`: ${ev.attribute_path}`:''}</b><small>{String(ev.value??'dependency change')} · valid {date(ev.valid_from)}</small><small>Event {ev.id} · evidence {ev.evidence_id}</small>{ev.note&&<small>{ev.note}</small>}</span></div>)}{!events.length&&<Empty text="Load the architecture event history. Events include validity time and evidence provenance."/>}</div>
      </>:<Empty text="Choose a service to inspect its current dependency map and timeline."/>}</AppCard>
    </div>
  </>}
  {activeProject&&page==='Evidence'&&<><div className="tl-section-intro"><div><h2>Evidence and source records</h2><p>Evidence supports investigations. User-submitted notes remain unverified; trusted adapters alone can assign provider authority.</p></div></div><EvidenceForm session={session} incident={selectedIncident} component={activeComponent} busy={busy} onDone={()=>void refresh(session.token,true)}/><AppCard><div className="tl-card-head"><div><h3>{visibleEvidence.length} matching records</h3><p className="tl-muted">Payloads are preserved for review; authority labels describe how each record entered the system.</p></div><label className="tl-evidence-filter"><span>Filter evidence</span><input value={evidenceFilter} onChange={e=>setEvidenceFilter(e.target.value)} placeholder="Source, reference, or type"/></label></div>{visibleEvidence.map(ev=><div className="tl-evidence-row" key={ev.id}><span className={`authority-pill ${ev.authority}`} title={`Source authority: ${ev.authority}`}>{ev.authority.replaceAll('_',' ')}</span><div><b>{ev.evidence_type.replaceAll('_',' ')}</b><small>{ev.provider} · {ev.source_ref} · observed {date(ev.observed_at)}</small><small>Service {components.find(c=>c.id===ev.component_id)?.name??'unscoped'} · {ev.environment??'environment unknown'} · {ev.source_kind.replaceAll('_',' ')}{ev.verified_at?` · verified ${date(ev.verified_at)}`:''}</small><details><summary>Inspect original payload</summary><pre>{JSON.stringify(ev.payload,null,2)}</pre></details></div></div>)}{!visibleEvidence.length&&<Empty text={projectEvidence.length?'No evidence matches that filter. Clear the search to see all records.':'No evidence records yet. Add a human note above or connect a trusted provider.'}/>}</AppCard></>}
  {activeProject&&page==='Telemetry'&&<><div className="tl-section-intro"><div><h2>Service telemetry</h2><p>Services are discovered from actual project-scoped OTLP records. Provider backends remain separate sources.</p></div><div className="tl-label"><label>Service<select aria-label="Telemetry service" value={componentId} onChange={e=>setComponentId(e.target.value)}>{(discoveredServices?.services??[]).map(s=><option key={s.component_id} value={s.component_id}>{s.service_name} · {s.environment}{s.region?` · ${s.region}`:''}</option>)}</select></label><label>Time window<select aria-label="Telemetry time window" value={telemetryWindow} onChange={e=>setTelemetryWindow(e.target.value)}><option value="1">Last hour</option><option value="6">Last 6 hours</option><option value="24">Last 24 hours</option></select></label></div></div><AppCard><div className="tl-card-head"><div><h3>Query connected sources</h3><p className="tl-muted">Project {activeProject.name}. OTLP ownership is resolved from the ingestion credential.</p></div><button className="tl-primary" disabled={busy||!activeComponent} aria-busy={busy} onClick={()=>void loadTelemetry()}>{busy?'Querying…':'Query telemetry sources'}</button></div>{discoveredServices?.status==='connected_empty'&&<Empty text="No OTLP services with records in this time window. This is an empty result, not a provider connection failure."/>}{discoveredServices?.services.map(s=><small key={s.component_id} className="tl-muted">Discovered {s.service_name}: {s.counts.traces} traces · {s.counts.metrics} metrics · {s.counts.logs} logs</small>)}{!activeComponent&&discoveredServices?.services.length===0&&<Empty text="No telemetry services discovered for this project and time window."/>}{telemetry&&<><div className="tl-telemetry-head"><span>{telemetry.scope.service_name} · {telemetry.scope.environment}{telemetry.scope.region?` · ${telemetry.scope.region}`:''}</span><small>{date(telemetry.scope.start)} – {date(telemetry.scope.end)}</small></div>{telemetry.grafana?.dashboard_url&&<p><a className="tl-secondary" href={telemetry.grafana.dashboard_url} target="_blank" rel="noreferrer">Open scoped Grafana dashboard ↗</a></p>}{telemetry.grafana?.status==='insufficiently_scoped'&&<p className="tl-muted">Grafana link suppressed: provider-side project isolation is not verified.</p>}<div className="tl-three-col">{Object.entries(telemetry.sources).map(([provider,source])=><div className="tl-provider-card" key={provider}><span className="eyebrow">{provider}</span><StatusBadge value={source.status}/>{'connectivity_status' in source&&source.connectivity_status&&<small>Provider connectivity: <StatusBadge value={source.connectivity_status}/></small>}{'query_status' in source&&source.query_status&&<small>Metric query completeness: <StatusBadge value={source.query_status}/>{source.successful_queries!==undefined&&source.total_queries!==undefined?` (${source.successful_queries}/${source.total_queries})`:''}</small>}{source.scope_status==='unverified'&&<small>Project provenance unverified; external samples withheld.</small>}{source.scope_status==='verified'&&<small>Scope verified: authenticated project credential.</small>}{'trust_summary' in source&&source.trust_summary&&<><small>Evidence authority: {Object.entries(source.trust_summary.evidence_authority).map(([state,count])=>`${count} ${state}`).join(', ')||'none'}</small><small>Credential classification: {Object.entries(source.trust_summary.credential_classification).map(([state,count])=>`${count} ${state}`).join(', ')||'none'}</small></>}<small>{'logs' in source?`${source.traces.length} traces · ${source.metrics.length} metrics · ${source.logs.length} logs`:'traces' in source?`${source.traces.length} traces`:'metrics' in source?`${source.metrics.length} metric series`:`${source.streams.length} log streams`}</small>{source.errors?.map(err=><small className="tl-error" key={err}>Source error: {err}</small>)}<details><summary>Inspect source status</summary><pre>{JSON.stringify(source,null,2)}</pre></details></div>)}</div><h3 className="tl-subsection-title">External provider samples</h3><Empty text="Prometheus, Tempo and Loki samples are withheld because this deployment has no authenticated project-provenance boundary for those providers."/><TelemetrySignalSamples traces={[...(telemetry.sources.otlp?.traces??[])]} logs={[...(telemetry.sources.otlp?.logs??[])]}/><p className="tl-muted">External Prometheus, Tempo and Loki samples are withheld unless project ownership is independently verifiable. Authenticated project-scoped OTLP records remain available here.</p></>}</AppCard></>}
  {activeProject&&page==='Investigations'&&<><div className="tl-section-intro"><div><h2>Investigation reports</h2><p>Review the recorded explanation, supporting evidence, recommended checks, and deterministic Arbiter decisions. AI suggestions are advisory.</p></div><button className="tl-primary" disabled={busy} onClick={()=>void loadInvestigations()}>{busy?'Loading reports…':'Load investigation history'}</button></div>{investigations.map(run=><AppCard key={run.id}><div className="tl-card-head"><div><span className="eyebrow">Saved {date(run.created_at)}</span><h3>{incidents.find(i=>i.id===run.incident_id)?.title??'Incident investigation'}</h3></div><div className="tl-investigation-status"><StatusBadge value={run.report.ai_status}/><StatusBadge value={run.report.memory_status}/></div></div><p className="tl-investigation-summary">{run.report.summary}</p><div className="tl-insight-strip"><span>{run.report.hypotheses.length} hypotheses</span><span>{run.report.provenance.evidence_ids.length} evidence references</span><span>{run.report.verification.length} deterministic checks</span></div><h4>Investigation timeline</h4><InvestigationTimeline events={run.report.timeline}/><h4>Possible explanations to review</h4>{run.report.hypotheses.map((hypothesis,index)=><div className="tl-hypothesis" key={`${hypothesis.title}-${index}`}><b>{hypothesis.title}</b><p>{hypothesis.rationale}</p><small>Evidence references: {hypothesis.evidence_ids.join(', ')||'none recorded'}</small></div>)}{!run.report.hypotheses.length&&<p className="tl-visual-empty">This report has no generated hypotheses.</p>}<h4>Arbiter checks</h4>{run.report.verification.map(v=><div className={`tl-mini-verdict ${v.verdict.toLowerCase()}`} key={v.verification_id}><StatusBadge value={v.verdict}/><details><summary>Why this decision?</summary><pre>{JSON.stringify(v.explanation,null,2)}</pre></details></div>)}{!run.report.verification.length&&<p className="tl-visual-empty">No historical remediation checks were included in this investigation.</p>}<p className="tl-muted">Telemetry references: {run.report.provenance.telemetry_refs?.join(', ')||'none recorded'}</p><details><summary>Inspect complete evidence provenance</summary><p>Evidence IDs: {run.report.provenance.evidence_ids.join(', ')||'none'}<br/>Architecture event IDs: {run.report.provenance.architecture_event_ids.join(', ')||'none'}</p></details></AppCard>)}{!investigations.length&&<AppCard><Empty text="No investigation reports loaded. Load history to review saved reports, or start an investigation from an incident."/></AppCard>}</>}
  {activeProject&&page==='Experience memory'&&<><div className="tl-section-intro"><div><h2>Experience memory</h2><p>Confirmed outcomes are retained per organization. Historical memory is advisory; the Arbiter remains authoritative.</p></div></div><AppCard><form className="tl-inline-form" onSubmit={e=>{e.preventDefault();void recall()}}><input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Recall similar incidents"/><button disabled={busy}>Recall from Hindsight</button></form><div className="tl-memory-status">Hindsight status: <b>{memoryStatus}</b>{memoryStatus==='not_configured'&&<span> · local confirmed outcomes remain available</span>}</div>{memories.map((m,i)=><article className="tl-memory" key={m.id||i}><Brain size={16}/><div><b>Recalled experience</b><p>{m.text}</p><small>{m.id}</small></div></article>)}{!memories.length&&<Empty text="Run recall to search Hindsight Cloud. Provider failures remain visible; local post-mortems are listed below."/>}</AppCard><AppCard><CardHead title="Locally confirmed incident outcomes"/>{outcomes.map(o=><div className="tl-outcome-row" key={o.id}><div><b>{incidents.find(i=>i.id===o.incident_id)?.title??'Incident outcome'}</b><small>{o.root_cause}</small><small>Memory: {o.memory_status}{o.memory_error?` · ${o.memory_error}`:''}</small></div>{o.memory_status!=='retained'&&<button className="tl-secondary" onClick={()=>void apiRequest<Outcome>(`/api/v1/outcomes/${o.id}/retain`,session.token,{method:'POST'}).then(()=>refresh(session.token,true)).catch(e=>setError(String(e)))}>Retry retention</button>}</div>)}{!outcomes.length&&<Empty text="Resolved incidents become confirmed local experiences here."/>}</AppCard></>}
  {activeProject&&page==='Post-mortems'&&<><div className="tl-section-intro"><div><h2>Post-mortems</h2><p>Resolution records capture engineer-confirmed root cause, action, outcome and lessons.</p></div></div>{outcomes.map(o=><AppCard key={o.id}><span className="eyebrow">CONFIRMED · {date(o.confirmed_at)}</span><h3>{incidents.find(i=>i.id===o.incident_id)?.title??'Resolved incident'}</h3><p><b>Root cause</b> · {o.root_cause}</p><p><b>Remediation</b> · {o.remediation}</p><p><b>Outcome</b> · {o.outcome}</p><p><b>Lessons</b> · {o.lessons||'—'}</p><span className="tl-memory-status">Hindsight: {o.memory_status}</span></AppCard>)}{!outcomes.length&&<AppCard><Empty text="No confirmed post-mortems. Resolve an incident from its incident workspace."/></AppCard>}</>}
  {activeProject&&page==='Analytics'&&<SreAnalyticsDashboard project={activeProject} token={session.token} components={projectComponents} onOpenService={id=>{setComponentId(id);setPage('Services')}} onOpenIncident={id=>{setIncidentId(id);setPage('Incidents')}}/>}
  {activeProject&&page==='Team & settings'&&<>
    <AccessAdministration session={session} organization={org} project={activeProject} profile={profile}
      onManageProjects={()=>setPage('Projects')}/>
  </>}
  <footer className="tl-footer"><span><i/> {telemetry?.sources.prometheus.status==='synthetic'?'Synthetic telemetry fixture':'Telemetry integration status shown per query'}</span><span>TraceLens 2.0 · Architecture-aware incident response</span></footer>
  </main></div>
}

type AccessTab = 'Organization'|'Team'|'Invitations'|'Project members'|'OTLP credentials'|'Alert keys'
type AccessAdminProps = {session:Session;organization:Organization|null;project:Project;profile:Profile|null;onManageProjects:()=>void}
type TeamMember = {user_id:string;email:string;organization_role:string;project_memberships:Array<{user_id:string;email:string;project_id:string;project_name?:string|null;role:string}>}
type Invite = {id:string;project_id:string;email:string;role:string;expires_at:string;accepted_at:string|null;revoked_at:string|null;created_at:string;status:'pending'|'accepted'|'expired'|'revoked'}
type Credential = {id:string;project_id:string;name:string;trust_classification:'pending_review'|'production'|'synthetic_lab';created_at:string;expires_at:string;revoked_at:string|null;trust_reviewed_at:string|null}
type AlertKey = {id:string;project_id:string;name:string;created_at:string;revoked_at:string|null;status:'active'|'revoked'}

function AccessAdministration({session,organization,project,profile,onManageProjects}:AccessAdminProps) {
  const [tab,setTab]=useState<AccessTab>('Organization')
  const [members,setMembers]=useState<TeamMember[]>([])
  const [projectMembers,setProjectMembers]=useState<Array<{user_id:string;email:string;project_id:string;role:string}>>([])
  const [invitations,setInvitations]=useState<Invite[]>([])
  const [credentials,setCredentials]=useState<Credential[]>([])
  const [keys,setKeys]=useState<AlertKey[]>([])
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const [notice,setNotice]=useState('')
  const [oneTimeSecret,setOneTimeSecret]=useState('')
  const [oneTimeLabel,setOneTimeLabel]=useState('')
  const orgAdmin=profile?.role==='admin'
  const projectAdmin=orgAdmin||project.membership_role==='project_admin'
  const tabs:AccessTab[]=['Organization','Team','Invitations','Project members','OTLP credentials','Alert keys']

  const reload=useCallback(async()=>{
    setBusy(true);setError('')
    try {
      if(tab==='Team') setMembers(await apiRequest<TeamMember[]>('/api/v1/organizations/members',session.token))
      if(tab==='Project members') setProjectMembers(await apiRequest(`/api/v1/projects/${project.id}/members`,session.token))
      if(tab==='Invitations') setInvitations(await apiRequest(`/api/v1/projects/${project.id}/invitations`,session.token))
      if(tab==='OTLP credentials') setCredentials(await apiRequest(`/api/v1/otlp-ingest-credentials?project_id=${encodeURIComponent(project.id)}`,session.token))
      if(tab==='Alert keys') setKeys(await apiRequest(`/api/v1/alert-ingest-keys?project_id=${encodeURIComponent(project.id)}`,session.token))
    } catch(e){setError(e instanceof Error?e.message:'Could not load access administration data')}
    finally{setBusy(false)}
  },[session,project.id,tab])
  useEffect(()=>{void reload()},[reload])

  async function submit(event:FormEvent<HTMLFormElement>,run:(data:FormData)=>Promise<void>) {
    const form=event.currentTarget
    event.preventDefault();setBusy(true);setError('');setNotice('');setOneTimeSecret('')
    try {await run(new FormData(form));form.reset();await reload();}
    catch(e){setError(e instanceof Error?e.message:'Access request failed')}
    finally{setBusy(false)}
  }
  async function revoke(path:string,what:string) {
    if(!window.confirm(`Revoke this ${what}? Existing workloads using it will stop authenticating.`))return
    setBusy(true);setError('');setNotice('')
    try{await apiRequest(path,session.token,{method:'DELETE'});setNotice(`${what} revoked.`);await reload()}
    catch(e){setError(e instanceof Error?e.message:`Could not revoke ${what}`)}finally{setBusy(false)}
  }
  async function copySecret(){try{await navigator.clipboard.writeText(oneTimeSecret);setNotice('Secret copied. This value is shown only once.')}catch{setError('Clipboard access was denied; select and copy the secret manually.')}}

  return <>
    <div className="tl-section-intro"><div><h2>Organization & access</h2><p>Manage organization settings, memberships, invitations, and project-scoped ingestion credentials.</p></div><button className="tl-secondary" onClick={onManageProjects}>Manage projects</button></div>
    <div className="tl-access-tabs" role="tablist" aria-label="Organization and access sections">{tabs.map(name=><button key={name} role="tab" aria-selected={tab===name} className={tab===name?'active':''} onClick={()=>{setTab(name);setOneTimeSecret('');setNotice('');setError('')}}>{name}</button>)}</div>
    {(busy||error||notice)&&<div className="tl-feedback">{busy&&<div role="status">Loading or saving access settings…</div>}{notice&&<div role="status" className="tl-notice">{notice}</div>}{error&&<div role="alert" className="tl-error">{error}</div>}</div>}
    {oneTimeSecret&&<AppCard><h3>{oneTimeLabel} · one-time secret</h3><p>This invitation secret is shown only once. Copy it and share it privately with the invited person. They can enter it under “Have an invitation secret?” on the login screen.</p><div className="tl-secret-row"><input aria-label="Newly created one-time secret" readOnly value={oneTimeSecret}/><button className="tl-secondary" onClick={()=>void copySecret()}>Copy secret</button></div></AppCard>}
    {tab==='Organization'&&<AppCard><h3>{organization?.name??'Organization'}</h3><dl className="tl-project-details"><div><dt>Organization ID · read only</dt><dd>{organization?.id??'—'}</dd></div><div><dt>Organization role</dt><dd>{profile?.role??'—'}</dd></div><div><dt>Current project role</dt><dd>{project.membership_role??'member'}</dd></div></dl><p>Organization administrator roles are not editable through this workspace. Project deletion and archive are unavailable to preserve operational history.</p>{orgAdmin&&<form className="tl-form-grid" onSubmit={e=>void submit(e,async data=>{const name=String(data.get('name')??'').trim(),slug=String(data.get('slug')??'').trim();if(slug!==organization?.slug&&!window.confirm('Changing the organization slug changes the login routing identifier. Continue?'))throw new Error('Organization slug change cancelled.');const updated=await apiRequest<Organization>('/api/v1/organizations/me',session.token,{method:'PUT',body:JSON.stringify({name,slug})});setNotice(`Organization ${updated.name} saved.`)})}><label>Organization name<input name="name" defaultValue={organization?.name} required minLength={2} maxLength={200}/></label><label>Organization slug<input name="slug" defaultValue={organization?.slug} required pattern="[a-z0-9]+(?:-[a-z0-9]+)*" maxLength={100}/></label><button className="tl-primary" disabled={busy}>Save organization</button></form>}</AppCard>}
    {tab==='Team'&&<AppCard><h3>Organization members</h3><p className="tl-muted">Organization roles and project memberships are shown separately. A user may belong to multiple projects.</p>{members.map(member=><article className="tl-access-row" key={member.user_id}><div><b>{member.email}</b><small>Organization role: {member.organization_role}</small><small>Projects: {member.project_memberships.length?member.project_memberships.map(m=>`${m.project_name??m.project_id} (${m.role})`).join(' · '):'No explicit project memberships'}</small></div></article>)}{!members.length&&!busy&&<Empty text="No organization members returned."/>}</AppCard>}
    {tab==='Project members'&&<AppCard><h3>{project.name} members</h3>{projectMembers.map(member=><article className="tl-access-row" key={member.user_id}><div><b>{member.email}</b><small>Project role: {member.role} · organization role is listed separately in Team</small></div>{projectAdmin&&<div className="tl-access-actions"><label>Role<select aria-label={`Change ${member.email} project role`} value={member.role} onChange={e=>{const role=e.target.value;if(role!==member.role&&!window.confirm(`Change ${member.email}'s project role to ${role}?`))return;void apiRequest(`/api/v1/projects/${project.id}/members/${member.user_id}`,session.token,{method:'PATCH',body:JSON.stringify({role})}).then(()=>reload()).catch(err=>setError(String(err)))}}><option value="project_admin">Project admin</option><option value="engineer">Engineer</option><option value="viewer">Viewer</option></select></label><button className="tl-danger" onClick={()=>void revoke(`/api/v1/projects/${project.id}/members/${member.user_id}`,'project membership')}>Remove member</button></div>}</article>)}{!projectMembers.length&&!busy&&<Empty text="No explicit project memberships are returned for this project."/>}</AppCard>}
    {tab==='Invitations'&&<><AppCard><h3>Invite to {project.name}</h3>{projectAdmin?<form className="tl-inline-form" onSubmit={e=>void submit(e,async data=>{const result=await apiRequest<{invitation_token:string}>(`/api/v1/projects/${project.id}/invitations`,session.token,{method:'POST',body:JSON.stringify({project_id:project.id,email:data.get('email'),role:data.get('role')})});setOneTimeSecret(result.invitation_token);setOneTimeLabel('Invitation secret');setNotice('Invitation created. Copy this secret and share it privately with the invited person. It expires in 7 days and can only be used once.')})}><input name="email" type="email" required aria-label="Invitee email" placeholder="teammate@example.com"/><select name="role" aria-label="Invitation role"><option value="viewer">Viewer</option><option value="engineer">Engineer</option><option value="project_admin">Project admin</option></select><button disabled={busy}>Create invitation</button></form>:<p>Project administrator access is required to create or revoke invitations.</p>}</AppCard><AppCard><h3>Invitation history</h3>{invitations.map(invite=><article className="tl-access-row" key={invite.id}><div><b>{invite.email}</b><small>{invite.role} · {invite.status} · expires {date(invite.expires_at)}</small></div>{projectAdmin&&invite.status==='pending'&&<button className="tl-danger" onClick={()=>void revoke(`/api/v1/projects/${project.id}/invitations/${invite.id}`,'invitation')}>Revoke</button>}</article>)}{!invitations.length&&!busy&&<Empty text="No project invitations."/>}</AppCard></>}
    {tab==='OTLP credentials'&&<><AppCard><h3>Create project OTLP credential</h3>{projectAdmin?<form className="tl-inline-form" onSubmit={e=>void submit(e,async data=>{const classification=String(data.get('trust_classification'));const payload:{project_id:string;name:FormDataEntryValue|null;trust_classification:string;expires_in_days:number;trust_review_note?:string}={project_id:project.id,name:data.get('name'),trust_classification:classification,expires_in_days:Number(data.get('expires_in_days'))};if(classification==='production')payload.trust_review_note=String(data.get('trust_review_note')??'');const created=await apiRequest<{credential:string;name:string}>('/api/v1/otlp-ingest-credentials',session.token,{method:'POST',body:JSON.stringify(payload)});setOneTimeSecret(created.credential);setOneTimeLabel(created.name);setNotice('Credential created. Copy it now; the raw value cannot be retrieved again.')})}><input name="name" required minLength={2} maxLength={100} aria-label="Credential name" placeholder="orders-api-prod"/><select name="trust_classification" aria-label="OTLP trust classification"><option value="synthetic_lab">Synthetic lab</option><option value="production">Production (explicit review required)</option></select><input name="expires_in_days" type="number" min={1} max={365} defaultValue={90} aria-label="Credential expiry in days"/><input name="trust_review_note" minLength={8} maxLength={500} aria-label="Production trust review note" placeholder="Required for production credentials"/><button disabled={busy}>Create credential</button></form>:<p>Project administrator access is required to manage OTLP credentials.</p>}<p className="tl-muted">Rotate by creating and deploying the replacement first; revoke the old credential only after the workload has switched.</p></AppCard><AppCard><h3>Credentials for this project</h3>{credentials.map(credential=><article className="tl-access-row" key={credential.id}><div><b>{credential.name}</b><small>Trust: {credential.trust_classification} · status: {credential.revoked_at?'revoked':Date.parse(credential.expires_at)<=Date.now()?'expired':'active'}</small><small>Created {date(credential.created_at)} · expires {date(credential.expires_at)}</small></div>{projectAdmin&&!credential.revoked_at&&<button className="tl-danger" onClick={()=>void revoke(`/api/v1/otlp-ingest-credentials/${credential.id}`,'OTLP credential')}>Revoke</button>}</article>)}{!credentials.length&&!busy&&<Empty text="No OTLP credentials for this project."/>}</AppCard></>}
    {tab==='Alert keys'&&<><AppCard><h3>Create alert-ingest key</h3>{projectAdmin?<form className="tl-inline-form" onSubmit={e=>void submit(e,async data=>{const created=await apiRequest<{ingest_key:string;name:string}>('/api/v1/alert-ingest-keys',session.token,{method:'POST',body:JSON.stringify({project_id:project.id,name:data.get('name')})});setOneTimeSecret(created.ingest_key);setOneTimeLabel(created.name);setNotice('Alert key created. Copy it now; the raw value cannot be retrieved again.')})}><input name="name" required minLength={2} maxLength={100} aria-label="Alert key name" placeholder="alertmanager-prod"/><button disabled={busy}>Create alert key</button></form>:<p>Project administrator access is required to manage alert keys.</p>}</AppCard><AppCard><h3>Alert-ingest keys</h3>{keys.map(key=><article className="tl-access-row" key={key.id}><div><b>{key.name}</b><small>{key.status} · created {date(key.created_at)}</small></div>{projectAdmin&&key.status==='active'&&<button className="tl-danger" onClick={()=>void revoke(`/api/v1/alert-ingest-keys/${key.id}`,'alert-ingest key')}>Revoke</button>}</article>)}{!keys.length&&!busy&&<Empty text="No alert-ingest keys for this project."/>}</AppCard></>}
  </>
}

function Stat({label,value,icon}:{label:string;value:string;icon:ReactNode}){return <AppCard className="tl-stat"><span>{icon}</span><small>{label}</small><b>{value}</b></AppCard>}
function CardHead({title,action,onClick}:{title:string;action?:string;onClick?:()=>void}){return <div className="tl-card-head"><h3>{title}</h3>{action&&<button className="tl-link" onClick={onClick}>{action} →</button>}</div>}
function Empty({text}:{text:string}){return <div className="tl-empty">{text}</div>}
function VerificationView({verification:v}:{verification:Verify}){return <div className={`tl-verdict ${v.verdict.toLowerCase()}`}><div><ShieldCheck size={17}/><b>{v.verdict.replaceAll('_',' ')}</b><span>{v.explanation.decision_reason.replaceAll('_',' ')}</span></div><details><summary>Assumptions, evidence and decision reasoning · {v.explanation.policy_version}</summary><p>Valid time {date(v.explanation.valid_time)} · knowledge cutoff {date(v.explanation.known_at)}</p>{v.explanation.evaluated_preconditions.map(c=><div className="tl-condition" key={c.key}><b>{c.key}</b> · {c.state}<p>{c.reason??'No additional reason'}</p><small>Evidence {c.evidence_refs.join(', ')||'none'} · Architecture events {c.architecture_event_refs.join(', ')||'none'}</small></div>)}</details></div>}
function InvestigationView({data}:{data:Investigation}) {
  return <AppCard>
    <div className="tl-card-head"><div><span className="eyebrow">INVESTIGATION REPORT</span><h3>Evidence-backed findings</h3></div><div className="tl-investigation-status"><StatusBadge value={data.report.ai_status}/><StatusBadge value={data.report.memory_status}/></div></div>
    <p>{data.report.summary}</p>
    {data.report.mode==='simulation'&&<div className="tl-callout" role="note"><b>Synthetic simulation · not production verification</b><p>{data.report.scenario_key} · {data.report.verification_status}</p></div>}
    {data.report.mode==='simulation'&&<section aria-label="Synthetic simulation evidence"><h4>Report-local synthetic evidence</h4>{(data.report.evidence??[]).map(item=><article className="tl-condition" key={item.id}><b>{item.type}</b> · {item.provider}<p>Authority: {item.authority} · verified: {item.verified_at??'no'} · provider connected: {String(item.provider_connected)}</p><pre>{JSON.stringify(item.payload,null,2)}</pre></article>)}</section>}
    {data.report.arbitration&&<section aria-label="Deterministic investigation arbitration"><h4>Deterministic investigation arbitration · human triage</h4><p><b>{String(data.report.arbitration.outcome??'unavailable').replaceAll('_',' ')}</b> — this review is separate from the remediation verification verdict below.</p><details><summary>Arbitration evidence references</summary><pre>{JSON.stringify(data.report.arbitration,null,2)}</pre></details></section>}
    {data.report.blind_challenger&&<section aria-label="Blind Challenger review"><h4>Independent Blind Challenger · advisory</h4><p>Status: {String(data.report.blind_challenger.status??'unavailable')}</p><pre>{JSON.stringify(data.report.blind_challenger.alternative_hypothesis??'No supported alternative returned.',null,2)}</pre></section>}
    {data.report.falsification_challenger&&<section aria-label="Falsification Challenger review"><h4>Falsification Challenger · advisory</h4><p>Status: {String(data.report.falsification_challenger.status??'unavailable')}</p><pre>{JSON.stringify(data.report.falsification_challenger,null,2)}</pre></section>}
    <h4>Recalled historical experiences · advisory context</h4>
    {(data.report.memory ?? []).map((memory,index)=><article className="tl-memory" key={memory.id||index}><Brain size={16}/><div><b>{memory.source==='postgresql_fallback'?'PostgreSQL fallback':'Hindsight Cloud'} · historical, not Arbiter-verified</b><p>{memory.text}</p><small>Incident {memory.incident_id??'reference unavailable'} · component {memory.component_id??'not scoped'} · {memory.environment??'environment unavailable'} · {date(memory.historical_at??undefined)}</small><details><summary>Retrieval provenance</summary><pre>{JSON.stringify(memory.provenance??{},null,2)}</pre></details></div></article>)}
    {!(data.report.memory??[]).length&&<p className="tl-visual-empty">No relevant historical memories were returned ({data.report.memory_status}).</p>}
    <h4>Investigation timeline</h4><InvestigationTimeline events={data.report.timeline}/>
    <h4>Possible explanations to review</h4>{data.report.hypotheses.map((hypothesis,index)=><div className="tl-hypothesis" key={`${hypothesis.title}-${index}`}><b>{hypothesis.title}</b><p>{hypothesis.rationale}</p><small>Evidence references: {hypothesis.evidence_ids.join(', ')||'none recorded'}</small></div>)}
    <h4>Arbiter-verified remediation checks</h4>{data.report.verification.map(result=><div className="tl-mini-verdict" key={result.verification_id}><StatusBadge value={result.verdict}/><details><summary>Deterministic explanation</summary><pre>{JSON.stringify(result.explanation,null,2)}</pre></details></div>)}
    {!data.report.verification.length&&<Empty text="No scoped historical remediation matched this incident."/>}
    <h4>Recommended next steps</h4>{data.report.recommended_checks.length?<ul>{data.report.recommended_checks.map(check=><li key={check}>{check}</li>)}</ul>:<p className="tl-visual-empty">No additional checks were recommended in this report.</p>}
    <details><summary>Inspect evidence and architecture references</summary><p>Evidence IDs: {data.report.provenance.evidence_ids.join(', ')||'none'}<br/>Telemetry references: {data.report.provenance.telemetry_refs?.join(', ')||'none'}<br/>Architecture events: {data.report.provenance.architecture_event_ids.join(', ')||'none'}</p></details>
  </AppCard>
}

function ResolveForm({session,incident,component,busy,onDone}:{session:Session;incident:Incident;component?:ComponentRecord;busy:boolean;onDone:()=>void}) {
  const [error,setError]=useState('')
  return <AppCard><h3>Confirm incident resolution</h3><p className="tl-muted">Record what the team confirmed and observed. This saves an outcome and attempts memory retention; it does not execute a production change.</p>
    <form className="tl-form-grid" onSubmit={e=>{e.preventDefault();const f=new FormData(e.currentTarget);setError('');void apiRequest<Outcome>(`/api/v1/incidents/${incident.id}/resolve`,session.token,{method:'POST',body:JSON.stringify({component_id:component?.id,root_cause:f.get('root_cause'),remediation:f.get('remediation'),outcome:f.get('outcome'),lessons:f.get('lessons')})}).then(()=>onDone()).catch(err=>setError(err instanceof Error?err.message:'Resolution could not be recorded'))}}>
      <label><span>Confirmed root cause</span><textarea name="root_cause" required minLength={5} placeholder="Confirmed root cause"/></label>
      <label><span>Action taken</span><textarea name="remediation" required minLength={3} placeholder="Remediation performed"/></label>
      <label><span>Observed result</span><textarea name="outcome" required minLength={3} placeholder="Observed result"/></label>
      <label><span>Lessons for next time (optional)</span><textarea name="lessons" placeholder="Operational lessons"/></label>
      <button className="tl-primary" disabled={busy||!component}>Resolve incident &amp; retain outcome</button>
    </form>{error&&<div role="alert" className="tl-error">{error}</div>}
  </AppCard>
}

function EvidenceForm({session,incident,component,busy,onDone}:{session:Session;incident?:Incident;component?:ComponentRecord;busy:boolean;onDone:()=>void}) {
  const [error,setError]=useState('')
  return <AppCard><h3>Add a human evidence note</h3><p className="tl-muted">Human notes are stored as unverified. Only trusted provider adapters can assign authoritative status.</p>
    <form className="tl-form-grid" onSubmit={e=>{e.preventDefault();const form=e.currentTarget;const f=new FormData(form);setError('');void apiRequest('/api/v1/evidence',session.token,{method:'POST',body:JSON.stringify({incident_id:incident?.id??null,component_id:component?.id??null,provider:String(f.get('provider')),source_ref:String(f.get('source_ref')),evidence_type:String(f.get('evidence_type')),payload:{text:String(f.get('payload'))},observed_at:new Date().toISOString(),environment:component?.environment??null,region:component?.region??null,authority:'unverified'})}).then(()=>{form.reset();onDone()}).catch(err=>setError(err instanceof Error?err.message:'Evidence could not be saved'))}}>
      <label><span>Source or provider</span><input name="provider" required placeholder="Source / provider label"/></label>
      <label><span>Reference</span><input name="source_ref" required placeholder="Runbook, ticket, log reference"/></label>
      <label><span>Evidence type</span><input name="evidence_type" required placeholder="Evidence type"/></label>
        <label className="tl-form-wide"><span>Observation or excerpt</span><textarea name="payload" required placeholder="Observation or excerpt"/></label>
      <button className="tl-primary" disabled={busy}>Attach unverified evidence</button>
    </form>{error&&<div className="tl-error" role="alert">{error}</div>}
  </AppCard>
}
