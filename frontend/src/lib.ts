import type { Interval, Problem, Shift, Worker } from './api/client'

export const DAY = 86_400_000
export function utcInput(value: string): string {
  return new Date(value).toISOString().slice(0, 16)
}
export function fromUtcInput(value: string): string {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value))
    throw new Error('Enter a complete date and time in UTC, to the minute.')
  const date = new Date(value + ':00Z')
  if (!Number.isFinite(date.getTime()) || date.toISOString().slice(0, 16) !== value)
    throw new Error('Enter a valid UTC date and time.')
  return date.toISOString()
}
export function timestamp(value: string | null): string {
  return value
    ? new Intl.DateTimeFormat('en-GB', {
        dateStyle: 'medium',
        timeStyle: 'short',
        timeZone: 'UTC',
      }).format(new Date(value)) + ' UTC'
    : 'Not approved'
}
export function clock(value: number): string {
  return new Date(value).toISOString().slice(11, 16)
}
export function weekStart(value: string): number {
  const day = new Date(value)
  day.setUTCHours(0, 0, 0, 0)
  return day.getTime() - ((day.getUTCDay() + 6) % 7) * DAY
}
export function segment(
  interval: Interval,
  day: number,
): { label: string; before: boolean; after: boolean } | null {
  const start = Date.parse(interval.start),
    end = Date.parse(interval.end)
  if (start >= day + DAY || end <= day) return null
  return {
    label: `${clock(Math.max(start, day))}–${end >= day + DAY ? '24:00' : clock(end)}`,
    before: start < day,
    after: end > day + DAY,
  }
}
export function skills(value: string): string[] {
  return [
    ...new Set(
      value
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean),
    ),
  ]
}
export function interval(start: string, end: string): Interval {
  const result = { start: fromUtcInput(start), end: fromUtcInput(end) }
  if (result.end <= result.start) throw new Error('The end must be after the start.')
  return result
}
export function validateWorker(worker: Worker, problem: Problem, original?: string): Worker {
  const id = worker.id.trim()
  if (!id || id.length > 128)
    throw new Error('Worker identifier is required and must be at most 128 characters.')
  if (problem.workers.some((w) => w.id === id && w.id !== original))
    throw new Error('Worker identifier is already in use.')
  if (!Number.isSafeInteger(worker.max_working_minutes) || worker.max_working_minutes < 0)
    throw new Error('Maximum working minutes must be a non-negative safe integer.')
  for (const range of worker.availability)
    if (range.end <= range.start) throw new Error('Availability end must be after its start.')
  return { ...worker, id }
}
export function validateShift(shift: Shift, problem: Problem, original?: string): Shift {
  const id = shift.id.trim()
  if (!id || id.length > 128)
    throw new Error('Shift identifier is required and must be at most 128 characters.')
  if (problem.shifts.some((s) => s.id === id && s.id !== original))
    throw new Error('Shift identifier is already in use.')
  if (
    !Number.isSafeInteger(shift.required_workers) ||
    shift.required_workers < 1 ||
    shift.required_workers > 1000
  )
    throw new Error('Required workers must be a whole number from 1 to 1000.')
  if (shift.end <= shift.start) throw new Error('Shift end must be after its start.')
  return { ...shift, id }
}
