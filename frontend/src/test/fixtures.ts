import type { Period, Problem, RecoveryVersion, Version } from '../api/client'
export const problem: Problem = {
  workers: ['worker-a', 'worker-b', 'worker-c'].map((id) => ({
    id,
    skills: ['service'],
    max_working_minutes: 480,
    availability: [{ start: '2026-12-07T09:00:00Z', end: '2026-12-07T17:00:00Z' }],
  })),
  shifts: [
    {
      id: 'morning',
      start: '2026-12-07T09:00:00Z',
      end: '2026-12-07T13:00:00Z',
      required_skills: ['service'],
      required_workers: 1,
    },
    {
      id: 'afternoon',
      start: '2026-12-07T13:00:00Z',
      end: '2026-12-07T17:00:00Z',
      required_skills: ['service'],
      required_workers: 1,
    },
  ],
}
export const period: Period = {
  id: 'period-one',
  name: 'Facilities test',
  input_revision: 0,
  approval_revision: 0,
  active_version_id: null,
  problem,
}
export const initial: Extract<Version, { kind: 'initial' }> = {
  id: 'initial-one',
  period_id: period.id,
  number: 1,
  kind: 'initial',
  source_version_id: null,
  disruption_id: null,
  input_revision: 0,
  base_approval_revision: 0,
  approval_status: 'proposal',
  active: false,
  created_at: '2026-12-01T12:00:00Z',
  approved_at: null,
  problem,
  result: {
    status: 'optimal',
    time_limit_seconds: 10,
    solve_duration_seconds: 0.01,
    assignments: [
      { worker_id: 'worker-a', shift_id: 'morning' },
      { worker_id: 'worker-c', shift_id: 'afternoon' },
    ],
    coverage: { required_positions: 2, filled_positions: 2, uncovered_positions: 0 },
    shortages: [],
  },
}
export const source: Version = {
  ...initial,
  active: true,
  approval_status: 'active',
  approved_at: '2026-12-01T12:01:00Z',
}
export const recovered: RecoveryVersion = {
  ...initial,
  id: 'recovery-two',
  number: 2,
  kind: 'recovery',
  source_version_id: source.id,
  disruption_id: 'absence-one',
  base_approval_revision: 1,
  result: {
    status: 'optimal',
    time_limit_seconds: 10,
    duration_seconds: 0.02,
    assignments: [
      { worker_id: 'worker-b', shift_id: 'morning' },
      { worker_id: 'worker-c', shift_id: 'afternoon' },
    ],
    coverage: { required_positions: 2, filled_positions: 2, uncovered_positions: 0 },
    original_coverage: { required_positions: 2, filled_positions: 2, uncovered_positions: 0 },
    shortages: [],
    disrupted_problem: problem,
    coverage_proven_optimal: true,
    retention_proven_optimal: true,
    selected_source: 'retention',
    coverage_stage: { status: 'optimal', solve_duration_seconds: 0.01, time_limit_seconds: 5 },
    retention_stage: { status: 'optimal', solve_duration_seconds: 0.01, time_limit_seconds: 9 },
    changes: {
      retained: [{ worker_id: 'worker-c', shift_id: 'afternoon' }],
      removed: [{ worker_id: 'worker-a', shift_id: 'morning' }],
      added: [{ worker_id: 'worker-b', shift_id: 'morning' }],
      directly_lost: [{ worker_id: 'worker-a', shift_id: 'morning' }],
      displaced: [],
      affected_workers: ['worker-a', 'worker-b'],
      retention_fraction: 0.5,
    },
  },
}
