import { useState, type FormEvent } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { ChevronLeft, ChevronRight, Play, ShieldCheck, UserMinus } from 'lucide-react'
import {
  api,
  type Assignment,
  type Disruption,
  type Period,
  type Shift,
  type RecoveryVersion,
  type Version,
} from './api/client'
import { useRefresh, useWorkspace } from './queries'
import { Badge, CoverageSummary, Dialog, Empty, ErrorNotice, Loading, SolverBadge } from './ui'
import { AvailabilityFields, type RangeDraft } from './InputsPage'
import { DAY, interval, segment, timestamp, utcInput, weekStart } from './lib'

export function AssignmentTable({ version }: { version: Version }) {
  const assignments = version.result.assignments
  if (assignments === null)
    return <Empty>No feasible assignments returned. Solver status: {version.result.status}.</Empty>
  return (
    <div className="table-wrap">
      <table>
        <caption className="sr-only">Assignments from version {version.number} snapshot</caption>
        <thead>
          <tr>
            <th>Shift</th>
            <th>UTC interval</th>
            <th>Skills</th>
            <th>Assigned workers</th>
            <th>Staffing</th>
          </tr>
        </thead>
        <tbody>
          {version.problem.shifts.map((shift) => {
            const staff = assignments.filter((a) => a.shift_id === shift.id)
            const shortage =
              version.result.shortages?.find((s) => s.shift_id === shift.id)?.uncovered_positions ??
              0
            return (
              <tr key={shift.id}>
                <th scope="row">{shift.id}</th>
                <td>
                  {timestamp(shift.start)} — {timestamp(shift.end)}
                </td>
                <td>{shift.required_skills.join(', ') || 'None required'}</td>
                <td>{staff.map((a) => a.worker_id).join(', ') || 'Unassigned'}</td>
                <td>
                  {staff.length}/{shift.required_workers}
                  {shortage > 0 && <p className="shortage">{shortage} unfilled</p>}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
      {!version.problem.shifts.length && <Empty>No shifts in this snapshot.</Empty>}
    </div>
  )
}

function DutyBlock({ shift, day, shortage = 0 }: { shift: Shift; day: number; shortage?: number }) {
  const part = segment(shift, day)
  if (!part) return null
  return (
    <div className={`shift-block ${shortage ? 'short' : ''}`}>
      {part.before && <span className="continuation">Continues from previous day</span>}
      <strong>{part.label}</strong>
      <span className="shift-name">{shift.id}</span>
      <span className="block-skills">
        {shift.required_skills.join(', ') || 'No required skills'}
      </span>
      {shortage > 0 && (
        <span className="shortage">
          {shortage} unfilled / {shift.required_workers} required
        </span>
      )}
      {part.after && <span className="continuation">Continues next day</span>}
    </div>
  )
}

export function WeekSchedule({ version }: { version: Version }) {
  const first = version.problem.shifts.map((s) => s.start).sort()[0] ?? new Date().toISOString()
  const [week, setWeek] = useState(() => weekStart(first))
  const days = Array.from({ length: 7 }, (_, i) => week + i * DAY)
  const shifts = version.problem.shifts
    .filter((s) => Date.parse(s.start) < week + 7 * DAY && Date.parse(s.end) > week)
    .sort((a, b) => a.start.localeCompare(b.start) || a.id.localeCompare(b.id))
  const shortages = new Map(
    version.result.shortages?.map((s) => [s.shift_id, s.uncovered_positions]),
  )
  const unfilled = shifts.filter((s) => shortages.has(s.id))
  if (version.result.assignments === null) return <Empty>No feasible schedule to display.</Empty>
  return (
    <>
      <div className="section-heading calendar-toolbar">
        <div className="row-actions">
          <button
            className="icon-button"
            aria-label="Previous week"
            onClick={() => setWeek(week - 7 * DAY)}
          >
            <ChevronLeft size={18} />
          </button>
          <strong>
            {new Intl.DateTimeFormat('en-GB', {
              timeZone: 'UTC',
              day: 'numeric',
              month: 'long',
              year: 'numeric',
            }).format(week)}{' '}
            —{' '}
            {new Intl.DateTimeFormat('en-GB', {
              timeZone: 'UTC',
              day: 'numeric',
              month: 'short',
            }).format(week + 6 * DAY)}
          </strong>
          <button
            className="icon-button"
            aria-label="Next week"
            onClick={() => setWeek(week + 7 * DAY)}
          >
            <ChevronRight size={18} />
          </button>
        </div>
        <span className="metadata">UTC · worker rows · {shifts.length} shifts this week</span>
      </div>
      {!shifts.length ? (
        <Empty>No shifts overlap this week.</Empty>
      ) : (
        <div
          className="table-wrap calendar-scroll"
          role="region"
          aria-label="Weekly schedule"
          tabIndex={0}
        >
          <table className="weekly">
            <caption className="sr-only">
              Weekly schedule, UTC. Continuing shifts are labelled across days.
            </caption>
            <thead>
              <tr>
                <th>Worker / skills</th>
                {days.map((day) => (
                  <th
                    key={day}
                    className={
                      new Date(day).getUTCDay() === 0 || new Date(day).getUTCDay() === 6
                        ? 'weekend'
                        : ''
                    }
                  >
                    <span>
                      {new Intl.DateTimeFormat('en-GB', {
                        timeZone: 'UTC',
                        weekday: 'short',
                      }).format(day)}
                    </span>
                    <strong>{new Date(day).getUTCDate()}</strong>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {version.problem.workers.map((worker) => {
                const duties = new Set(
                  version.result
                    .assignments!.filter((a) => a.worker_id === worker.id)
                    .map((a) => a.shift_id),
                )
                const assigned = shifts.filter((s) => duties.has(s.id))
                return (
                  <tr key={worker.id}>
                    <th scope="row">
                      <span className="worker-label">{worker.id}</span>
                      <p className="metadata">{worker.skills.join(', ') || 'No recorded skills'}</p>
                    </th>
                    {days.map((day) => (
                      <td
                        key={day}
                        className={
                          new Date(day).getUTCDay() === 0 || new Date(day).getUTCDay() === 6
                            ? 'weekend'
                            : ''
                        }
                      >
                        {assigned.some((s) => segment(s, day)) ? (
                          assigned.map((shift) => (
                            <DutyBlock key={shift.id} shift={shift} day={day} />
                          ))
                        ) : (
                          <span className="off-duty" aria-label="No assignment">
                            —
                          </span>
                        )}
                      </td>
                    ))}
                  </tr>
                )
              })}
              {unfilled.length > 0 && (
                <tr className="unfilled-row">
                  <th scope="row">
                    Unfilled positions<p className="metadata">Staffing still required</p>
                  </th>
                  {days.map((day) => (
                    <td key={day}>
                      {unfilled.map((shift) => (
                        <DutyBlock
                          key={shift.id}
                          shift={shift}
                          day={day}
                          shortage={shortages.get(shift.id)}
                        />
                      ))}
                    </td>
                  ))}
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}

export function RecoveryReview({ version, source }: { version: RecoveryVersion; source: Version }) {
  const [showRetained, setShowRetained] = useState(false)
  const { changes } = version.result
  const key = (a: Assignment) => JSON.stringify([a.worker_id, a.shift_id])
  const direct = new Set(changes.directly_lost.map(key))
  const rows = [
    ...changes.removed.map((a) => ({
      a,
      status: 'Removed',
      problem: source.problem,
      reason: direct.has(key(a)) ? 'Direct disruption loss' : 'Other displaced original assignment',
    })),
    ...changes.added.map((a) => ({
      a,
      status: 'Added',
      problem: version.problem,
      reason: 'New assignment',
    })),
    ...(showRetained
      ? changes.retained.map((a) => ({
          a,
          status: 'Retained',
          problem: source.problem,
          reason: 'Original assignment preserved',
        }))
      : []),
  ]
  const changedShifts = [...new Set([...changes.removed, ...changes.added].map((a) => a.shift_id))]
  const retained = new Set(changes.retained.map(key))
  return (
    <section className="panel recovery-panel">
      <div className="section-heading">
        <h2>Recovery comparison</h2>
        <span>Source version {source.number} · immutable snapshot</span>
      </div>
      <div className="panel-body">
        <div className="form-grid">
          <div>
            <h3>Before · version {source.number}</h3>
            <CoverageSummary coverage={version.result.original_coverage} />
          </div>
          <div>
            <h3>After · version {version.number}</h3>
            <CoverageSummary coverage={version.result.coverage} />
          </div>
        </div>
        <p className="muted">
          Coverage is prioritised before retaining assignments. Some disruptions leave shortages.
        </p>
      </div>
      <div className="comparison-metrics">
        {[
          ['Retained', changes.retained.length],
          ['Removed', changes.removed.length],
          ['Added', changes.added.length],
          ['Direct losses', changes.directly_lost.length],
          ['Other displaced', changes.displaced.length],
        ].map(([label, count]) => (
          <div key={label}>
            {label}
            <strong>{count}</strong>
          </div>
        ))}
        <div>
          Retention<strong>{(changes.retention_fraction * 100).toFixed(0)}%</strong>
        </div>
      </div>
      <div className="panel-body">
        <p>
          <strong>Affected workers:</strong> {changes.affected_workers.join(', ') || 'None'}
        </p>
        <p>
          <Badge tone={version.result.coverage_proven_optimal ? 'green' : 'amber'}>
            Coverage{' '}
            {version.result.coverage_proven_optimal ? 'proven optimal' : 'optimality unproven'}
          </Badge>{' '}
          <Badge tone={version.result.retention_proven_optimal ? 'green' : 'amber'}>
            Retention{' '}
            {version.result.retention_proven_optimal
              ? 'proven at returned coverage'
              : 'optimality unproven'}
          </Badge>
        </p>
        <p className="muted">
          Elapsed recovery: {version.result.duration_seconds.toFixed(3)} s · budget{' '}
          {version.result.time_limit_seconds} s. Coverage stage:{' '}
          {version.result.coverage_stage.status ?? 'not run'}; retention stage:{' '}
          {version.result.retention_stage.status ?? 'not run'}.
        </p>
        <label className="check-label">
          <input
            type="checkbox"
            checked={showRetained}
            onChange={(e) => setShowRetained(e.target.checked)}
          />
          Include retained assignments
        </label>
      </div>
      {changedShifts.length > 0 && (
        <div className="table-wrap change-overview">
          <table>
            <caption className="sr-only">Before and after by shift</caption>
            <thead>
              <tr>
                <th>Affected shift · UTC</th>
                <th>Before · version {source.number}</th>
                <th>After · version {version.number}</th>
              </tr>
            </thead>
            <tbody>
              {changedShifts.map((id) => {
                const shift =
                  source.problem.shifts.find((s) => s.id === id) ??
                  version.problem.shifts.find((s) => s.id === id)!
                return (
                  <tr key={id}>
                    <th scope="row">
                      {id}
                      <p className="metadata">
                        {timestamp(shift.start)} — {timestamp(shift.end)}
                      </p>
                    </th>
                    {[source, version].map((snapshot, index) => (
                      <td key={index}>
                        {snapshot.result.assignments
                          ?.filter((a) => a.shift_id === id)
                          .map((a) => (
                            <div
                              key={a.worker_id}
                              className={`assignment-change ${retained.has(key(a)) ? 'retained' : index === 0 ? 'removed' : 'added'}`}
                            >
                              <span aria-hidden="true">
                                {retained.has(key(a)) ? '=' : index === 0 ? '−' : '+'}
                              </span>
                              <strong>{a.worker_id}</strong>
                              <small>
                                {retained.has(key(a))
                                  ? 'Retained'
                                  : index === 0
                                    ? 'Removed'
                                    : 'Added'}
                              </small>
                            </div>
                          ))}
                        <p className="metadata">
                          {snapshot.result.assignments?.filter((a) => a.shift_id === id).length ??
                            0}{' '}
                          / {shift.required_workers} filled
                        </p>
                      </td>
                    ))}
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
      <details className="change-details" open={showRetained}>
        <summary>Detailed assignment changes</summary>
        {rows.length ? (
          <div className="table-wrap">
            <table>
              <caption className="sr-only">Assignment changes</caption>
              <thead>
                <tr>
                  <th>Change</th>
                  <th>Worker</th>
                  <th>Shift</th>
                  <th>UTC interval</th>
                  <th>Reason</th>
                </tr>
              </thead>
              <tbody>
                {rows.map(({ a, status, problem, reason }) => {
                  const shift = problem.shifts.find((s) => s.id === a.shift_id)
                  return (
                    <tr
                      key={status + key(a)}
                      className={
                        status === 'Added'
                          ? 'change-added'
                          : status === 'Removed'
                            ? 'change-removed'
                            : ''
                      }
                    >
                      <td>
                        <Badge
                          tone={
                            status === 'Added' ? 'green' : status === 'Removed' ? 'red' : 'slate'
                          }
                        >
                          {status}
                        </Badge>
                      </td>
                      <th scope="row">{a.worker_id}</th>
                      <td>{a.shift_id}</td>
                      <td>
                        {shift
                          ? `${timestamp(shift.start)} — ${timestamp(shift.end)}`
                          : 'Unknown shift'}
                      </td>
                      <td>{reason}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty>No changed assignments.</Empty>
        )}
      </details>
      <details className="panel-body">
        <summary>Original assignments · source version {source.number}</summary>
        <AssignmentTable version={source} />
      </details>
    </section>
  )
}

export function ApprovalDialog({ version, close }: { version: Version; close: () => void }) {
  const refresh = useRefresh()
  const approve = useMutation({
    mutationFn: () => api.approve(version),
    onSuccess: async () => {
      await refresh()
      close()
    },
  })
  return (
    <Dialog
      title={`Approve schedule version ${version.number}`}
      onClose={close}
      busy={approve.isPending}
    >
      <p>
        Review the proposal before confirming. Approval makes this version active and preserves the
        previous version in history.
      </p>
      {version.result.coverage && <CoverageSummary coverage={version.result.coverage} />}
      <p>
        <SolverBadge status={version.result.status} />
      </p>
      <ErrorNotice
        error={approve.error}
        onRefresh={() => {
          close()
          void refresh()
        }}
      />
      <div className="dialog-actions">
        <button className="button secondary" disabled={approve.isPending} onClick={close}>
          Cancel
        </button>
        <button
          className="button primary"
          disabled={approve.isPending || approve.error !== null}
          onClick={() => approve.mutate()}
        >
          {approve.isPending ? 'Approving…' : 'Confirm approval'}
        </button>
      </div>
    </Dialog>
  )
}

function GenerateDialog({
  period,
  close,
  created,
}: {
  period: Period
  close: () => void
  created: (version: Version) => void
}) {
  const [seconds, setSeconds] = useState('10'),
    refresh = useRefresh()
  const generate = useMutation({
    mutationFn: () => api.generate(period, Number(seconds)),
    onSuccess: async () => {
      await refresh()
    },
  })
  return (
    <Dialog title="Generate initial schedule" onClose={close} busy={generate.isPending}>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (!generate.isPending)
            generate.mutate(undefined, {
              onSuccess: (version) => {
                close()
                created(version)
              },
            })
        }}
      >
        <p>
          Generate a proposal from editable input revision {period.input_revision}. The approved
          schedule remains unchanged.
        </p>
        <label>
          Solve budget (seconds)
          <input
            type="number"
            min="0"
            max="60"
            step="0.1"
            required
            value={seconds}
            onChange={(e) => setSeconds(e.target.value)}
          />
        </label>
        <p className="muted">Default backend maximum: 30 s. Zero may return no solution.</p>
        <ErrorNotice
          error={generate.error}
          onRefresh={() => {
            close()
            void refresh()
          }}
        />
        {generate.isPending && <p role="status">Optimising coverage…</p>}
        <div className="dialog-actions">
          <button
            type="button"
            className="button secondary"
            disabled={generate.isPending}
            onClick={close}
          >
            Cancel
          </button>
          <button className="button primary" disabled={generate.isPending}>
            {generate.isPending ? 'Solving…' : 'Generate proposal'}
          </button>
        </div>
      </form>
    </Dialog>
  )
}

type DisruptionDraft = {
  worker: string
  mode: 'complete' | 'partial' | 'reduced'
  start: string
  end: string
  ranges: RangeDraft[]
}
function DisruptionDialog({
  period,
  source,
  close,
  created,
}: {
  period: Period
  source: Version
  close: () => void
  created: (version: Version) => void
}) {
  const refresh = useRefresh()
  const first = [...source.problem.shifts].sort((a, b) => a.start.localeCompare(b.start))[0]
  const draft = (worker = source.problem.workers[0]?.id ?? ''): DisruptionDraft => ({
    worker,
    mode: 'partial',
    start: utcInput(first.start),
    end: utcInput(first.end),
    ranges:
      source.problem.workers
        .find((w) => w.id === worker)
        ?.availability.map((r) => ({ start: utcInput(r.start), end: utcInput(r.end) })) ?? [],
  })
  const [rows, setRows] = useState<DisruptionDraft[]>(() => [draft()])
  const [seconds, setSeconds] = useState('10'),
    [error, setError] = useState<Error | null>(null),
    [stage, setStage] = useState('')
  const recover = useMutation({
    mutationFn: async (disruption: Disruption) => {
      setStage('Saving disruption…')
      const saved = await api.disruption(source, period, disruption)
      setStage('Disruption saved. Optimising recovery…')
      return api.recover(saved, period.input_revision, Number(seconds))
    },
    onSuccess: async () => {
      await refresh()
    },
    onError: async () => {
      await refresh()
    },
  })
  function submit(e: FormEvent) {
    e.preventDefault()
    if (recover.isPending) return
    try {
      const disruption: Disruption = { absences: [], availability_reductions: [] }
      const reduced = new Set<string>()
      for (const row of rows) {
        if (!row.worker) throw new Error('Choose a worker for each disruption.')
        if (row.mode === 'reduced') {
          if (reduced.has(row.worker))
            throw new Error('Use one remaining-availability definition per worker.')
          reduced.add(row.worker)
          disruption.availability_reductions.push({
            worker_id: row.worker,
            availability: row.ranges.map((r) => interval(r.start, r.end)),
          })
        } else {
          const range =
            row.mode === 'complete'
              ? {
                  start: source.problem.shifts.map((s) => s.start).sort()[0],
                  end: source.problem.shifts
                    .map((s) => s.end)
                    .sort()
                    .at(-1)!,
                }
              : interval(row.start, row.end)
          disruption.absences.push({ worker_id: row.worker, ...range })
        }
      }
      if (!rows.length) throw new Error('Add at least one absence or availability reduction.')
      setError(null)
      recover.mutate(disruption, {
        onSuccess: (version) => {
          close()
          created(version)
        },
      })
    } catch (e) {
      setError(e instanceof Error ? e : new Error('Invalid disruption.'))
    }
  }
  const update = (index: number, values: Partial<DisruptionDraft>) =>
    setRows(rows.map((row, i) => (i === index ? { ...row, ...values } : row)))
  return (
    <Dialog title="Report absence or reduced availability" onClose={close} busy={recover.isPending}>
      <form onSubmit={submit}>
        <p className="muted">
          Uses approved version {source.number}. Complete absence covers its entire shift horizon.
          All times UTC.
        </p>
        <ErrorNotice
          error={error ?? recover.error}
          onRefresh={() => {
            close()
            void refresh()
          }}
        />
        {rows.map((row, i) => (
          <fieldset key={i} disabled={recover.isPending}>
            <legend>Disruption {i + 1}</legend>
            <label>
              Affected worker {i + 1}
              <select
                autoFocus={i === 0}
                value={row.worker}
                onChange={(e) =>
                  update(i, { worker: e.target.value, ranges: draft(e.target.value).ranges })
                }
              >
                {source.problem.workers.map((w) => (
                  <option key={w.id}>{w.id}</option>
                ))}
              </select>
            </label>
            <label>
              Disruption type {i + 1}
              <select
                value={row.mode}
                onChange={(e) => update(i, { mode: e.target.value as DisruptionDraft['mode'] })}
              >
                <option value="partial">Partial absence</option>
                <option value="complete">Complete absence</option>
                <option value="reduced">Reduced availability</option>
              </select>
            </label>
            {row.mode === 'partial' && (
              <div className="form-grid">
                <label>
                  Absence {i + 1} start (UTC)
                  <input
                    type="datetime-local"
                    step="60"
                    required
                    value={row.start}
                    onChange={(e) => update(i, { start: e.target.value })}
                  />
                </label>
                <label>
                  Absence {i + 1} end (UTC)
                  <input
                    type="datetime-local"
                    step="60"
                    required
                    value={row.end}
                    onChange={(e) => update(i, { end: e.target.value })}
                  />
                </label>
              </div>
            )}
            {row.mode === 'reduced' && (
              <>
                <p className="muted">
                  Remaining windows must fit inside the worker’s original availability. An empty
                  list makes the worker unavailable.
                </p>
                <AvailabilityFields
                  prefix="Remaining"
                  ranges={row.ranges}
                  change={(ranges) => update(i, { ranges })}
                />
              </>
            )}
            <button
              type="button"
              className="text-button danger"
              onClick={() => setRows(rows.filter((_, index) => index !== i))}
            >
              Remove disruption {i + 1}
            </button>
          </fieldset>
        ))}
        <button
          type="button"
          className="button secondary"
          disabled={recover.isPending}
          onClick={() => setRows([...rows, draft()])}
        >
          Add another disruption
        </button>
        <label className="budget-label">
          Recovery budget (seconds)
          <input
            type="number"
            required
            min="0"
            max="60"
            step="0.1"
            value={seconds}
            onChange={(e) => setSeconds(e.target.value)}
          />
        </label>
        {recover.isPending && <p role="status">{stage}</p>}
        <div className="dialog-actions">
          <button
            type="button"
            className="button secondary"
            disabled={recover.isPending}
            onClick={close}
          >
            Cancel
          </button>
          <button className="button primary" disabled={recover.isPending}>
            {recover.isPending ? 'Recovering…' : 'Generate recovery proposal'}
          </button>
        </div>
      </form>
    </Dialog>
  )
}

export function SchedulePage() {
  const { periodId = '' } = useParams(),
    [params, setParams] = useSearchParams()
  const workspace = useWorkspace(periodId),
    refresh = useRefresh()
  const selectedId = params.get('version')
  const selected = useQuery({
    queryKey: ['version', selectedId],
    queryFn: () => api.version(selectedId!),
    enabled: Boolean(selectedId),
  })
  const version = selectedId ? selected.data : workspace.active.data
  const source = useQuery({
    queryKey: ['version', version?.source_version_id],
    queryFn: () => api.version(version!.source_version_id!),
    enabled: version?.kind === 'recovery' && Boolean(version.source_version_id),
  })
  const [generate, setGenerate] = useState<Period | null>(null),
    [approving, setApproving] = useState<Version | null>(null)
  const [disrupting, setDisrupting] = useState<{ period: Period; source: Version } | null>(null)
  const [view, setView] = useState<'week' | 'table'>('week')
  const created = (v: Version) => setParams({ version: v.id })
  if (
    workspace.period.isPending ||
    workspace.active.isPending ||
    workspace.history.isPending ||
    (selectedId && selected.isPending)
  )
    return <Loading />
  const error =
    workspace.period.error ?? workspace.active.error ?? workspace.history.error ?? selected.error
  if (error || !workspace.period.data)
    return <ErrorNotice error={error} onRefresh={() => void refresh()} />
  const period = workspace.period.data,
    active = workspace.active.data
  if (version && version.period_id !== periodId)
    return (
      <Empty>
        This version belongs to another planning period.{' '}
        <Link to={`/periods/${periodId}/schedule`}>Open this period’s active schedule</Link>.
      </Empty>
    )
  const stale =
    version &&
    (version.input_revision !== period.input_revision ||
      version.base_approval_revision !== period.approval_revision)
  return (
    <>
      <header className="page-heading">
        <div>
          <p className="eyebrow">Review proposals before approval</p>
          <h1>Schedule</h1>
        </div>
        <div className="row-actions">
          <button
            className="button secondary"
            disabled={
              !active ||
              !active.problem.workers.length ||
              !active.problem.shifts.length ||
              active.input_revision !== period.input_revision
            }
            onClick={() => active && setDisrupting({ source: active, period })}
          >
            <UserMinus size={17} />
            Report absence
          </button>
          <button className="button primary" onClick={() => setGenerate(period)}>
            <Play size={17} />
            Generate schedule
          </button>
        </div>
      </header>
      <section className="panel version-panel">
        <div className="section-heading">
          <label className="version-select">
            Viewing
            <select
              aria-label="Viewing schedule version"
              value={selectedId ?? ''}
              onChange={(e) => setParams(e.target.value ? { version: e.target.value } : {})}
            >
              <option value="">Current approved schedule</option>
              {workspace.history.data?.map((v) => (
                <option key={v.id} value={v.id}>
                  Version {v.number} · {v.kind} · {v.approval_status}
                </option>
              ))}
            </select>
          </label>
          <Link to={`/periods/${periodId}/history`}>All history</Link>
        </div>
        {version ? (
          <>
            <div className="panel-body version-summary">
              <div className="row-actions">
                <h2>Version {version.number}</h2>
                <Badge tone={version.active ? 'green' : 'slate'}>
                  {version.active
                    ? 'Active approved schedule'
                    : version.approval_status === 'historical'
                      ? 'Historical approved schedule'
                      : 'Unapproved proposal'}
                </Badge>
                <SolverBadge status={version.result.status} />
              </div>
              <details className="version-audit">
                <summary>Version details</summary>
                <p className="version-id">{version.id}</p>
                <p className="muted">
                  Created {timestamp(version.created_at)} · snapshot input revision{' '}
                  {version.input_revision}
                </p>
              </details>
              {version.result.coverage && <CoverageSummary coverage={version.result.coverage} />}
              {version.kind === 'initial' && (
                <p className="muted">
                  Coverage{' '}
                  {version.result.status === 'optimal' ? 'proven optimal' : 'optimality unproven'} ·
                  solve call {version.result.solve_duration_seconds.toFixed(3)} s · budget{' '}
                  {version.result.time_limit_seconds} s
                </p>
              )}
              {version.approval_status === 'proposal' && (
                <div className="row-actions">
                  <button
                    className="button primary"
                    disabled={Boolean(stale) || version.result.assignments === null}
                    onClick={() => setApproving(version)}
                  >
                    <ShieldCheck size={17} />
                    Review approval
                  </button>
                  {stale && (
                    <span className="shortage">
                      Stale proposal · refresh and generate a new proposal.
                    </span>
                  )}
                </div>
              )}
            </div>
          </>
        ) : (
          <Empty>
            No approved schedule yet. Generate a proposal using the editable workers and shifts,
            then review it for approval.
          </Empty>
        )}
      </section>
      {active && active.input_revision !== period.input_revision && (
        <p className="notice">
          Editable inputs changed. Generate and approve an initial schedule before reporting
          disruptions against it.
        </p>
      )}
      {version?.kind === 'recovery' &&
        (source.isPending ? (
          <Loading label="Loading immutable source schedule…" />
        ) : source.isError ? (
          <ErrorNotice error={source.error} onRefresh={() => void refresh()} />
        ) : source.data ? (
          <RecoveryReview key={version.id} version={version} source={source.data} />
        ) : null)}
      {version && (
        <section className="panel">
          {version.result.assignments === null ? (
            <Empty>
              The solver returned no feasible schedule. This is not an empty successful schedule and
              cannot be approved.
            </Empty>
          ) : (
            <>
              <div className="section-heading">
                <span>Assignments · version snapshot</span>
                <div className="tabs">
                  <button
                    className="button secondary"
                    aria-pressed={view === 'week'}
                    onClick={() => setView('week')}
                  >
                    Week view
                  </button>
                  <button
                    className="button secondary"
                    aria-pressed={view === 'table'}
                    onClick={() => setView('table')}
                  >
                    Assignment table
                  </button>
                </div>
              </div>
              {view === 'week' ? (
                <WeekSchedule key={version.id} version={version} />
              ) : (
                <AssignmentTable version={version} />
              )}
            </>
          )}
        </section>
      )}
      {generate && (
        <GenerateDialog period={generate} close={() => setGenerate(null)} created={created} />
      )}
      {approving && <ApprovalDialog version={approving} close={() => setApproving(null)} />}
      {disrupting && (
        <DisruptionDialog
          period={disrupting.period}
          source={disrupting.source}
          close={() => setDisrupting(null)}
          created={created}
        />
      )}
    </>
  )
}

export function HistoryPage() {
  const { periodId = '' } = useParams(),
    { history } = useWorkspace(periodId),
    refresh = useRefresh()
  if (history.isPending) return <Loading />
  if (history.isError) return <ErrorNotice error={history.error} onRefresh={() => void refresh()} />
  return (
    <>
      <header className="page-heading">
        <div>
          <p className="eyebrow">Immutable version snapshots</p>
          <h1>Schedule history</h1>
        </div>
      </header>
      <section className="panel">
        {history.data.length ? (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Version / identifier</th>
                  <th>Kind / approval</th>
                  <th>Source</th>
                  <th>Coverage / solver</th>
                  <th>Created / approved · UTC</th>
                </tr>
              </thead>
              <tbody>
                {[...history.data].reverse().map((v) => (
                  <tr key={v.id}>
                    <th scope="row">
                      <Link to={`/periods/${periodId}/schedule?version=${v.id}`}>
                        Version {v.number}
                      </Link>
                      <p className="version-id">{v.id}</p>
                    </th>
                    <td>
                      {v.kind}
                      {v.kind === 'recovery' && (
                        <p className="metadata">
                          {v.result.changes.retained.length} retained ·{' '}
                          {v.result.changes.removed.length} removed ·{' '}
                          {v.result.changes.added.length} added
                        </p>
                      )}
                      <p>
                        <Badge
                          tone={
                            v.active ? 'green' : v.approval_status === 'proposal' ? 'blue' : 'slate'
                          }
                        >
                          {v.approval_status}
                        </Badge>
                      </p>
                    </td>
                    <td>
                      {v.source_version_id ? (
                        <Link to={`/periods/${periodId}/schedule?version=${v.source_version_id}`}>
                          Version{' '}
                          {history.data.find((s) => s.id === v.source_version_id)?.number ??
                            v.source_version_id.slice(0, 8)}
                        </Link>
                      ) : (
                        'Initial generation'
                      )}
                    </td>
                    <td>
                      {v.result.coverage
                        ? `${v.result.coverage.filled_positions}/${v.result.coverage.required_positions} filled; ${v.result.coverage.uncovered_positions} unfilled`
                        : 'No feasible schedule'}
                      <p>
                        <SolverBadge status={v.result.status} />
                      </p>
                    </td>
                    <td>
                      {timestamp(v.created_at)}
                      <p className="metadata">{timestamp(v.approved_at)}</p>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty>No versions yet. Generate a schedule to create the first proposal.</Empty>
        )}
      </section>
    </>
  )
}
