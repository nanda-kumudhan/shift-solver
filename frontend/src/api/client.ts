import type { components } from './generated'

export type Problem = components['schemas']['SchedulingProblem']
export type Worker = components['schemas']['Worker']
export type Shift = components['schemas']['Shift']
export type Interval = components['schemas']['Interval']
export type Assignment = components['schemas']['Assignment']
export type Coverage = components['schemas']['Coverage']
export type Period = components['schemas']['PlanningPeriodDocument']
export type PeriodSummary = components['schemas']['PlanningPeriodSummary']
export type Version =
  components['schemas']['InitialVersion'] | components['schemas']['RecoveryVersion']
export type RecoveryVersion = components['schemas']['RecoveryVersion']
export type Disruption = components['schemas']['Disruption']
export type SavedDisruption = components['schemas']['DisruptionResponse']
type ErrorBody = components['schemas']['ErrorBody']

export class ApiError extends Error {
  constructor(
    public code: string,
    message: string,
    public status: number,
    public details: ErrorBody['details'] = [],
  ) {
    super(message)
  }
}

export function parseVersion(value: unknown): Version {
  if (
    !value ||
    typeof value !== 'object' ||
    !('kind' in value) ||
    !('result' in value) ||
    !('id' in value)
  )
    throw new ApiError('invalid_response', 'The API returned an invalid schedule version.', 0)
  const { kind, result } = value
  if (
    (kind !== 'initial' && kind !== 'recovery') ||
    !result ||
    typeof result !== 'object' ||
    !('status' in result) ||
    !['optimal', 'feasible', 'unknown', 'invalid', 'infeasible'].includes(String(result.status)) ||
    !('assignments' in result) ||
    (result.assignments !== null && !Array.isArray(result.assignments)) ||
    (kind === 'recovery' && (!('changes' in result) || !('coverage_proven_optimal' in result)))
  )
    throw new ApiError('invalid_response', 'The API returned an invalid schedule version.', 0)
  return value as Version
}

const base = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '')
async function request<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  let response: Response
  try {
    response = await fetch(base + path, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(
      'network_error',
      'Cannot reach the API. Check the backend and refresh before retrying.',
      0,
    )
  }
  const data: unknown = await response.json().catch(() => null)
  if (response.ok && !response.headers.get('content-type')?.includes('application/json'))
    throw new ApiError(
      'invalid_response',
      'Expected JSON from the API. Check the API base URL or proxy.',
      0,
    )
  if (!response.ok) {
    if (
      data &&
      typeof data === 'object' &&
      'error' in data &&
      data.error &&
      typeof data.error === 'object'
    ) {
      const error = data.error as ErrorBody
      throw new ApiError(error.code, error.message, response.status, error.details)
    }
    throw new ApiError(
      'http_error',
      `The API request failed (${response.status}). Refresh before retrying.`,
      response.status,
    )
  }
  return data as T
}

// GET pagination is read-only. Mutations are never automatically retried.
async function pages<T>(path: string): Promise<T[]> {
  const values: T[] = []
  for (let offset = 0; ; offset += 100) {
    const page = await request<T[]>(`${path}?offset=${offset}&limit=100`)
    values.push(...page)
    if (page.length < 100) return values
  }
}
export const api = {
  health: () => request<components['schemas']['HealthResponse']>('/health'),
  ready: () => request<{ status: 'ready' }>('/ready'),
  periods: () => pages<PeriodSummary>('/planning-periods'),
  period: (id: string) => request<Period>(`/planning-periods/${id}`),
  create: (name: string, problem: Problem) =>
    request<Period>('/planning-periods', 'POST', { name, problem }),
  update: (period: Period, problem: Problem) =>
    request<Period>(`/planning-periods/${period.id}/inputs`, 'PUT', {
      expected_input_revision: period.input_revision,
      problem,
    }),
  active: async (id: string) => {
    const value = await request<unknown>(`/planning-periods/${id}/active-schedule`)
    return value === null ? null : parseVersion(value)
  },
  history: async (id: string) =>
    (await pages<unknown>(`/planning-periods/${id}/versions`)).map(parseVersion),
  version: async (id: string) => parseVersion(await request<unknown>(`/schedule-versions/${id}`)),
  generate: async (period: Period, seconds: number) =>
    parseVersion(
      await request<unknown>(`/planning-periods/${period.id}/schedule-proposals`, 'POST', {
        expected_input_revision: period.input_revision,
        time_limit_seconds: seconds,
      }),
    ),
  approve: async (version: Version) =>
    parseVersion(
      await request<unknown>(`/schedule-versions/${version.id}/approval`, 'POST', {
        expected_input_revision: version.input_revision,
        expected_approval_revision: version.base_approval_revision,
      }),
    ),
  disruption: (source: Version, period: Period, disruption: Disruption) =>
    request<SavedDisruption>(`/schedule-versions/${source.id}/disruptions`, 'POST', {
      expected_input_revision: period.input_revision,
      expected_approval_revision: period.approval_revision,
      disruption,
    }),
  recover: async (saved: SavedDisruption, revision: number, seconds: number) =>
    parseVersion(
      await request<unknown>(`/disruptions/${saved.id}/recovery-proposals`, 'POST', {
        expected_input_revision: revision,
        time_limit_seconds: seconds,
      }),
    ),
}
