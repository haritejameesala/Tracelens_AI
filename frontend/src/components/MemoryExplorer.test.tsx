import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MemoryExplorer } from './MemoryExplorer'

const projectId = 'project-1'
const components = [{ id: 'component-1', project_id: projectId, external_id: 'orders', name: 'orders-api', kind: 'service', environment: 'development', region: null }]
const incidents = [{ id: 'incident-1', project_id: projectId, title: 'Connection exhaustion', description: '', status: 'resolved', occurred_at: '2026-12-19T00:00:00Z' }]
function response(body: unknown) { return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } }) }

describe('Memory Explorer', () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals() })

  it('renders API-backed memory overview and library detail with provenance and versions', async () => {
    const onEvidenceClick = vi.fn()
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input))
      if (url.pathname.endsWith('/memory/overview')) return response({ project_id: projectId, memories: { retained: 1, pending: 0 }, total_confirmed_outcomes: 1, open_conflicts: 0, resolved_conflicts: 0, remediation: { records: 0, verified_records: 0, effective: 0, partially_effective: 0, ineffective: 0, regressed: 0, effectiveness_rate: null, recurrence_rate: null, mean_time_to_recovery_seconds: null } })
      if (url.pathname.endsWith('/memory/library')) return response([{ id: 'outcome-1', project_id: projectId, incident_id: 'incident-1', component_id: 'component-1', root_cause: 'Direct connection pool exhausted', remediation: 'Use a bounded pool', outcome: 'Recovered', lessons: '', memory_status: 'retained', memory_id: null, memory_error: null, memory_attempt_count: 1, memory_next_attempt_at: null, memory_version: 1, structured_memory: { provenance: { evidence_ids: ['evidence-1'] } }, confirmed_at: '2026-12-19T00:00:00Z' }])
      if (url.pathname.endsWith('/memory/outcomes/outcome-1/versions')) return response([{ version: 1, created_at: '2026-12-19T00:00:00Z', change_reason: 'Engineer-confirmed', snapshot: {} }])
      throw new Error(`Unexpected ${url.pathname}`)
    })
    vi.stubGlobal('fetch', fetchMock)
    render(<MemoryExplorer token="session" projectId={projectId} components={components} incidents={incidents} canWrite canAdmin onEvidenceClick={onEvidenceClick} />)
    expect(await screen.findByRole('heading', { name: 'Confirmed memories' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Library' }))
    fireEvent.click(await screen.findByRole('button', { name: /Direct connection pool exhausted/ }))
    expect(await screen.findByRole('button', { name: 'evidence-1' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'evidence-1' }))
    expect(onEvidenceClick).toHaveBeenCalledWith('evidence-1')
    expect(screen.getByText(/Engineer-confirmed/)).toBeTruthy()
  })

  it('shows an honest empty state when the project has no memories', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input))
      if (url.pathname.endsWith('/memory/overview')) return response({ project_id: projectId, memories: {}, total_confirmed_outcomes: 0, open_conflicts: 0, resolved_conflicts: 0, remediation: { records: 0, verified_records: 0, effective: 0, partially_effective: 0, ineffective: 0, regressed: 0, effectiveness_rate: null, recurrence_rate: null, mean_time_to_recovery_seconds: null } })
      if (url.pathname.endsWith('/memory/library')) return response([])
      throw new Error(`Unexpected ${url.pathname}`)
    })
    vi.stubGlobal('fetch', fetchMock)
    render(<MemoryExplorer token="session" projectId={projectId} components={components} incidents={incidents} canWrite={false} canAdmin={false} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Library' }))
    expect(await screen.findByText('No confirmed memories match this project and filter.')).toBeTruthy()
  })
})
