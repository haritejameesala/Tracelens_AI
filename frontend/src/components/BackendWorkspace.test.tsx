import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { BackendWorkspace } from './BackendWorkspace'

const project = { id: 'project-1', organization_id: 'org-1', name: 'Commerce', slug: 'commerce' }
const service = {
  id: 'component-1', project_id: project.id, external_id: 'svc:orders-api', name: 'orders-api',
  kind: 'service', environment: 'production', region: 'us-east-1',
}
const remediation = {
  id: 'remediation-1', title: 'Tune the PostgreSQL connection pool',
  strategy: 'Reduce application pool pressure and confirm direct PostgreSQL connectivity.',
  root_cause_confidence: 0.9, historical_success_rate: 0.8,
}

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

describe('authenticated backend workspace', () => {
  afterEach(() => {
    cleanup()
    sessionStorage.clear()
    vi.unstubAllGlobals()
  })

  it('authenticates, retrieves scoped history, then shows the deterministic API verdict and evidence', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(input))
      if (url.pathname.endsWith('/auth/login')) return jsonResponse({ access_token: 'session-token' })
      if (url.pathname.endsWith('/organizations/me')) return jsonResponse({ id: 'org-1', name: 'Commerce SRE', slug: 'commerce-sre' })
      if (url.pathname.endsWith('/projects')) return jsonResponse([project])
      if (url.pathname.endsWith('/components')) return jsonResponse([service])
      if (url.pathname.endsWith('/incidents')) return jsonResponse([])
      if (url.pathname.endsWith('/remediations/search')) return jsonResponse([remediation])
      if (url.pathname.endsWith('/verification')) return jsonResponse({
        id: 'verification-1', verdict: 'CONTRADICTED', explanation: {
          evaluated_preconditions: [{ key: 'direct postgres connection', state: 'violated',
            reason: 'authoritative_precondition_violated', evidence_refs: ['evidence-1'],
            architecture_event_refs: ['event-1'] }],
          decision_reason: 'fresh_authoritative_violation', valid_time: '2026-12-16T12:00:00Z',
          known_at: '2026-12-16T12:00:00Z', policy_version: 'arbiter-1.0',
        },
      }, 201)
      throw new Error(`Unexpected request ${init?.method ?? 'GET'} ${url.pathname}`)
    })
    vi.stubGlobal('fetch', fetchMock)
    render(<BackendWorkspace />)

    fireEvent.change(screen.getByLabelText('Organization slug'), { target: { value: 'commerce-sre' } })
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'sre@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'test-password-long-enough' } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))

    await screen.findByText('Commerce SRE')
    const retrieveButton = screen.getByRole('button', { name: 'Retrieve candidates' })
    await waitFor(() => expect((retrieveButton as HTMLButtonElement).disabled).toBe(false))
    fireEvent.click(retrieveButton)
    await screen.findByText(remediation.title)
    const searchCall = fetchMock.mock.calls.find(([input]) => String(input).includes('/remediations/search'))
    expect(searchCall).toBeTruthy()
    const searchUrl = new URL(String(searchCall?.[0]))
    expect(searchUrl.searchParams.get('component_id')).toBe(service.id)
    expect(searchUrl.searchParams.get('project_id')).toBe(project.id)
    expect(searchUrl.searchParams.get('environment')).toBe('production')
    expect(searchUrl.searchParams.get('region')).toBe('us-east-1')

    fireEvent.click(screen.getByRole('button', { name: 'Run deterministic check' }))
    await screen.findByText('CONTRADICTED')
    expect(screen.getByText(/evidence-1/)).toBeTruthy()
    expect(screen.getByText(/event-1/)).toBeTruthy()
    const verificationCall = fetchMock.mock.calls.find(([input]) => String(input).includes('/api/v1/verification'))
    expect(verificationCall?.[1]?.method).toBe('POST')
    expect(new Headers(verificationCall?.[1]?.headers).get('Authorization')).toBe('Bearer session-token')
  })
})
