import type { Problem, Shift, Worker } from './api/client'

const dates = ['2026-12-07', '2026-12-08', '2026-12-09', '2026-12-10', '2026-12-11']
export function demoProblem(kind: 'chain' | 'shortage'): Problem {
  const zones =
    kind === 'chain'
      ? ['floor', 'washroom', 'waste', 'windows', 'secure']
      : ['floor', 'washroom', 'secure']
  const abilities =
    kind === 'chain'
      ? [[zones[0]], ...zones.slice(0, -1).map((s, i) => [s, zones[i + 1]]), [zones.at(-1)!]]
      : [['floor'], ['floor'], ['washroom'], ['secure']]
  const workers: Worker[] = abilities.map((skills, i) => ({
    id: `cleaner-${i + 1}`,
    skills,
    max_working_minutes: 1800,
    availability: dates.map((date) => ({ start: `${date}T08:00:00Z`, end: `${date}T17:00:00Z` })),
  }))
  const shifts: Shift[] = dates.flatMap((date, day) =>
    ['09', '13'].flatMap((hour, block) =>
      zones.map((zone) => ({
        id: `${['mon', 'tue', 'wed', 'thu', 'fri'][day]}-${block === 0 ? 'am' : 'pm'}-${zone}`,
        start: `${date}T${hour}:00:00Z`,
        end: `${date}T${block === 0 ? '12' : '16'}:00:00Z`,
        required_skills: [zone],
        required_workers: kind === 'shortage' && zone === 'floor' ? 2 : 1,
      })),
    ),
  )
  return { workers, shifts }
}
