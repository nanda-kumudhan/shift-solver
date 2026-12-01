import { useEffect, useRef, type ReactNode } from 'react'
import { AlertTriangle, X } from 'lucide-react'
import { ApiError, type Coverage } from './api/client'

export function ErrorNotice({ error, onRefresh }: { error: unknown; onRefresh?: () => void }) {
  if (!error) return null
  const message = error instanceof Error ? error.message : 'The request could not be completed.'
  return (
    <div role="alert" className="notice error">
      <AlertTriangle size={18} aria-hidden="true" />
      <div>
        <strong>{message}</strong>
        {error instanceof ApiError && (
          <>
            <p className="metadata">Code: {error.code}</p>
            {error.status === 409 && (
              <p>
                Your changes were not applied. Reload the current state and review before trying
                again.
              </p>
            )}
            {(error.status === 0 || error.status >= 500) && (
              <p>The outcome may be uncertain. Refresh before submitting again.</p>
            )}
            {error.details?.map((detail, i) => (
              <p key={i}>
                {detail.location.join(' / ')}: {detail.message}
              </p>
            ))}
          </>
        )}
        {onRefresh && (
          <button className="button secondary" onClick={onRefresh}>
            Refresh current state
          </button>
        )}
      </div>
    </div>
  )
}
export function Loading({ label = 'Loading…' }: { label?: string }) {
  return (
    <p role="status" className="empty">
      {label}
    </p>
  )
}
export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>
}
export function Badge({
  children,
  tone = 'slate',
}: {
  children: ReactNode
  tone?: 'slate' | 'green' | 'amber' | 'red' | 'blue'
}) {
  return <span className={`badge ${tone}`}>{children}</span>
}
export function SolverBadge({ status }: { status: string }) {
  return (
    <Badge
      tone={
        status === 'optimal'
          ? 'green'
          : status === 'feasible'
            ? 'blue'
            : status === 'unknown'
              ? 'amber'
              : 'red'
      }
    >
      {status === 'optimal'
        ? 'Optimal'
        : status === 'feasible'
          ? 'Feasible · not proven optimal'
          : status === 'unknown'
            ? 'Unknown · no solution returned'
            : status}
    </Badge>
  )
}
export function CoverageSummary({ coverage }: { coverage: Coverage }) {
  return (
    <div className="coverage">
      <strong>
        {coverage.filled_positions} / {coverage.required_positions} positions filled
      </strong>
      <Badge tone={coverage.uncovered_positions ? 'amber' : 'green'}>
        {coverage.uncovered_positions} unfilled
      </Badge>
    </div>
  )
}
export function Dialog({
  title,
  children,
  onClose,
  busy = false,
}: {
  title: string
  children: ReactNode
  onClose: () => void
  busy?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    // React's autoFocus runs before showModal(), while the input is still hidden.
    dialog.querySelector<HTMLElement>('input, select, textarea')?.focus()
    return () => dialog.close()
  }, [])
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault()
        if (!busy) onClose()
      }}
    >
      <div className="dialog-heading">
        <h2>{title}</h2>
        <button
          type="button"
          className="icon-button"
          aria-label="Close dialog"
          disabled={busy}
          onClick={onClose}
        >
          <X size={20} />
        </button>
      </div>
      {children}
    </dialog>
  )
}
