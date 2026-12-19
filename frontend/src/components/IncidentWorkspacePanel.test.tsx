import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { IncidentWorkspacePanel } from './IncidentWorkspacePanel'

const incident = { id: 'i-1', project_id: 'p-1', title: 'Pool exhaustion',
  description: 'Connections exhausted', status: 'open', occurred_at: '2026-12-19T11:00:00Z' }
const report = {
  id: 'run-1', project_id: incident.project_id, incident_id: incident.id, component_id: 'c-1',
  status: 'completed', created_at: '2026-12-19T11:20:00Z',
  report: { summary: 'Pool capacity exceeded', ai_status: 'complete', memory_status: 'recalled',
    hypotheses: [{ title: 'Pool configuration', rationale: 'Current evidence supports review.' }],
    memory: [{ id: 'memory-1', source: 'hindsight', incident_id: 'historic-i', project_id: 'p-1',
      text: 'Historical remediation: tune pool size.', provenance: { retrieval_id: 'recall-7' } }],
    verification: [{ verdict: 'REQUIRES_REVALIDATION', verification_id: 'v-1' }] },
}
function response(body: unknown) {
  return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
}

describe('incident evidence workspace', () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals() })

  it('renders persisted timeline, evidence provenance, investigation and deterministic verdict', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => response({
      incident, affected_services: [{ id: 'c-1', name: 'Orders API', external_id: 'orders-api',
        environment: 'development', region: null }],
      alerts: [], evidence: [{ id: 'e-1', evidence_type: 'configuration', provider: 'change-review',
        source_ref: 'ticket://42', observed_at: '2026-12-19T11:05:00Z', authority: 'authoritative',
        source_kind: 'human_verified', verified_at: '2026-12-19T11:06:00Z', component_id: 'c-1', payload: {} }],
      architecture_events: [], investigations: [report], follow_ups: [], outcomes: [],
      timeline: [{ type: 'evidence_recorded', at: '2026-12-19T11:05:00Z', source: 'change-review',
        description: 'configuration', authority: 'authoritative', evidence_id: 'e-1' }],
    })))
    const onOpen = vi.fn()
    render(<IncidentWorkspacePanel incident={incident} token="session" onOpenInvestigation={onOpen}/>)

    expect(await screen.findByText('Orders API · development')).toBeTruthy()
    expect(screen.getByText(/Source reference: ticket:\/\/42/)).toBeTruthy()
    expect(screen.getAllByText(/authoritative/).length).toBeGreaterThan(0)
    expect(screen.getByText('Pool capacity exceeded')).toBeTruthy()
    expect(screen.getByText(/Historical context · advisory/)).toBeTruthy()
    expect(screen.getByText(/Historical remediation: tune pool size/)).toBeTruthy()
    expect(screen.getByText(/original incident historic-i/)).toBeTruthy()
    expect(screen.getByText('REQUIRES_REVALIDATION')).toBeTruthy()
    await waitFor(() => expect(screen.getByText(/Incident severity and resolution time are not fields/)).toBeTruthy())
  })
})
