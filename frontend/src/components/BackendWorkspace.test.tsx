import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { BackendWorkspace } from './BackendWorkspace'

const project = { id: 'project-1', organization_id: 'org-1', name: 'Commerce', slug: 'commerce' }
const service = { id: 'component-1', project_id: project.id, external_id: 'svc:orders-api', name: 'orders-api', kind: 'service', environment: 'production', region: 'us-east-1' }
const incident = { id: 'incident-1', project_id: project.id, title: 'Connection exhaustion', description: 'Too many open connections', status: 'open', occurred_at: '2026-12-16T12:00:00Z' }
function response(body: unknown, status = 200) { return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }) }

describe('authenticated TraceLens workflow', () => {
  afterEach(() => { cleanup(); sessionStorage.clear(); vi.unstubAllGlobals() })

  it('renders a newly created follow-up immediately without reloading the workspace', async () => {
    const followup = {
      id: 'followup-1', project_id: project.id, incident_id: incident.id,
      title: 'Review connection capacity', description: 'Check limits after the incident',
      status: 'open', assignee_id: null, created_by: 'user-1', due_at: null,
      created_at: '2026-12-16T12:05:00Z', updated_at: '2026-12-16T12:05:00Z',
    }
    let resolveFollowupList!: () => void
    const followupListLoaded = new Promise<void>(resolve => { resolveFollowupList = resolve })
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(input))
      if (url.pathname.endsWith('/auth/me')) return response({ id: 'user-1', organization_id: 'org-1', email: 'sre@example.com', role: 'admin' })
      if (url.pathname.endsWith('/organizations/me')) return response({ id: 'org-1', name: 'Commerce SRE', slug: 'commerce-sre' })
      if (url.pathname.endsWith('/projects')) return response([project])
      if (url.pathname.endsWith('/components')) return response([service])
      if (url.pathname.endsWith('/incidents')) return response([incident])
      if (url.pathname.endsWith('/evidence') || url.pathname.endsWith('/outcomes') || url.pathname.endsWith('/alerts')) return response([])
      if (url.pathname.endsWith('/follow-ups') && init?.method === 'POST') return response(followup, 201)
      if (url.pathname.endsWith('/follow-ups')) {
        resolveFollowupList()
        return response([])
      }
      throw new Error(`Unexpected ${init?.method ?? 'GET'} ${url.pathname}`)
    })
    vi.stubGlobal('fetch', fetchMock)
    sessionStorage.setItem('tracelens.session.v1', JSON.stringify({
      token: 'session-token', organizationSlug: 'commerce-sre', email: 'sre@example.com',
    }))

    render(<BackendWorkspace />)
    await screen.findByText('Commerce SRE')
    expect(await screen.findByText('API connected')).toBeTruthy()
    await act(async () => { await followupListLoaded })
    fireEvent.click(screen.getByRole('button', { name: 'Follow-ups' }))
    fireEvent.change(screen.getAllByRole('combobox').find(select =>
      select.querySelector('option[value="incident-1"]'))!, { target: { value: incident.id } })
    fireEvent.change(screen.getByPlaceholderText('Action item'), { target: { value: followup.title } })
    fireEvent.change(screen.getByPlaceholderText('Details / acceptance criteria'), { target: { value: followup.description } })
    fireEvent.click(screen.getByRole('button', { name: 'Create follow-up' }))

    expect(await screen.findByLabelText('Update Review connection capacity status')).toBeTruthy()
    expect(screen.getByText('Review connection capacity')).toBeTruthy()
  })

  it('reports backend unavailability instead of showing a false connected state', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => response({ detail: 'database unavailable' }, 503)))
    sessionStorage.setItem('tracelens.session.v1', JSON.stringify({
      token: 'session-token', organizationSlug: 'commerce-sre', email: 'sre@example.com',
    }))
    render(<BackendWorkspace />)
    expect(await screen.findByText('API unavailable')).toBeTruthy()
    expect(screen.queryByText('API connected')).toBeNull()
  })

  it('loads tenant data, navigates pages, and renders deterministic investigation results from the API', async () => {
    const report = { summary: 'The current service architecture contradicts the historical direct connection assumption.', ai_status: 'evidence_only', memory_status: 'local_only', memory: [{ id: 'memory-1', incident_id: 'historic-incident', source: 'postgresql_fallback', text: 'Historical remediation: bounded direct PostgreSQL pool.', provenance: { outcome_id: 'outcome-1', incident_id: 'historic-incident' } }], hypotheses: [{ title: 'Connection mode changed', rationale: 'PgBouncer is now in the request path.', evidence_ids: ['evidence-1'] }], recommended_checks: ['Inspect pooler transaction settings.'], remediations: [], verification: [{ verification_id: 'verify-1', remediation_id: 'remediation-1', verdict: 'CONTRADICTED', explanation: { decision_reason: 'fresh_authoritative_violation', evaluated_preconditions: [{ key: 'direct PostgreSQL connectivity', state: 'violated', reason: 'current architecture uses PgBouncer', evidence_refs: ['evidence-1'], architecture_event_refs: ['event-1'] }] } }], timeline: [], arbitration: { outcome: 'abstain_human_triage', human_triage_required: true }, blind_challenger: { status: 'unavailable', alternative_hypothesis: null }, falsification_challenger: { status: 'unavailable' }, provenance: { evidence_ids: ['evidence-1'], architecture_event_ids: ['event-1'], component_id: service.id, environment: 'production', region: 'us-east-1' } }
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(input))
      if (url.pathname.endsWith('/auth/login')) return response({ access_token: 'session-token' })
      if (url.pathname.endsWith('/auth/me')) return response({ id: 'user-1', organization_id: 'org-1', email: 'sre@example.com', role: 'admin' })
      if (url.pathname.endsWith('/organizations/me')) return response({ id: 'org-1', name: 'Commerce SRE', slug: 'commerce-sre' })
      if (url.pathname.endsWith('/projects')) return response([project])
      if (url.pathname.endsWith('/analytics')) return response({ scope: { project_id: project.id, start: '2026-12-16T11:00:00Z', end: '2026-12-16T12:00:00Z', interval_seconds: 60, service_id: null, environment: null, region: null }, classification: 'production', authority: 'authoritative', completeness: 'complete', freshness: '2026-12-16T12:00:00Z', summary: { services: 1, traces: 2, metric_points: 0, logs: 0, error_rate: 0.5, span_p50_ms: 8, span_p95_ms: 12, span_p99_ms: 14, active_incidents: 1, resolved_incidents: 0 }, series: [{ at: '2026-12-16T12:00:00Z', trace_spans: 2, trace_errors: 1, error_rate: 0.5, span_p50_ms: 8, span_p95_ms: 12, span_p99_ms: 14, logs: 0, incidents: 1, metrics: {} }], services: [{ component_id: service.id, name: service.name, service_name: service.external_id, kind: service.kind, environment: service.environment, region: service.region, traces: 2, metric_points: 0, logs: 0, errors: 1, error_rate: 0.5, span_p95_ms: 12, active_incidents: 1, latest_observed_at: '2026-12-16T12:00:00Z', health: 'degraded', health_basis: 'explicit error status' }], incidents: [incident], logs_by_severity: {}, available_environments: ['production'], available_regions: ['us-east-1'] })
      if (url.pathname.endsWith('/components')) return response([service])
      if (url.pathname.endsWith('/incidents')) return response([incident])
      if (url.pathname.endsWith('/remediations/search')) return response([{ id: 'remediation-1', title: 'Use a bounded pool', strategy: 'Set a finite connection limit and queue timeout.' }])
      if (url.pathname.endsWith('/verification') && init?.method === 'POST') return response({ verdict: 'INSUFFICIENT_EVIDENCE', explanation: { decision_reason: 'required_current_evidence_missing', evaluated_preconditions: [], valid_time: '2026-12-16T12:00:00Z', known_at: '2026-12-16T12:00:00Z', policy_version: 'test-policy' } })
      if (url.pathname.endsWith('/evidence') || url.pathname.endsWith('/outcomes') || url.pathname.endsWith('/alerts') || url.pathname.endsWith('/follow-ups')) return response([])
      if (url.pathname.endsWith('/telemetry/services')) return response({ project_id: project.id,
        status: 'connected_with_data', services: [{ component_id: service.id, project_id: project.id,
          service_name: service.external_id, environment: service.environment, region: service.region,
          counts: { traces: 1, metrics: 0, logs: 0 } }] })
      if (url.pathname.includes('/telemetry/components/')) return response({
        scope: { component_id: service.id, service_name: service.external_id, environment: service.environment,
          region: service.region, start: '2026-12-16T11:00:00Z', end: '2026-12-16T12:00:00Z' },
        grafana: { status: 'insufficiently_scoped', scope_status: 'unverified', data_source: 'visualization_only' },
        sources: {
          otlp: { status: 'connected_with_data', scope_status: 'verified',
            scope_provenance: 'authenticated_project_credential',
            trust_summary: { evidence_authority: { authoritative: 1, unverified: 1, synthetic: 1 },
              credential_classification: { production: 1, pending_review: 1, synthetic_lab: 1 } },
            traces: [
              { traceID: 'trusted-otlp-trace', credential_classification: 'production', evidence_authority: 'authoritative' },
              { traceID: 'pending-otlp-trace', credential_classification: 'pending_review', evidence_authority: 'unverified' },
              { traceID: 'synthetic-otlp-trace', credential_classification: 'synthetic_lab', evidence_authority: 'synthetic' },
            ],
            metrics: [], logs: [] },
          prometheus: { status: 'insufficiently_scoped', connectivity_status: 'connected',
            scope_status: 'unverified', metrics: [], errors: ['samples withheld'] },
          tempo: { status: 'insufficiently_scoped', connectivity_status: 'connected',
            scope_status: 'unverified', traces: [{ traceID: 'must-not-render' }], errors: ['samples withheld'] },
          loki: { status: 'insufficiently_scoped', connectivity_status: 'connected',
            scope_status: 'unverified', streams: [{ line: 'must-not-render' }], errors: ['samples withheld'] },
        },
      })
      if (url.pathname.endsWith('/investigation-jobs')) return init?.method === 'POST'
        ? response({ id: 'job-1', status: 'queued' }, 202)
        : response({ status: 'completed', investigation_id: 'run-1' })
      if (url.pathname.includes('/investigation-jobs/')) return response({ status: 'completed', investigation_id: 'run-1' })
      if (url.pathname.endsWith('/investigations/run-1')) return response({ id: 'run-1', project_id: project.id, incident_id: incident.id, component_id: service.id, status: 'completed', report, created_at: '2026-12-16T12:01:00Z' })
      throw new Error(`Unexpected ${init?.method ?? 'GET'} ${url.pathname}`)
    })
    vi.stubGlobal('fetch', fetchMock)
    render(<BackendWorkspace />)
    fireEvent.change(screen.getByLabelText('Organization slug'), { target: { value: 'commerce-sre' } })
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'sre@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'test-password-long-enough' } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    await screen.findByText('Commerce SRE')
    expect(await screen.findByText('Connection exhaustion')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Incidents/ }))
    await screen.findByText('Too many open connections')
    fireEvent.click(screen.getByRole('button', { name: 'Run AI investigation' }))
    await screen.findByText(/current service architecture contradicts/)
    expect(screen.getByText('CONTRADICTED')).toBeTruthy()
    expect(screen.getByText(/PgBouncer is now in the request path/)).toBeTruthy()
    expect(screen.getByText(/Recalled historical experiences · advisory context/)).toBeTruthy()
    expect(screen.getByText(/Historical remediation: bounded direct PostgreSQL pool/)).toBeTruthy()
    expect(screen.getByText(/historical, not Arbiter-verified/)).toBeTruthy()
    expect(screen.getByText(/Retrieval provenance/)).toBeTruthy()
    expect(screen.getByRole('heading', { name: /Deterministic investigation arbitration/ })).toBeTruthy()
    expect(screen.getByRole('heading', { name: /Independent Blind Challenger/ })).toBeTruthy()
    expect(screen.getByText(/abstain human triage/)).toBeTruthy()
    expect(screen.getAllByText(/event-1/).length).toBeGreaterThan(0)
    const call = fetchMock.mock.calls.find(([input]) => String(input).includes('/investigation-jobs'))
    expect(call?.[1]?.method).toBe('POST')
    expect(new Headers(call?.[1]?.headers).get('Authorization')).toBe('Bearer session-token')
    fireEvent.click(screen.getByRole('button', { name: 'Memory retrieval' }))
    expect(screen.getByRole('heading', { level: 1, name: 'Experience memory' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Architecture history' }))
    expect(screen.getByRole('heading', { level: 1, name: 'Architecture' })).toBeTruthy()
    const navigation = [
      ['Overview', 'Overview'], ['Project settings', 'Projects'], ['Incidents', 'Incidents'],
      ['Alerts', 'Alerts'], ['Follow-ups', 'Follow-ups'], ['Service map', 'Services'],
      ['Architecture history', 'Architecture'], ['Evidence', 'Evidence'], ['Observability', 'Telemetry'],
      ['Investigations', 'Investigations'], ['Verification', 'Verification'],
      ['Memory Explorer', 'Memory Explorer'], ['Memory retrieval', 'Experience memory'],
      ['Post-mortems', 'Post-mortems'], ['Analytics', 'Analytics'],
      ['Organization settings', 'Team & settings'],
    ] as const
    for (const [label, page] of navigation) {
      fireEvent.click(screen.getByRole('button', { name: label }))
      expect(screen.getByRole('heading', { level: 1, name: page })).toBeTruthy()
    }
    fireEvent.click(screen.getByRole('button', { name: 'Verification' }))
    fireEvent.click(screen.getByRole('button', { name: 'Find historical remediations' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Run deterministic verification' }))
    expect(await screen.findByText('INSUFFICIENT EVIDENCE')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Observability' }))
    await screen.findByText(/Discovered svc:orders-api/)
    fireEvent.click(screen.getByRole('button', { name: 'Query telemetry sources' }))
    expect((await screen.findAllByText('Insufficient project scope')).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/Provider connectivity:/).length).toBeGreaterThan(0)
    expect(screen.getByText(/samples are withheld because this deployment has no authenticated project-provenance boundary/)).toBeTruthy()
    expect(screen.queryByText('must-not-render')).toBeNull()
    expect(screen.getByText(/Scope verified: authenticated project credential/)).toBeTruthy()
    expect(screen.getByText(/Credential classification: 1 production, 1 pending_review, 1 synthetic_lab/)).toBeTruthy()
    expect(screen.getByText(/Credential class: pending_review · Evidence authority: unverified/)).toBeTruthy()
    expect(screen.getByText(/Credential class: synthetic_lab · Evidence authority: synthetic/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Search workspace' }))
    const search = screen.getByRole('textbox', { name: 'Search incidents and services' })
    fireEvent.change(search, { target: { value: 'Connection exhaustion' } })
    fireEvent.click(screen.getByRole('button', { name: /Connection exhaustion.*Incident/ }))
    expect(screen.getByRole('heading', { level: 1, name: 'Incidents' })).toBeTruthy()
  })

  it('searches accessible projects, displays scoped details, and saves authorized project edits', async () => {
    const secondProject = { id: 'project-2', organization_id: 'org-1', name: 'Payments', slug: 'payments', membership_role: 'project_admin' }
    let savedBody = { name: '', slug: '' }
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(input))
      if (url.pathname.endsWith('/auth/me')) return response({ id: 'user-1', organization_id: 'org-1', email: 'admin@example.com', role: 'admin' })
      if (url.pathname.endsWith('/organizations/me')) return response({ id: 'org-1', name: 'Commerce', slug: 'commerce' })
      if (/\/projects\/[^/]+$/.test(url.pathname) && init?.method === 'PUT') {
        savedBody = JSON.parse(String(init.body))
        return response({ ...secondProject, ...savedBody })
      }
      if (url.pathname.endsWith('/projects')) return response([
        { ...project, membership_role: 'organization_admin' }, secondProject,
      ])
      if (url.pathname.endsWith('/components') || url.pathname.endsWith('/incidents')
        || url.pathname.endsWith('/evidence') || url.pathname.endsWith('/outcomes')
        || url.pathname.endsWith('/alerts') || url.pathname.endsWith('/follow-ups')) return response([])
      if (url.pathname.endsWith('/telemetry/services')) return response({ status: 'connected_empty', services: [] })
      throw new Error(`Unexpected ${init?.method ?? 'GET'} ${url.pathname}`)
    })
    vi.stubGlobal('fetch', fetchMock)
    sessionStorage.setItem('tracelens.session.v1', JSON.stringify({
      token: 'session-token', organizationSlug: 'commerce', email: 'admin@example.com',
    }))

    render(<BackendWorkspace />)
    fireEvent.click(await screen.findByRole('button', { name: 'Project settings' }))
    fireEvent.change(screen.getByLabelText('Search projects'), { target: { value: 'pay' } })
    fireEvent.click(screen.getByRole('button', { name: /Payments, payments, project_admin/ }))
    expect(await screen.findByText('Project ID')).toBeTruthy()
    expect(screen.getByText('project-2')).toBeTruthy()
    expect(screen.getByText('Registered services')).toBeTruthy()

    fireEvent.change(screen.getByLabelText('Project name'), { target: { value: 'Payments Platform' } })
    fireEvent.change(screen.getByLabelText('Project slug'), { target: { value: 'payments-platform' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save project details' }))
    expect(await screen.findByText('Project details updated.')).toBeTruthy()
    expect(savedBody).toEqual({ name: 'Payments Platform', slug: 'payments-platform' })
    expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining('/api/v1/projects/project-2'),
      expect.objectContaining({ method: 'PUT', headers: expect.any(Headers) }))
  })

  it('loads access records and creates one-time invitation, OTLP, and alert secrets', async () => {
    const created: string[] = []
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(input))
      if (url.pathname.endsWith('/auth/me')) return response({ id: 'user-1', organization_id: 'org-1', email: 'admin@example.com', role: 'admin' })
      if (url.pathname.endsWith('/organizations/me')) return response({ id: 'org-1', name: 'Commerce', slug: 'commerce' })
      if (url.pathname.endsWith('/projects')) return response([{ ...project, membership_role: 'organization_admin' }])
      if (url.pathname.endsWith('/components') || url.pathname.endsWith('/incidents')
        || url.pathname.endsWith('/evidence') || url.pathname.endsWith('/outcomes')
        || url.pathname.endsWith('/alerts') || url.pathname.endsWith('/follow-ups')) return response([])
      if (url.pathname.endsWith('/telemetry/services')) return response({ status: 'connected_empty', services: [] })
      if (url.pathname.endsWith('/organizations/members')) return response([{ user_id: 'user-1', email: 'admin@example.com', organization_role: 'admin', project_memberships: [] }])
      if (url.pathname.endsWith('/projects/project-1/members')) return response([])
      if (url.pathname.endsWith('/projects/project-1/invitations') && init?.method === 'POST') {
        created.push('invite'); return response({ invitation_token: 'one-time-invitation-secret' }, 201)
      }
      if (url.pathname.endsWith('/projects/project-1/invitations')) return response([])
      if (url.pathname.endsWith('/otlp-ingest-credentials') && init?.method === 'POST') {
        created.push('otlp'); return response({ credential: 'one-time-otlp-secret', name: 'orders-agent' }, 201)
      }
      if (url.pathname.endsWith('/otlp-ingest-credentials')) return response([])
      if (url.pathname.endsWith('/alert-ingest-keys') && init?.method === 'POST') {
        created.push('alert'); return response({ id: 'key-1', name: 'alerts-key', ingest_key: 'one-time-alert-secret' }, 201)
      }
      if (url.pathname.endsWith('/alert-ingest-keys')) return response([])
      throw new Error(`Unexpected ${init?.method ?? 'GET'} ${url.pathname}`)
    })
    vi.stubGlobal('fetch', fetchMock)
    sessionStorage.setItem('tracelens.session.v1', JSON.stringify({
      token: 'session-token', organizationSlug: 'commerce', email: 'admin@example.com',
    }))

    render(<BackendWorkspace />)
    fireEvent.click(await screen.findByRole('button', { name: 'Organization settings' }))
    fireEvent.click(screen.getByRole('tab', { name: 'Team' }))
    expect(await screen.findByText('Organization role: admin')).toBeTruthy()
    fireEvent.click(screen.getByRole('tab', { name: 'Invitations' }))
    expect(await screen.findByText('No project invitations.')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Invitee email'), { target: { value: 'new@example.com' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create invitation' }))
    expect(await screen.findByDisplayValue('one-time-invitation-secret')).toBeTruthy()
    fireEvent.click(screen.getByRole('tab', { name: 'OTLP credentials' }))
    expect(await screen.findByText('No OTLP credentials for this project.')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Credential name'), { target: { value: 'orders-agent' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create credential' }))
    expect(await screen.findByDisplayValue('one-time-otlp-secret')).toBeTruthy()
    fireEvent.click(screen.getByRole('tab', { name: 'Alert keys' }))
    expect(await screen.findByText('No alert-ingest keys for this project.')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Alert key name'), { target: { value: 'alerts-key' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create alert key' }))
    expect(await screen.findByDisplayValue('one-time-alert-secret')).toBeTruthy()
    expect(created).toEqual(['invite', 'otlp', 'alert'])
  })

  it('integrates the project-aware Memory Explorer in workspace navigation', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input))
      if (url.pathname.endsWith('/auth/me')) return response({ id: 'user-1', organization_id: 'org-1', email: 'sre@example.com', role: 'admin' })
      if (url.pathname.endsWith('/organizations/me')) return response({ id: 'org-1', name: 'Commerce SRE', slug: 'commerce' })
      if (url.pathname.endsWith('/projects')) return response([project])
      if (url.pathname.endsWith('/components')) return response([service])
      if (url.pathname.endsWith('/incidents')) return response([incident])
      if (url.pathname.endsWith('/evidence') || url.pathname.endsWith('/outcomes') || url.pathname.endsWith('/alerts') || url.pathname.endsWith('/follow-ups')) return response([])
      if (url.pathname.endsWith('/memory/overview')) return response({ project_id: project.id, memories: { pending: 0, retained: 0, failed: 0 }, total_confirmed_outcomes: 0, open_conflicts: 0, resolved_conflicts: 0, remediation: { records: 0, verified_records: 0, effective: 0, partially_effective: 0, ineffective: 0, regressed: 0, effectiveness_rate: null, recurrence_rate: null, mean_time_to_recovery_seconds: null } })
      throw new Error(`Unexpected ${url.pathname}`)
    })
    vi.stubGlobal('fetch', fetchMock)
    sessionStorage.setItem('tracelens.session.v1', JSON.stringify({ token: 'session-token', organizationSlug: 'commerce', email: 'sre@example.com' }))
    render(<BackendWorkspace />)
    await screen.findByText('Commerce SRE')
    fireEvent.click(screen.getByRole('button', { name: 'Memory Explorer' }))
    expect(await screen.findByRole('heading', { name: 'Operational Memory Explorer' })).toBeTruthy()
    expect(await screen.findByText(/PostgreSQL is the durable record/)).toBeTruthy()
    expect(fetchMock.mock.calls.some(([input]) => String(input).includes('/memory/overview?project_id=project-1'))).toBe(true)
  })
})
