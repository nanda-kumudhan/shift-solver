import { useState, type FormEvent } from 'react'
import { useMutation } from '@tanstack/react-query'
import { useParams } from 'react-router-dom'
import { Plus, Pencil, Trash2 } from 'lucide-react'
import { api, type Period, type Problem, type Worker, type Shift } from './api/client'
import { useWorkspace, useRefresh } from './queries'
import { Dialog, Empty, ErrorNotice, Loading } from './ui'
import { interval, skills, timestamp, utcInput, validateShift, validateWorker } from './lib'

export type RangeDraft = { start: string; end: string }
const freshRange = (): RangeDraft => ({ start: '2026-12-07T08:00', end: '2026-12-07T17:00' })
export function AvailabilityFields({
  ranges,
  change,
  prefix = 'Availability',
}: {
  ranges: RangeDraft[]
  change: (ranges: RangeDraft[]) => void
  prefix?: string
}) {
  return (
    <div className="intervals">
      {ranges.map((range, index) => (
        <fieldset key={index}>
          <legend>
            {prefix} {index + 1} · UTC
          </legend>
          <div className="form-grid">
            {(['start', 'end'] as const).map((field) => (
              <label key={field}>
                {prefix} {index + 1} {field} (UTC)
                <input
                  type="datetime-local"
                  step="60"
                  required
                  value={range[field]}
                  onChange={(e) =>
                    change(
                      ranges.map((r, i) => (i === index ? { ...r, [field]: e.target.value } : r)),
                    )
                  }
                />
              </label>
            ))}
          </div>
          <button
            type="button"
            className="text-button danger"
            onClick={() => change(ranges.filter((_, i) => i !== index))}
          >
            Remove {prefix.toLowerCase()} {index + 1}
          </button>
        </fieldset>
      ))}
      <button
        type="button"
        className="button secondary"
        onClick={() => change([...ranges, freshRange()])}
      >
        <Plus size={16} />
        Add {prefix.toLowerCase()} interval
      </button>
    </div>
  )
}

export function WorkerEditor({
  period,
  original,
  close,
}: {
  period: Period
  original?: Worker
  close: () => void
}) {
  const refresh = useRefresh()
  const [id, setId] = useState(original?.id ?? '')
  const [skillText, setSkills] = useState(original?.skills.join(', ') ?? '')
  const [minutes, setMinutes] = useState(String(original?.max_working_minutes ?? 2400))
  const [ranges, setRanges] = useState<RangeDraft[]>(() =>
    original
      ? original.availability.map((r) => ({ start: utcInput(r.start), end: utcInput(r.end) }))
      : [freshRange()],
  )
  const [error, setError] = useState<Error | null>(null)
  const save = useMutation({
    mutationFn: (problem: Problem) => api.update(period, problem),
    onSuccess: async () => {
      await refresh()
      close()
    },
  })
  function submit(e: FormEvent) {
    e.preventDefault()
    if (save.isPending) return
    try {
      if (!minutes.trim()) throw new Error('Maximum working minutes are required.')
      const worker = validateWorker(
        {
          id,
          skills: skills(skillText),
          max_working_minutes: Number(minutes),
          availability: ranges.map((r) => interval(r.start, r.end)),
        },
        period.problem,
        original?.id,
      )
      const workers = original
        ? period.problem.workers.map((w) => (w.id === original.id ? worker : w))
        : [...period.problem.workers, worker]
      setError(null)
      save.mutate({ ...period.problem, workers })
    } catch (e) {
      setError(e instanceof Error ? e : new Error('Invalid worker.'))
    }
  }
  return (
    <Dialog title={original ? 'Edit worker' : 'Add worker'} onClose={close} busy={save.isPending}>
      <form onSubmit={submit}>
        <ErrorNotice
          error={error ?? save.error}
          onRefresh={() => {
            close()
            void refresh()
          }}
        />
        <label>
          Worker identifier
          <input
            autoFocus
            required
            maxLength={128}
            value={id}
            onChange={(e) => setId(e.target.value)}
          />
        </label>
        <label>
          Skills (comma-separated)
          <input
            value={skillText}
            onChange={(e) => setSkills(e.target.value)}
            placeholder="floor, washroom"
          />
        </label>
        <label>
          Maximum working minutes for this period
          <input
            type="number"
            min="0"
            step="1"
            required
            value={minutes}
            onChange={(e) => setMinutes(e.target.value)}
          />
        </label>
        <h3>Availability</h3>
        <p className="muted">All times are UTC. No intervals means unavailable.</p>
        <AvailabilityFields ranges={ranges} change={setRanges} />
        <div className="dialog-actions">
          <button
            type="button"
            className="button secondary"
            disabled={save.isPending}
            onClick={close}
          >
            Cancel
          </button>
          <button className="button primary" disabled={save.isPending}>
            {save.isPending ? 'Saving…' : 'Save worker'}
          </button>
        </div>
      </form>
    </Dialog>
  )
}

export function ShiftEditor({
  period,
  original,
  close,
}: {
  period: Period
  original?: Shift
  close: () => void
}) {
  const refresh = useRefresh()
  const [id, setId] = useState(original?.id ?? '')
  const [skillText, setSkills] = useState(original?.required_skills.join(', ') ?? '')
  const [count, setCount] = useState(String(original?.required_workers ?? 1))
  const [start, setStart] = useState(original ? utcInput(original.start) : '2026-12-07T09:00')
  const [end, setEnd] = useState(original ? utcInput(original.end) : '2026-12-07T12:00')
  const [error, setError] = useState<Error | null>(null)
  const save = useMutation({
    mutationFn: (problem: Problem) => api.update(period, problem),
    onSuccess: async () => {
      await refresh()
      close()
    },
  })
  function submit(e: FormEvent) {
    e.preventDefault()
    if (save.isPending) return
    try {
      const shift = validateShift(
        {
          id,
          ...interval(start, end),
          required_skills: skills(skillText),
          required_workers: Number(count),
        },
        period.problem,
        original?.id,
      )
      const shifts = original
        ? period.problem.shifts.map((s) => (s.id === original.id ? shift : s))
        : [...period.problem.shifts, shift]
      setError(null)
      save.mutate({ ...period.problem, shifts })
    } catch (e) {
      setError(e instanceof Error ? e : new Error('Invalid shift.'))
    }
  }
  return (
    <Dialog title={original ? 'Edit shift' : 'Add shift'} onClose={close} busy={save.isPending}>
      <form onSubmit={submit}>
        <ErrorNotice
          error={error ?? save.error}
          onRefresh={() => {
            close()
            void refresh()
          }}
        />
        <label>
          Shift identifier
          <input
            autoFocus
            required
            maxLength={128}
            value={id}
            onChange={(e) => setId(e.target.value)}
          />
        </label>
        <div className="form-grid">
          <label>
            Start (UTC)
            <input
              type="datetime-local"
              step="60"
              required
              value={start}
              onChange={(e) => setStart(e.target.value)}
            />
          </label>
          <label>
            End (UTC)
            <input
              type="datetime-local"
              step="60"
              required
              value={end}
              onChange={(e) => setEnd(e.target.value)}
            />
          </label>
        </div>
        <label>
          Required skills (comma-separated)
          <input value={skillText} onChange={(e) => setSkills(e.target.value)} />
        </label>
        <label>
          Required workers
          <input
            type="number"
            min="1"
            max="1000"
            step="1"
            required
            value={count}
            onChange={(e) => setCount(e.target.value)}
          />
        </label>
        <div className="dialog-actions">
          <button
            type="button"
            className="button secondary"
            disabled={save.isPending}
            onClick={close}
          >
            Cancel
          </button>
          <button className="button primary" disabled={save.isPending}>
            {save.isPending ? 'Saving…' : 'Save shift'}
          </button>
        </div>
      </form>
    </Dialog>
  )
}

function RemoveDialog({
  period,
  kind,
  id,
  close,
}: {
  period: Period
  kind: 'workers' | 'shifts'
  id: string
  close: () => void
}) {
  const refresh = useRefresh()
  const remove = useMutation({
    mutationFn: () =>
      api.update(period, {
        ...period.problem,
        workers:
          kind === 'workers'
            ? period.problem.workers.filter((w) => w.id !== id)
            : period.problem.workers,
        shifts:
          kind === 'shifts'
            ? period.problem.shifts.filter((s) => s.id !== id)
            : period.problem.shifts,
      }),
    onSuccess: async () => {
      await refresh()
      close()
    },
  })
  return (
    <Dialog
      title={`Remove ${kind === 'workers' ? 'worker' : 'shift'}`}
      onClose={close}
      busy={remove.isPending}
    >
      <p>
        Remove <strong>{id}</strong> from editable inputs? Historical schedules remain unchanged.
      </p>
      <ErrorNotice
        error={remove.error}
        onRefresh={() => {
          close()
          void refresh()
        }}
      />
      <div className="dialog-actions">
        <button className="button secondary" disabled={remove.isPending} onClick={close}>
          Cancel
        </button>
        <button
          className="button destructive"
          disabled={remove.isPending}
          onClick={() => remove.mutate()}
        >
          {remove.isPending ? 'Removing…' : 'Confirm removal'}
        </button>
      </div>
    </Dialog>
  )
}

export function InputsPage({ kind }: { kind: 'workers' | 'shifts' }) {
  const { periodId = '' } = useParams()
  const { period } = useWorkspace(periodId)
  const refresh = useRefresh()
  const [editing, setEditing] = useState<{ period: Period; item?: Worker | Shift } | null>(null)
  const [removing, setRemoving] = useState<{ period: Period; id: string } | null>(null)
  if (period.isPending) return <Loading />
  if (period.isError) return <ErrorNotice error={period.error} onRefresh={() => void refresh()} />
  const data = period.data
  return (
    <>
      <header className="page-heading">
        <div>
          <p className="eyebrow">Editable planning inputs · revision {data.input_revision}</p>
          <h1>{kind === 'workers' ? 'Workers' : 'Shifts'}</h1>
        </div>
        <button className="button primary" onClick={() => setEditing({ period: data })}>
          <Plus size={18} />
          {kind === 'workers' ? 'Add worker' : 'Add shift'}
        </button>
      </header>
      {data.active_version_id && (
        <p className="notice">
          Editing inputs does not replace the approved schedule. Generate and approve a new initial
          proposal after editing.
        </p>
      )}
      <section className="panel">
        <div className="section-heading">
          <h2>
            {data.problem[kind].length} {kind}
          </h2>
          <span className="metadata">All timestamps UTC</span>
        </div>
        {!data.problem[kind].length ? (
          <Empty>
            No {kind} yet. Add the first {kind === 'workers' ? 'worker' : 'shift'} to start
            planning.
          </Empty>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Identifier</th>
                  <th scope="col">Skills</th>
                  <th scope="col">
                    {kind === 'workers' ? 'Availability / limit' : 'Interval / staffing'}
                  </th>
                  <th scope="col">Actions</th>
                </tr>
              </thead>
              <tbody>
                {data.problem[kind].map((item) => (
                  <tr key={item.id}>
                    <th scope="row">{item.id}</th>
                    <td>
                      {('skills' in item ? item.skills : item.required_skills).join(', ') ||
                        ('skills' in item ? 'No skills recorded' : 'None required')}
                    </td>
                    <td>
                      {'availability' in item ? (
                        <>
                          {item.availability.length ? (
                            <>
                              <div className="time-line">
                                {timestamp(item.availability[0].start)} —{' '}
                                {timestamp(item.availability[0].end)}
                              </div>
                              {item.availability.length > 1 && (
                                <details className="availability-summary">
                                  <summary>
                                    {item.availability.length - 1} more availability intervals
                                  </summary>
                                  {item.availability.slice(1).map((range, i) => (
                                    <div className="time-line" key={i}>
                                      {timestamp(range.start)} — {timestamp(range.end)}
                                    </div>
                                  ))}
                                </details>
                              )}
                            </>
                          ) : (
                            'Unavailable'
                          )}
                          <p className="metadata">Limit: {item.max_working_minutes} minutes</p>
                        </>
                      ) : (
                        <>
                          {timestamp(item.start)} — {timestamp(item.end)}
                          <p className="metadata">{item.required_workers} workers required</p>
                        </>
                      )}
                    </td>
                    <td>
                      <div className="row-actions">
                        <button
                          className="icon-button"
                          aria-label={`Edit ${item.id}`}
                          onClick={() => setEditing({ period: data, item })}
                        >
                          <Pencil size={17} />
                        </button>
                        <button
                          className="icon-button danger"
                          aria-label={`Remove ${item.id}`}
                          onClick={() => setRemoving({ period: data, id: item.id })}
                        >
                          <Trash2 size={17} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {editing &&
        (kind === 'workers' ? (
          <WorkerEditor
            period={editing.period}
            original={editing.item as Worker | undefined}
            close={() => setEditing(null)}
          />
        ) : (
          <ShiftEditor
            period={editing.period}
            original={editing.item as Shift | undefined}
            close={() => setEditing(null)}
          />
        ))}
      {removing && (
        <RemoveDialog
          period={removing.period}
          id={removing.id}
          kind={kind}
          close={() => setRemoving(null)}
        />
      )}
    </>
  )
}
