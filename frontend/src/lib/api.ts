export interface Organization {
  id: string
  name: string
  slug: string
}

export interface Project {
  id: string
  organization_id: string
  name: string
  slug: string
}

export interface Incident {
  id: string
  project_id: string
  title: string
  description: string
  status: string
  occurred_at: string
}

export interface ComponentRecord {
  id: string
  project_id: string
  external_id: string
  name: string
  kind: string
  environment: string
  region: string | null
}

export interface Remediation {
  id: string
  title: string
  strategy: string
  root_cause_confidence: number | null
  historical_success_rate: number | null
}

export interface Verification {
  id: string
  verdict: 'APPLICABLE' | 'CONTRADICTED' | 'REQUIRES_REVALIDATION'
  explanation: {
    evaluated_preconditions: Array<{
      key: string
      state: string
      reason: string | null
      evidence_refs: string[]
      architecture_event_refs: string[]
    }>
    decision_reason: string
    valid_time: string
    known_at: string
    policy_version: string
  }
}

interface TokenResponse {
  access_token: string
}

const API_BASE = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000').replace(/\/$/, '')

export async function apiRequest<T>(path: string, token?: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  if (token) headers.set('Authorization', `Bearer ${token}`)
  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, { ...init, headers })
  } catch {
    throw new Error(`Cannot reach TraceLens API at ${API_BASE}. Check that the backend is running.`)
  }
  if (!response.ok) {
    let detail = `Request failed (${response.status})`
    try {
      const body = await response.json() as { detail?: string }
      if (body.detail) detail = body.detail
    } catch { /* Keep the HTTP status when the response has no JSON body. */ }
    throw new Error(detail)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export async function login(organizationSlug: string, email: string, password: string): Promise<string> {
  const token = await apiRequest<TokenResponse>('/api/v1/auth/login', undefined, {
    method: 'POST', body: JSON.stringify({ organization_slug: organizationSlug, email, password }),
  })
  return token.access_token
}

export async function registerOrganization(
  organizationName: string, organizationSlug: string, email: string, password: string,
): Promise<void> {
  await apiRequest<Organization>('/api/v1/auth/register', undefined, {
    method: 'POST',
    body: JSON.stringify({ organization_name: organizationName, organization_slug: organizationSlug, email, password }),
  })
}

export function searchRemediations(
  token: string, projectId: string, component: ComponentRecord, query: string,
): Promise<Remediation[]> {
  const params = new URLSearchParams({
    project_id: projectId,
    component_id: component.id,
    environment: component.environment,
    q: query,
  })
  if (component.region) params.set('region', component.region)
  return apiRequest(`/api/v1/remediations/search?${params}`, token)
}

export function verifyRemediation(
  token: string, remediationId: string, component: ComponentRecord,
): Promise<Verification> {
  return apiRequest('/api/v1/verification', token, {
    method: 'POST',
    body: JSON.stringify({
      remediation_id: remediationId,
      component_id: component.id,
      environment: component.environment,
      region: component.region,
    }),
  })
}
