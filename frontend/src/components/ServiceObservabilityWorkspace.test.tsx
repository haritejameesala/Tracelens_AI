import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ServiceObservabilityWorkspace } from './ServiceObservabilityWorkspace'

const component = { id: 'c-1', project_id: 'p-1', external_id: 'orders-api', name: 'Orders API',
  kind: 'service', environment: 'development', region: null }
function response(body: unknown) {
  return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
}

describe('service observability workspace', () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals() })

  it('keeps synthetic OTLP data out of the production view and shows provider status', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => response({
      scope: { component_id: component.id, service_name: component.external_id,
        environment: component.environment, region: null, start: '2026-12-19T11:00:00Z',
        end: '2026-12-19T12:00:00Z' },
      sources: {
        otlp: { status: 'connected_with_data', scope_status: 'verified',
          scope_provenance: 'authenticated_project_credential',
          trust_summary: { evidence_authority: { synthetic: 1 },
            credential_classification: { synthetic_lab: 1 } },
          traces: [{ traceID: 'synthetic-trace', evidence_authority: 'synthetic',
            observed_at: '2026-12-19T11:30:00Z', data: { traceId: 'synthetic-trace' } }],
          metrics: [{ evidence_id: 'metric-1', evidence_authority: 'synthetic', observed_at: '2026-12-19T11:30:00Z',
            data: { name: 'queue.depth', gauge: { dataPoints: [{ asInt: '4' }] } } }],
          logs: [{ evidence_id: 'log-1', evidence_authority: 'synthetic', observed_at: '2026-12-19T11:30:00Z',
            data: { severityText: 'INFO', body: { stringValue: 'worker completed job' } } }] },
        prometheus: { status: 'not_configured', metrics: [] },
        tempo: { status: 'not_configured', traces: [] },
        loki: { status: 'not_configured', streams: [] },
      },
    })))
    render(<ServiceObservabilityWorkspace component={component} token="session"/>)

    expect((await screen.findAllByText('0')).length).toBeGreaterThan(0)
    expect(screen.getByText(/No trace spans in this trust class/)).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Service trust classification'), { target: { value: 'synthetic' } })
    expect((await screen.findAllByText('1')).length).toBeGreaterThan(0)
    expect(screen.getByText('OTLP storage')).toBeTruthy()
    expect(screen.getAllByText('Not configured').length).toBe(3)
    expect(screen.getByText(/synthetic view · evidence authority synthetic/)).toBeTruthy()
  })
})
