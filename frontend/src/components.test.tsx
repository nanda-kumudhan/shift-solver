import { QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, expect, it, vi } from 'vitest'
import type { ReactNode } from 'react'
import { api, ApiError } from './api/client'
import { makeQueryClient } from './queries'
import { period, initial, source, recovered, problem } from './test/fixtures'
import { AppRoutes } from './App'
import { WorkerEditor, ShiftEditor } from './InputsPage'
import { ApprovalDialog, AssignmentTable, RecoveryReview, WeekSchedule } from './SchedulePage'
import { CoverageSummary, Empty, Loading, SolverBadge } from './ui'

function show(children: ReactNode, path = '/') {
  return render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter initialEntries={[path]}>{children}</MemoryRouter>
    </QueryClientProvider>,
  )
}
beforeEach(() => {
  vi.spyOn(api, 'health').mockResolvedValue({ status: 'ok' })
  vi.spyOn(api, 'ready').mockResolvedValue({ status: 'ready' })
  vi.spyOn(api, 'periods').mockResolvedValue([period])
  vi.spyOn(api, 'period').mockResolvedValue(period)
  vi.spyOn(api, 'active').mockResolvedValue(null)
  vi.spyOn(api, 'history').mockResolvedValue([])
})
it('renders loading, empty, shortage and unproven statuses accurately', () => {
  show(
    <>
      <Loading />
      <Empty>No workers</Empty>
      <CoverageSummary
        coverage={{ required_positions: 3, filled_positions: 1, uncovered_positions: 2 }}
      />
      <SolverBadge status="feasible" />
    </>,
  )
  expect(screen.getByRole('status')).toBeInTheDocument()
  expect(screen.getByText('No workers')).toBeInTheDocument()
  expect(screen.getByText('2 unfilled')).toBeInTheDocument()
  expect(screen.getByText('Feasible · not proven optimal')).toBeInTheDocument()
})
it('selects a period and navigates to editable workers', async () => {
  const user = userEvent.setup()
  show(<AppRoutes />)
  expect(screen.getByRole('heading', { name: 'Choose a planning period' })).toBeInTheDocument()
  await screen.findByRole('option', { name: period.name })
  await user.selectOptions(screen.getByLabelText('Planning period'), period.id)
  expect(await screen.findByRole('heading', { name: period.name })).toBeInTheDocument()
  await user.click(screen.getByRole('link', { name: 'Workers' }))
  expect(await screen.findByRole('heading', { name: /^Workers$/ })).toBeInTheDocument()
  expect(screen.getByText('worker-a')).toBeInTheDocument()
})
it('validates worker drafts before saving', async () => {
  const update = vi.spyOn(api, 'update')
  show(<WorkerEditor period={period} close={() => undefined} />)
  await userEvent.type(screen.getByLabelText('Worker identifier'), 'worker-a')
  fireEvent.submit(screen.getByRole('button', { name: 'Save worker' }).closest('form')!)
  expect(await screen.findByRole('alert')).toHaveTextContent('already in use')
  expect(update).not.toHaveBeenCalled()
})
it('validates invalid shift intervals', async () => {
  const update = vi.spyOn(api, 'update')
  show(<ShiftEditor period={period} close={() => undefined} />)
  await userEvent.type(screen.getByLabelText('Shift identifier'), 'new')
  fireEvent.change(screen.getByLabelText('End (UTC)'), { target: { value: '2026-12-07T08:00' } })
  fireEvent.submit(screen.getByRole('button', { name: 'Save shift' }).closest('form')!)
  expect(await screen.findByRole('alert')).toHaveTextContent('end must be after')
  expect(update).not.toHaveBeenCalled()
})
it('preserves edit revision and displays conflict without automatic retry', async () => {
  const update = vi
    .spyOn(api, 'update')
    .mockRejectedValue(new ApiError('revision_conflict', 'Planning revisions changed', 409))
  show(<WorkerEditor period={period} original={problem.workers[0]} close={() => undefined} />)
  await userEvent.click(screen.getByRole('button', { name: 'Save worker' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('revision_conflict')
  expect(update).toHaveBeenCalledWith(period, expect.anything())
  expect(update).toHaveBeenCalledTimes(1)
})
it('requires confirmation and prevents duplicate approval', async () => {
  let finish!: (value: typeof initial) => void
  const approve = vi.spyOn(api, 'approve').mockImplementation(
    () =>
      new Promise((resolve) => {
        finish = resolve
      }),
  )
  const close = vi.fn()
  show(<ApprovalDialog version={initial} close={close} />)
  expect(approve).not.toHaveBeenCalled()
  await userEvent.dblClick(screen.getByRole('button', { name: 'Confirm approval' }))
  expect(approve).toHaveBeenCalledTimes(1)
  expect(screen.getByRole('button', { name: 'Approving…' })).toBeDisabled()
  finish(initial)
  await vi.waitFor(() => expect(close).toHaveBeenCalledTimes(1))
})
it('does not override stale approvals', async () => {
  vi.spyOn(api, 'approve').mockRejectedValue(new ApiError('stale_proposal', 'Source changed', 409))
  show(<ApprovalDialog version={initial} close={() => undefined} />)
  await userEvent.click(screen.getByRole('button', { name: 'Confirm approval' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('stale_proposal')
  expect(screen.getByRole('button', { name: 'Confirm approval' })).toBeDisabled()
  expect(screen.getByRole('button', { name: 'Refresh current state' })).toBeInTheDocument()
})
it('shows source snapshot and explicit assignment change labels', async () => {
  show(<RecoveryReview version={recovered} source={source} />)
  await userEvent.click(screen.getByText('Detailed assignment changes', { exact: true }))
  const changes = screen.getByRole('table', { name: 'Assignment changes' })
  expect(within(changes).getByText('Removed')).toBeInTheDocument()
  expect(within(changes).getByText('Added')).toBeInTheDocument()
  expect(screen.getByText('Direct disruption loss')).toBeInTheDocument()
  expect(screen.getByText('Retention proven at returned coverage')).toBeInTheDocument()
  await userEvent.click(screen.getByLabelText('Include retained assignments'))
  expect(screen.getByText('Original assignment preserved')).toBeInTheDocument()
  await userEvent.click(screen.getByText('Original assignments · source version 1'))
  const original = screen.getByRole('table', { name: 'Assignments from version 1 snapshot' })
  expect(within(original).getByText('worker-a')).toBeInTheDocument()
})
it('never renders unknown outcome as an empty successful schedule', () => {
  show(
    <AssignmentTable
      version={{
        ...initial,
        result: {
          ...initial.result,
          assignments: null,
          coverage: null,
          shortages: null,
          status: 'unknown',
        },
      }}
    />,
  )
  expect(screen.getByText(/No feasible assignments returned/)).toHaveTextContent('unknown')
  expect(screen.queryByRole('table')).not.toBeInTheDocument()
})
it('history exposes creation time, approval state and snapshot links', async () => {
  vi.spyOn(api, 'history').mockResolvedValue([
    { ...source, active: false, approval_status: 'historical' },
    recovered,
  ])
  show(<AppRoutes />, `/periods/${period.id}/history`)
  expect(await screen.findByText('historical', { exact: true })).toBeInTheDocument()
  expect(screen.getByText('1 retained · 1 removed · 1 added')).toBeInTheDocument()
  expect(screen.getAllByText(/1 Dec 2026/).length).toBeGreaterThan(0)
  expect(screen.getAllByRole('link', { name: 'Version 1' })[0]).toHaveAttribute(
    'href',
    `/periods/${period.id}/schedule?version=${source.id}`,
  )
})

it('uses worker rows rather than mostly empty shift rows', () => {
  show(<WeekSchedule version={initial} />)
  const calendar = screen.getByRole('table', { name: /Weekly schedule/ })
  const worker = within(calendar).getByRole('row', { name: /worker-a/ })
  expect(within(worker).getByText('morning')).toBeInTheDocument()
  expect(within(worker).queryByText('afternoon')).not.toBeInTheDocument()
  expect(within(calendar).getAllByRole('row')).toHaveLength(4)
})
it('keeps multi-worker overnight assignments visible on both UTC days', () => {
  const night = {
    ...problem.shifts[0],
    id: 'overnight',
    start: '2026-12-07T23:00:00Z',
    end: '2026-12-08T02:00:00Z',
    required_workers: 2,
  }
  show(
    <WeekSchedule
      version={{
        ...initial,
        problem: {
          ...problem,
          workers: problem.workers.map((w) => ({
            ...w,
            availability: [{ start: '2026-12-07T00:00:00Z', end: '2026-12-09T00:00:00Z' }],
          })),
          shifts: [night],
        },
        result: {
          ...initial.result,
          assignments: ['worker-a', 'worker-b'].map((worker_id) => ({
            worker_id,
            shift_id: 'overnight',
          })),
        },
      }}
    />,
  )
  expect(screen.getAllByText('23:00–24:00')).toHaveLength(2)
  expect(screen.getAllByText('00:00–02:00')).toHaveLength(2)
  expect(screen.getAllByText('Continues next day')).toHaveLength(2)
  expect(screen.getAllByText('Continues from previous day')).toHaveLength(2)
})
it('keeps uncovered shifts in a dedicated staffing row', () => {
  show(
    <WeekSchedule
      version={{
        ...initial,
        result: {
          ...initial.result,
          status: 'feasible',
          assignments: [],
          coverage: { required_positions: 2, filled_positions: 0, uncovered_positions: 2 },
          shortages: problem.shifts.map((s) => ({ shift_id: s.id, uncovered_positions: 1 })),
        },
      }}
    />,
  )
  const shortages = screen.getByRole('row', { name: /Unfilled positions/ })
  expect(within(shortages).getByText('morning')).toBeInTheDocument()
  expect(within(shortages).getByText('afternoon')).toBeInTheDocument()
  expect(within(shortages).getAllByText('1 unfilled / 1 required')).toHaveLength(2)
})
it('compares actual source and recovered workers for each changed shift', () => {
  show(<RecoveryReview version={recovered} source={source} />)
  const comparison = screen.getByRole('table', { name: 'Before and after by shift' })
  expect(
    within(comparison).getByRole('columnheader', { name: 'Before · version 1' }),
  ).toBeInTheDocument()
  expect(
    within(comparison).getByRole('columnheader', { name: 'After · version 2' }),
  ).toBeInTheDocument()
  expect(within(comparison).getByText('worker-a')).toBeInTheDocument()
  expect(within(comparison).getByText('worker-b')).toBeInTheDocument()
  expect(within(comparison).getByText('Removed')).toBeInTheDocument()
  expect(within(comparison).getByText('Added')).toBeInTheDocument()
})

it('navigates weeks without truncating or carrying assignments into an empty week', async () => {
  show(<WeekSchedule version={initial} />)
  await userEvent.click(screen.getByRole('button', { name: 'Next week' }))
  expect(screen.getByText('No shifts overlap this week.')).toBeInTheDocument()
  expect(screen.queryByRole('table')).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Previous week' }))
  expect(screen.getByRole('table', { name: /Weekly schedule/ })).toBeInTheDocument()
})
