import { describe, expect, it } from 'vitest'
import {
  fromUtcInput,
  interval,
  segment,
  timestamp,
  utcInput,
  validateShift,
  validateWorker,
  weekStart,
  DAY,
} from './lib'
import { problem } from './test/fixtures'
import { parseVersion } from './api/client'
import { initial, recovered } from './test/fixtures'
describe('UTC and interval boundaries', () => {
  it('round trips UTC and normalises explicit offsets', () => {
    expect(utcInput('2026-12-07T09:00+01:00')).toBe('2026-12-07T08:00')
    expect(fromUtcInput('2026-12-07T09:00')).toBe('2026-12-07T09:00:00.000Z')
    expect(timestamp('2026-12-07T09:00Z')).toContain('09:00 UTC')
  })
  it.each(['2026-02-30T09:00', '2026-12-07T09:00:01', '', 'bad'])(
    'rejects invalid minute timestamp %s',
    (value) => expect(() => fromUtcInput(value)).toThrow(),
  )
  it('rejects reversed and zero intervals', () =>
    expect(() => interval('2026-12-07T10:00', '2026-12-07T10:00')).toThrow(/after/))
  it('splits multi-day shifts without truncating their actual interval', () => {
    const range = { start: '2026-12-07T23:00Z', end: '2026-12-10T02:00Z' },
      day = weekStart(range.start)
    expect(segment(range, day)).toEqual({ label: '23:00–24:00', before: false, after: true })
    expect(segment(range, day + DAY)).toEqual({ label: '00:00–24:00', before: true, after: true })
    expect(segment(range, day + 3 * DAY)).toEqual({
      label: '00:00–02:00',
      before: true,
      after: false,
    })
    expect(segment(range, day + 4 * DAY)).toBeNull()
  })
})
describe('worker and shift validation', () => {
  it.each([-1, 0.5, NaN])('rejects invalid working limits %s', (value) =>
    expect(() =>
      validateWorker({ ...problem.workers[0], max_working_minutes: value }, problem, 'worker-a'),
    ).toThrow(),
  )
  it('rejects duplicate identifiers and accepts unavailable workers', () => {
    expect(() => validateWorker(problem.workers[0], problem)).toThrow(/already/)
    expect(
      validateWorker(
        { ...problem.workers[0], id: 'new', availability: [], max_working_minutes: 0 },
        problem,
      ).availability,
    ).toEqual([])
  })
  it.each([0, -1, 1.5])('rejects invalid staffing %s', (count) =>
    expect(() =>
      validateShift({ ...problem.shifts[0], required_workers: count }, problem, 'morning'),
    ).toThrow(),
  )
  it('rejects reversed shift intervals', () =>
    expect(() =>
      validateShift({ ...problem.shifts[0], end: problem.shifts[0].start }, problem, 'morning'),
    ).toThrow(/after/))
})
it('discriminates versions and preserves non-solution outcomes', () => {
  expect(parseVersion(initial).kind).toBe('initial')
  expect(parseVersion(recovered).kind).toBe('recovery')
  expect(() => parseVersion({ ...initial, kind: 'unsupported' })).toThrow()
  expect(
    parseVersion({
      ...initial,
      result: { ...initial.result, status: 'unknown', assignments: null, coverage: null },
    }).result.assignments,
  ).toBeNull()
})
