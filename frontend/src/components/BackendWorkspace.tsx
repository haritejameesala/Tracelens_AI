import { FormEvent, useEffect, useMemo, useState } from 'react'
import {
  apiRequest, login, registerOrganization,
  type ComponentRecord, type ComponentTelemetry, type Incident, type Investigation, type Organization, type Project,
  type Remediation, type Verification, getComponentTelemetry, investigateIncident, searchRemediations, verifyRemediation,
} from '@/lib/api'

interface SessionData {
  token: string
  organizationSlug: string
  email: string
}

const SESSION_KEY = 'tracelens.session.v1'

function readSession(): SessionData | null {
  try {
    const value = sessionStorage.getItem(SESSION_KEY)
    return value ? JSON.parse(value) as SessionData : null
  } catch {
    return null
  }
}

export function BackendWorkspace() {
  const [session, setSession] = useState<SessionData | null>(readSession)
  const [organization, setOrganization] = useState<Organization | null>(null)
  const [projects, setProjects] = useState<Project[]>([])
  const [components, setComponents] = useState<ComponentRecord[]>([])
  const [incidents, setIncidents] = useState<Incident[]>([])
  const [projectId, setProjectId] = useState('')
  const [componentId, setComponentId] = useState('')
  const [query, setQuery] = useState('connection pool')
  const [remediations, setRemediations] = useState<Remediation[]>([])
  const [verifications, setVerifications] = useState<Record<string, Verification>>({})
  const [investigation, setInvestigation] = useState<Investigation | null>(null)
  const [telemetry, setTelemetry] = useState<ComponentTelemetry | null>(null)
  const [registerMode, setRegisterMode] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const activeProject = projects.find((project) => project.id === projectId)
  const projectIncidents = useMemo(
    () => incidents.filter((incident) => incident.project_id === projectId), [incidents, projectId],
  )
  const projectComponents = useMemo(
    () => components.filter((component) => component.project_id === projectId), [components, projectId],
  )
  const activeComponent = projectComponents.find((component) => component.id === componentId)

  useEffect(() => {
    if (!session) return
    let current = true
    setBusy(true)
    setError('')
    Promise.all([
      apiRequest<Organization>('/api/v1/organizations/me', session.token),
      apiRequest<Project[]>('/api/v1/projects', session.token),
      apiRequest<ComponentRecord[]>('/api/v1/components', session.token),
      apiRequest<Incident[]>('/api/v1/incidents', session.token),
    ]).then(([org, nextProjects, nextComponents, nextIncidents]) => {
      if (!current) return
      setOrganization(org)
      setProjects(nextProjects)
      setComponents(nextComponents)
      setIncidents(nextIncidents)
      setProjectId((selected) => nextProjects.some((project) => project.id === selected)
        ? selected : nextProjects[0]?.id ?? '')
    }).catch((reason: unknown) => {
      if (current) setError(reason instanceof Error ? reason.message : 'Could not load workspace data.')
    }).finally(() => { if (current) setBusy(false) })
    return () => { current = false }
  }, [session])

  useEffect(() => {
    if (!projectComponents.some((component) => component.id === componentId)) {
      setComponentId(projectComponents[0]?.id ?? '')
    }
  }, [projectId, components]) // Resolve the service selector when a project or API data changes.

  async function onLogin(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    setBusy(true); setError(''); setNotice('')
    try {
      const organizationSlug = String(form.get('organization_slug') ?? '').trim()
      const email = String(form.get('email') ?? '').trim()
      const password = String(form.get('password') ?? '')
      if (registerMode) {
        const organizationName = String(form.get('organization_name') ?? '').trim()
        await registerOrganization(organizationName, organizationSlug, email, password)
      }
      const token = await login(organizationSlug, email, password)
      const nextSession = { token, organizationSlug, email }
      sessionStorage.setItem(SESSION_KEY, JSON.stringify(nextSession))
      setSession(nextSession)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Authentication failed.')
    } finally { setBusy(false) }
  }

  function signOut() {
    sessionStorage.removeItem(SESSION_KEY)
    setSession(null); setOrganization(null); setProjects([]); setComponents([]); setIncidents([])
    setRemediations([]); setVerifications({}); setError(''); setNotice('')
  }

  async function createProject(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!session) return
    const currentForm = event.currentTarget
    const form = new FormData(currentForm)
    setBusy(true); setError(''); setNotice('')
    try {
      const name = String(form.get('project_name') ?? '').trim()
      const slug = String(form.get('project_slug') ?? '').trim()
      const created = await apiRequest<Project>('/api/v1/projects', session.token, {
        method: 'POST', body: JSON.stringify({ name, slug }),
      })
      setProjects((previous) => [...previous, created])
      setProjectId(created.id)
      setNotice(`Project “${created.name}” created.`)
      currentForm.reset()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Project could not be created.')
    } finally { setBusy(false) }
  }

  async function createIncident(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!session || !projectId) return
    const currentForm = event.currentTarget
    const form = new FormData(currentForm)
    setBusy(true); setError(''); setNotice('')
    try {
      const created = await apiRequest<Incident>('/api/v1/incidents', session.token, {
        method: 'POST', body: JSON.stringify({
          project_id: projectId,
          title: String(form.get('incident_title') ?? '').trim(),
          description: String(form.get('incident_description') ?? '').trim(),
        }),
      })
      setIncidents((previous) => [created, ...previous])
      setNotice('Incident recorded.')
      currentForm.reset()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Incident could not be recorded.')
    } finally { setBusy(false) }
  }

  async function retrieveRemediations(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!session || !activeProject || !activeComponent) return
    setBusy(true); setError(''); setNotice(''); setRemediations([]); setVerifications({})
    try {
      const matches = await searchRemediations(session.token, activeProject.id, activeComponent, query)
      setRemediations(matches)
      setNotice(matches.length ? `${matches.length} historical candidate${matches.length === 1 ? '' : 's'} found.` : 'No historical candidates match this service and scope.')
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Historical retrieval failed.')
    } finally { setBusy(false) }
  }

  async function checkRemediation(remediation: Remediation) {
    if (!session || !activeComponent) return
    setBusy(true); setError('')
    try {
      const result = await verifyRemediation(session.token, remediation.id, activeComponent)
      setVerifications((previous) => ({ ...previous, [remediation.id]: result }))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Verification failed.')
    } finally { setBusy(false) }
  }

  async function startInvestigation(incident: Incident) {
    if (!session || !activeComponent) return
    setBusy(true); setError(''); setInvestigation(null)
    try {
      const result = await investigateIncident(session.token, incident.id, activeComponent, query)
      setInvestigation(result)
      setNotice(`Investigation completed for ${incident.title}.`)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Investigation failed.')
    } finally { setBusy(false) }
  }

  async function loadTelemetry() {
    if (!session || !activeComponent) return
    setBusy(true); setError('')
    try { setTelemetry(await getComponentTelemetry(session.token, activeComponent)) }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Telemetry query failed.') }
    finally { setBusy(false) }
  }

  return (
    <section className="backend-workspace" aria-labelledby="backend-workspace-title">
      <header className="backend-workspace-header">
        <div>
          <span className="backend-eyebrow">LIVE BACKEND WORKSPACE</span>
          <h2 id="backend-workspace-title">Architecture-aware incident workspace</h2>
          <p>Tenant-scoped project data, historical retrieval, and deterministic remediation checks.</p>
        </div>
        {session && <button className="backend-signout" onClick={signOut}>Sign out</button>}
      </header>

      {!session ? (
        <form className="backend-auth-form" onSubmit={onLogin}>
          {registerMode && <label>Organization name<input name="organization_name" required minLength={2} maxLength={200} /></label>}
          <label>Organization slug<input name="organization_slug" required autoComplete="organization" pattern="[a-z0-9]+(?:-[a-z0-9]+)*" /></label>
          <label>Email<input name="email" type="email" required autoComplete="email" /></label>
          <label>Password<input name="password" type="password" required minLength={12} autoComplete={registerMode ? 'new-password' : 'current-password'} /></label>
          <div className="backend-form-actions">
            <button className="backend-primary" disabled={busy}>{busy ? 'Connecting…' : registerMode ? 'Create organization' : 'Sign in'}</button>
            <button type="button" className="backend-text-button" onClick={() => setRegisterMode((value) => !value)}>
              {registerMode ? 'Already have an organization? Sign in' : 'Create an organization'}
            </button>
          </div>
        </form>
      ) : (
        <div className="backend-workspace-body">
          <div className="backend-session-line"><span><b>{organization?.name ?? session.organizationSlug}</b> · {session.email}</span><span>Authenticated with a session-scoped bearer token</span></div>
          {busy && <p className="backend-inline-state" role="status">Loading or saving workspace data…</p>}
          <div className="backend-control-row">
            <label>Project<select value={projectId} onChange={(event) => setProjectId(event.target.value)}>
              <option value="">Select a project</option>{projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}
            </select></label>
            <form className="backend-inline-form" onSubmit={createProject}>
              <label>New project<input name="project_name" placeholder="Project name" required maxLength={200} /></label>
              <label>Slug<input name="project_slug" placeholder="project-slug" required pattern="[a-z0-9]+(?:-[a-z0-9]+)*" maxLength={100} /></label>
              <button disabled={busy}>Add project</button>
            </form>
          </div>

          {activeProject && <>
            <div className="backend-control-row">
              <div><h3>Incidents · {activeProject.name}</h3><p>{projectIncidents.length ? `${projectIncidents.length} recorded` : 'No incidents recorded yet.'}</p></div>
              <form className="backend-inline-form backend-incident-form" onSubmit={createIncident}>
                <label>Incident title<input name="incident_title" placeholder="Connection exhaustion" required maxLength={300} /></label>
                <label>Description<input name="incident_description" placeholder="What happened?" maxLength={20000} /></label>
                <button disabled={busy}>Record incident</button>
              </form>
            </div>
            {!!projectIncidents.length && <ul className="backend-incident-list">{projectIncidents.slice(0, 5).map((incident) => (
              <li key={incident.id}><b>{incident.title}</b><span>{incident.status} · {new Date(incident.occurred_at).toLocaleString()}</span>
                <button disabled={busy || !activeComponent} onClick={() => startInvestigation(incident)}>Investigate</button></li>
            ))}</ul>}
            {investigation && <article className="backend-remediation backend-investigation" aria-live="polite">
              <div><h3>Investigation report</h3><p>{investigation.report.summary}</p>
                <small>AI: {investigation.report.ai_status} · Experience memory: {investigation.report.memory_status}</small>
                <h4>Hypotheses</h4>{investigation.report.hypotheses.length ? <ul>{investigation.report.hypotheses.map((hypothesis, index) => <li key={`${hypothesis.title}-${index}`}><b>{hypothesis.title}</b><p>{hypothesis.rationale}</p><small>Evidence: {hypothesis.evidence_ids.join(', ') || 'none cited'}</small></li>)}</ul> : <p>No evidence-backed hypotheses were generated.</p>}
                <h4>Historical remediation verification</h4>{investigation.report.verification.length ? <ul>{investigation.report.verification.map((item) => <li key={item.verification_id}><b>{item.verdict.replaceAll('_', ' ')}</b> · {investigation.report.remediations.find((remediation) => remediation.id === item.remediation_id)?.title}</li>)}</ul> : <p>No scoped historical remediation matched this incident.</p>}
                <details><summary>Investigation timeline and provenance</summary><ol>{investigation.report.timeline.map((entry, index) => <li key={`${entry.type}-${index}`}><b>{entry.type}</b> · {new Date(entry.at).toLocaleString()} · {entry.description}</li>)}</ol><p>Evidence: {investigation.report.provenance.evidence_ids.join(', ') || 'none'}<br />Architecture events: {investigation.report.provenance.architecture_event_ids.join(', ') || 'none'}</p></details>
              </div>
            </article>}
            <div className="backend-retrieval">
              <div className="backend-control-row"><div><h3>Telemetry explorer</h3><p>Provider queries are scoped by organization, service, environment, and region.</p></div>
                <button disabled={busy || !activeComponent} onClick={loadTelemetry}>Refresh telemetry</button></div>
              {telemetry && <div aria-live="polite"><p>{telemetry.scope.service_name} · {new Date(telemetry.scope.start).toLocaleString()} – {new Date(telemetry.scope.end).toLocaleString()}</p>
                {Object.entries(telemetry.sources).map(([provider, source]) => <details key={provider} open>
                  <summary>{provider} · {'status' in source ? source.status : 'unknown'}</summary>
                  {provider === 'prometheus' && <p>{(source as ComponentTelemetry['sources']['prometheus']).metrics.length} metric series returned</p>}
                  {provider === 'tempo' && <p>{(source as ComponentTelemetry['sources']['tempo']).traces.length} traces returned</p>}
                  {provider === 'loki' && <p>{(source as ComponentTelemetry['sources']['loki']).streams.length} log streams returned</p>}
                  {'errors' in source && source.errors?.length ? <p role="alert">Provider unavailable: {source.errors.join(', ')}</p> : null}
                  <pre>{JSON.stringify(source, null, 2)}</pre>
                </details>)}
              </div>}
            </div>
            <div className="backend-retrieval">
              <h3>Historical remediation check</h3>
              {!projectComponents.length ? <p>Add architecture components through the API to evaluate service-scoped history.</p> : <form className="backend-retrieval-form" onSubmit={retrieveRemediations}>
                <label>Service<select value={componentId} onChange={(event) => setComponentId(event.target.value)}>
                  {projectComponents.map((component) => <option key={component.id} value={component.id}>{component.name} · {component.environment}{component.region ? ` · ${component.region}` : ''}</option>)}
                </select></label>
                <label>Search history<input value={query} onChange={(event) => setQuery(event.target.value)} maxLength={300} placeholder="connection pool" /></label>
                <button disabled={busy || !activeComponent}>Retrieve candidates</button>
              </form>}
              {remediations.map((remediation) => <article className="backend-remediation" key={remediation.id}>
                <div><h4>{remediation.title}</h4><p>{remediation.strategy}</p></div>
                <button disabled={busy} onClick={() => checkRemediation(remediation)}>Run deterministic check</button>
                {verifications[remediation.id] && <VerificationCard verification={verifications[remediation.id]} />}
              </article>)}
            </div>
          </>}
          {!projects.length && <p className="backend-empty">Create a project to begin recording incidents and evaluating historical remediations.</p>}
        </div>
      )}
      {notice && <p className="backend-notice" role="status">{notice}</p>}
      {error && <p className="backend-error" role="alert">{error}</p>}
    </section>
  )
}

function VerificationCard({ verification }: { verification: Verification }) {
  return <div className={`backend-verification verdict-${verification.verdict.toLowerCase()}`}>
    <strong>{verification.verdict.replaceAll('_', ' ')}</strong>
    <span>{verification.explanation.decision_reason.replaceAll('_', ' ')}</span>
    <details>
      <summary>Evidence and provenance · {verification.explanation.policy_version}</summary>
      <p>Evaluated at {verification.explanation.valid_time}; knowledge cutoff {verification.explanation.known_at}.</p>
      <ul>{verification.explanation.evaluated_preconditions.map((condition) => <li key={condition.key}>
        <b>{condition.key}</b>: {condition.state} · {condition.reason ?? 'no additional reason'}
        <small> Evidence: {condition.evidence_refs.join(', ') || 'none'} · Architecture events: {condition.architecture_event_refs.join(', ') || 'none'}</small>
      </li>)}</ul>
    </details>
  </div>
}
