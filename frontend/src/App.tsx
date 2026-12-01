import { useState } from 'react'
import { QueryClientProvider, useIsMutating, useMutation, useQuery } from '@tanstack/react-query'
import {
  BrowserRouter,
  Link,
  NavLink,
  Navigate,
  Outlet,
  Route,
  Routes,
  useLocation,
  useNavigate,
  useParams,
} from 'react-router-dom'
import {
  CalendarDays,
  ClipboardList,
  History,
  LayoutDashboard,
  Plus,
  RefreshCw,
  Users,
} from 'lucide-react'
import { api } from './api/client'
import { makeQueryClient, useRefresh, useWorkspace } from './queries'
import { Badge, CoverageSummary, Dialog, Empty, ErrorNotice, Loading, SolverBadge } from './ui'
import { demoProblem } from './demo'
import { InputsPage } from './InputsPage'
import { SchedulePage, HistoryPage } from './SchedulePage'
import { timestamp } from './lib'

const client = makeQueryClient()
const navigation = [
  { path: 'overview', text: 'Overview', Icon: LayoutDashboard },
  { path: 'workers', text: 'Workers', Icon: Users },
  { path: 'shifts', text: 'Shifts', Icon: ClipboardList },
  { path: 'schedule', text: 'Schedule', Icon: CalendarDays },
  { path: 'history', text: 'History', Icon: History },
]

function CreatePeriod({ close }: { close: () => void }) {
  const [name, setName] = useState('New planning period')
  const [preset, setPreset] = useState('empty')
  const navigate = useNavigate(),
    refresh = useRefresh()
  const create = useMutation({
    mutationFn: () =>
      api.create(
        name.trim(),
        preset === 'empty'
          ? { workers: [], shifts: [] }
          : demoProblem(preset as 'chain' | 'shortage'),
      ),
    onSuccess: async (period) => {
      await refresh()
      close()
      navigate(`/periods/${period.id}/overview`)
    },
  })
  return (
    <Dialog title="Create planning period" onClose={close} busy={create.isPending}>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (!create.isPending) create.mutate()
        }}
      >
        <ErrorNotice error={create.error} />
        <label>
          Period name
          <input
            autoFocus
            required
            maxLength={200}
            pattern=".*\S.*"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label>
          Starting inputs
          <select
            value={preset}
            onChange={(e) => {
              setPreset(e.target.value)
              setName(
                e.target.value === 'empty'
                  ? 'New planning period'
                  : `Facilities · ${e.target.value === 'chain' ? 'reassignment chain' : 'qualified shortage'}`,
              )
            }}
          >
            <option value="empty">Empty period</option>
            <option value="chain">Fictional facilities · reassignment chain</option>
            <option value="shortage">Fictional facilities · qualified shortage</option>
          </select>
        </label>
        <p className="muted">
          Creates a new period. Existing periods are unchanged. Demos cover 7–11 December 2026 in
          UTC.
        </p>
        <div className="dialog-actions">
          <button
            type="button"
            className="button secondary"
            onClick={close}
            disabled={create.isPending}
          >
            Cancel
          </button>
          <button className="button primary" disabled={create.isPending || !name.trim()}>
            {create.isPending ? 'Creating…' : 'Create planning period'}
          </button>
        </div>
      </form>
    </Dialog>
  )
}

function Shell() {
  const { periodId } = useParams(),
    location = useLocation(),
    navigate = useNavigate(),
    refresh = useRefresh()
  const periods = useQuery({ queryKey: ['periods'], queryFn: api.periods })
  const ready = useQuery({
    queryKey: ['ready'],
    queryFn: async () => {
      await api.health()
      return api.ready()
    },
    refetchInterval: 30_000,
  })
  const [creating, setCreating] = useState(false)
  const busy = useIsMutating() > 0
  const page = location.pathname.split('/')[3] || 'overview'
  return (
    <div className="app-shell">
      <a className="skip-link" href="#main">
        Skip to main content
      </a>
      <aside className="sidebar">
        <Link to="/" className="brand">
          <CalendarDays size={25} />
          <span>
            ShiftSolver<small>Workforce operations</small>
          </span>
        </Link>
        <label className="period-selector">
          Planning period
          <select
            aria-label="Planning period"
            value={periodId ?? ''}
            disabled={busy || periods.isPending}
            onChange={(e) => navigate(e.target.value ? `/periods/${e.target.value}/${page}` : '/')}
          >
            <option value="">Select a period</option>
            {periods.data?.map((period) => (
              <option key={period.id} value={period.id}>
                {period.name}
              </option>
            ))}
          </select>
        </label>
        <nav aria-label="Main navigation">
          {navigation.map(({ path, text, Icon }) => (
            <NavLink
              key={path}
              to={periodId ? `/periods/${periodId}/${path}` : '/'}
              aria-disabled={!periodId && path !== 'overview'}
              tabIndex={!periodId && path !== 'overview' ? -1 : 0}
              className={({ isActive }) =>
                `nav-link ${isActive && (periodId || path === 'overview') ? 'selected' : ''}`
              }
            >
              <Icon size={19} />
              {text}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-note">
          Local demonstration
          <br />
          Fictional workforce data
        </div>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <span className="muted">Planning &amp; disruption recovery</span>
          <div className="row-actions">
            <Badge tone={ready.isError ? 'red' : ready.isPending ? 'slate' : 'green'}>
              {ready.isError ? 'API unavailable' : ready.isPending ? 'Checking API' : 'API ready'}
            </Badge>
            <button
              className="icon-button"
              aria-label="Refresh current state"
              onClick={() => void refresh()}
            >
              <RefreshCw size={18} />
            </button>
            <button className="button secondary" disabled={busy} onClick={() => setCreating(true)}>
              <Plus size={17} />
              New period
            </button>
          </div>
        </header>
        <main id="main">
          <ErrorNotice error={periods.error ?? ready.error} onRefresh={() => void refresh()} />
          {/* Navigation discards drafts captured for another page, period or version. */}
          <Outlet key={location.pathname + location.search} />
        </main>
        <footer>All schedule times are UTC · proposals require explicit approval</footer>
      </div>
      {creating && <CreatePeriod close={() => setCreating(false)} />}
    </div>
  )
}

function ChoosePeriod() {
  return (
    <>
      <header className="page-heading">
        <div>
          <p className="eyebrow">Workforce planning</p>
          <h1>Overview</h1>
        </div>
      </header>
      <section className="panel">
        <Empty>
          <h2>Choose a planning period</h2>
          <p>
            Select an existing period or use <strong>New period</strong> to create one. Start empty
            or explicitly load a fictional facilities example.
          </p>
        </Empty>
      </section>
    </>
  )
}

function Overview() {
  const { periodId = '' } = useParams(),
    { period, active, history } = useWorkspace(periodId),
    refresh = useRefresh()
  if (period.isPending || active.isPending || history.isPending) return <Loading />
  if (period.isError || active.isError || history.isError)
    return (
      <ErrorNotice
        error={period.error ?? active.error ?? history.error}
        onRefresh={() => void refresh()}
      />
    )
  const coverage = active.data?.result.coverage
  const pending = history.data.filter((v) => v.approval_status === 'proposal')
  return (
    <>
      <header className="page-heading">
        <div>
          <p className="eyebrow">Planning period · input revision {period.data.input_revision}</p>
          <h1>{period.data.name}</h1>
        </div>
        <Link className="button primary" to={`/periods/${periodId}/schedule`}>
          Open schedule
        </Link>
      </header>
      <div className="metrics">
        <div>
          <span>Required positions</span>
          <strong>{coverage?.required_positions ?? '—'}</strong>
        </div>
        <div>
          <span>Filled positions</span>
          <strong>{coverage?.filled_positions ?? '—'}</strong>
        </div>
        <div>
          <span>Unfilled positions</span>
          <strong className={coverage?.uncovered_positions ? 'amber-text' : ''}>
            {coverage?.uncovered_positions ?? '—'}
          </strong>
        </div>
        <div>
          <span>Editable workers / shifts</span>
          <strong>
            {period.data.problem.workers.length} / {period.data.problem.shifts.length}
          </strong>
        </div>
      </div>
      <section className="panel">
        <div className="section-heading">
          <h2>Approved schedule</h2>
          {active.data && <Badge tone="green">Active · v{active.data.number}</Badge>}
        </div>
        {active.data && coverage ? (
          <div className="panel-body">
            <CoverageSummary coverage={coverage} />
            <p>
              <SolverBadge status={active.data.result.status} />
            </p>
            <p className="muted">Approved {timestamp(active.data.approved_at)}</p>
            {active.data.input_revision !== period.data.input_revision && (
              <p className="notice">
                Editable inputs have changed. The approved schedule still uses its historical
                snapshot.
              </p>
            )}
          </div>
        ) : (
          <Empty>
            No approved schedule yet. Manage workers and shifts, generate a proposal, then review
            and approve it.
            <div className="row-actions">
              <Link className="button secondary" to={`/periods/${periodId}/workers`}>
                Manage workers
              </Link>
              <Link className="button primary" to={`/periods/${periodId}/schedule`}>
                Generate a schedule
              </Link>
            </div>
          </Empty>
        )}
      </section>
      <section className="panel">
        <div className="section-heading">
          <h2>Recent versions</h2>
          <span>{pending.length} unapproved proposals</span>
        </div>
        {history.data.length ? (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Version</th>
                  <th>Kind / status</th>
                  <th>Coverage</th>
                  <th>Created</th>
                </tr>
              </thead>
              <tbody>
                {history.data
                  .slice(-5)
                  .reverse()
                  .map((v) => (
                    <tr key={v.id}>
                      <th>
                        <Link to={`/periods/${periodId}/schedule?version=${v.id}`}>
                          Version {v.number}
                        </Link>
                      </th>
                      <td>
                        {v.kind} · {v.approval_status}
                      </td>
                      <td>
                        {v.result.coverage
                          ? `${v.result.coverage.filled_positions}/${v.result.coverage.required_positions}`
                          : 'No solution'}
                      </td>
                      <td>{timestamp(v.created_at)}</td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty>No schedule versions yet.</Empty>
        )}
      </section>
    </>
  )
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<Shell />}>
        <Route index element={<ChoosePeriod />} />
      </Route>
      <Route path="/periods/:periodId" element={<Shell />}>
        <Route index element={<Navigate to="overview" replace />} />
        <Route path="overview" element={<Overview />} />
        <Route path="workers" element={<InputsPage kind="workers" />} />
        <Route path="shifts" element={<InputsPage kind="shifts" />} />
        <Route path="schedule" element={<SchedulePage />} />
        <Route path="history" element={<HistoryPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
export default function App() {
  return (
    <QueryClientProvider client={client}>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </QueryClientProvider>
  )
}
