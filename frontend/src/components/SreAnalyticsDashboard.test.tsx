import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { SreAnalyticsDashboard } from './SreAnalyticsDashboard'

const project = { id: 'p-1', organization_id: 'o-1', name: 'Payments', slug: 'payments' }
const component = { id: 'c-1', project_id: project.id, external_id: 'orders-api', name: 'Orders API',
  kind: 'service', environment: 'development', region: null }
const analytics = {
  scope: { project_id: project.id, start: '2026-12-19T11:00:00Z', end: '2026-12-19T12:00:00Z', interval_seconds: 60,
    service_id: null, environment: null, region: null },
  classification: 'production', authority: 'authoritative', completeness: 'complete',
  freshness: '2026-12-19T11:59:00Z',
  summary: { services: 1, traces: 2, metric_points: 1, logs: 1, error_rate: 0.5,
    span_p50_ms: 8, span_p95_ms: 12, span_p99_ms: 12, active_incidents: 1, resolved_incidents: 0 },
  series: [{ at: '2026-12-19T11:59:00Z', trace_spans: 2, trace_errors: 1, error_rate: 0.5,
    span_p50_ms: 8, span_p95_ms: 12, span_p99_ms: 12, logs: 1, incidents: 1, metrics: {} }],
  services: [{ component_id: component.id, name: component.name, service_name: component.external_id,
    kind: component.kind, environment: component.environment, region: null, traces: 2, metric_points: 1,
    logs: 1, errors: 1, error_rate: 0.5, span_p95_ms: 12, active_incidents: 1,
    latest_observed_at: '2026-12-19T11:59:00Z', health: 'healthy',
    health_basis: 'authoritative OTLP received; no active linked alerts' }],
  incidents: [], logs_by_severity: { error: 1 }, available_environments: ['development'], available_regions: [],
}
function response(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

describe('SRE analytics dashboard', () => {
  afterEach(() => { cleanup(); sessionStorage.clear(); vi.unstubAllGlobals() })

  it('renders API-backed KPIs and charts and applies the selected time filter', async () => {
    const fetchMock = vi.fn(async (_input: RequestInfo | URL) => response(analytics))
    vi.stubGlobal('fetch', fetchMock)
    const onOpenService = vi.fn()
    render(<SreAnalyticsDashboard project={project} token="token" components={[component]}
      onOpenService={onOpenService} onOpenIncident={vi.fn()}/>)

    expect((await screen.findAllByText('2')).length).toBeGreaterThan(0)
    expect(screen.getByRole('img', { name: 'Persisted trace spans chart' })).toBeTruthy()
    expect(screen.getByText(/production · authoritative/)).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Analytics time range'), { target: { value: '24h' } })
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))
    const requested = new URL(String(fetchMock.mock.calls.at(-1)?.[0]))
    expect(requested.searchParams.get('classification')).toBe('production')
    expect(Number(new Date(requested.searchParams.get('end')!).getTime()) -
      Number(new Date(requested.searchParams.get('start')!).getTime())).toBeCloseTo(86_400_000, -3)
  })

  it('renders a compact Overview from the same API measurements without fake throughput', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => response(analytics)))
    render(<SreAnalyticsDashboard compact project={project} token="token" components={[component]}
      onOpenService={vi.fn()} onOpenIncident={vi.fn()} onOpenAnalytics={vi.fn()}/>)
    expect(await screen.findByText('50%')).toBeTruthy()
    expect(screen.getByText('12 ms')).toBeTruthy()
    expect(screen.getByText('Unavailable')).toBeTruthy()
    expect(screen.getByText(/No common authoritative request counter/)).toBeTruthy()
    expect(screen.queryByRole('img', { name: 'Persisted trace spans chart' })).toBeNull()
  })

  it('shows explicit empty and failed-query states instead of fabricated values', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => response({ ...analytics, services: [], series: [], incidents: [],
      summary: { ...analytics.summary, services: 0, traces: 0, metric_points: 0, logs: 0,
        error_rate: null, span_p95_ms: null, span_p99_ms: null } })))
    const props = { project, token: 'token', components: [], onOpenService: vi.fn(), onOpenIncident: vi.fn() }
    const view = render(<SreAnalyticsDashboard {...props}/>)
    expect(await screen.findByText(/No registered services match these filters/)).toBeTruthy()
    view.unmount()

    vi.stubGlobal('fetch', vi.fn(async () => response({ detail: 'query unavailable' }, 503)))
    render(<SreAnalyticsDashboard {...props}/>)
    expect((await screen.findByRole('alert')).textContent).toContain('Analytics unavailable')
  })

  it('does not render previous-project analytics while the next project request is pending', async () => {
    let resolveNext: ((value: Response) => void) | undefined
    const fetchMock = vi.fn((_input: RequestInfo | URL) => fetchMock.mock.calls.length === 1
      ? Promise.resolve(response(analytics))
      : new Promise<Response>(resolve => { resolveNext = resolve }))
    vi.stubGlobal('fetch', fetchMock)
    const props = { token: 'token', components: [component], onOpenService: vi.fn(), onOpenIncident: vi.fn() }
    const view = render(<SreAnalyticsDashboard {...props} project={project}/>)
    expect(await screen.findByText(/production · authoritative/)).toBeTruthy()
    const nextProject = { ...project, id: 'p-2', name: 'Other project' }
    view.rerender(<SreAnalyticsDashboard {...props} project={nextProject}/>)
    expect(screen.getByRole('status').textContent).toContain('Loading project analytics')
    expect(screen.queryByText(/Persisted trace spans/)).toBeNull()
    resolveNext?.(response({ ...analytics, scope: { ...analytics.scope, project_id: 'p-2' } }))
    await waitFor(() => expect(screen.getByText(/production · authoritative/)).toBeTruthy())
  })
})
