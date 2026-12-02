# ShiftSolver

A workforce scheduling application that generates schedules and repairs them after
unexpected absences. Built for a fictional facilities workforce: supervisors can
edit workers and shifts, review staffing shortages, compare recovery proposals and
explicitly approve a new schedule without losing its history.

Initial scheduling maximises coverage. Recovery first restores as much coverage as
possible, then retains as many original assignments as possible at that coverage.
It can move several qualified workers to replace one absent worker.

![Recovery proposal showing preserved coverage and a chain of assignment changes](docs/screenshots/recovery.png)

## What works

- Worker skills, multiple availability intervals and working-minute limits.
- Shift qualifications, staffing counts, overlap prevention and explicit shortages.
- CP-SAT scheduling and two-stage recovery for absences and reduced availability.
- Independent feasibility and change-metric validation; truthful solver proof flags.
- PostgreSQL snapshots, immutable schedule versions and explicit transactional approval.
- Revision checks that reject stale edits and approvals.
- Browser management, UTC schedule views, recovery comparison and historical inspection.
- File-based Python CLI and reproducible synthetic evaluation, independent of the database.

![Overview with actual staffing coverage and approved schedule history](docs/screenshots/overview.png)

[Workers](docs/screenshots/workers.png) · [Schedule](docs/screenshots/schedule.png) ·
[History](docs/screenshots/history.png) · [Browser verification](docs/ss005-verification.md)

## Architecture

```mermaid
flowchart LR
    Browser[React · TypeScript] --> Web[Nginx · same-origin /api]
    Web --> API[FastAPI · generated OpenAPI contract]
    API --> Engine[CP-SAT scheduling and recovery]
    Engine --> Validator[Independent validation]
    API --> Store[SQLAlchemy · PostgreSQL]
    Validator --> API
    Migration[Alembic one-shot migration] --> Store
```

Python 3.13, OR-Tools, Pydantic, SQLAlchemy, Alembic and Psycopg power the backend.
React 19, TypeScript, Vite, Tailwind, TanStack Query and generated OpenAPI types
power the frontend. Pytest, Vitest and Playwright cover core and real-stack workflows.
See [architecture](docs/architecture.md) and [interview notes](docs/interview.md).

## Quick start: local containers

Requires rootless Podman and a working Compose provider. Verified on Fedora 45 with
Podman 6.2.1 and Docker Compose 5.8.0. No host Python or npm dependencies are needed
to run the packaged application; `python3` creates private local settings.

```bash
python3 scripts/configure_local.py
mkdir -p .cache
(umask 077; podman system service --time=0 "unix://$PWD/.cache/podman.sock")
```

Keep that terminal open. In another terminal, from the repository:

```bash
export DOCKER_HOST="unix://$PWD/.cache/podman.sock"
podman compose up --build -d --wait
```

Open **http://127.0.0.1:8080**. API documentation is at
http://127.0.0.1:8080/api/docs; readiness is `/api/ready`.
Only the frontend is published, bound to loopback. PostgreSQL uses a named volume;
the migration service finishes before the backend starts. No demo records are
inserted automatically. `podman compose down` stops the application and retains data.
Stop the private socket with Ctrl+C after container commands have finished.

**Existing users:** do not regenerate `.env` or replace database credentials. Add
`CONTAINER_DATABASE_URL` using the existing credentials and internal host `postgres`
(see [.env.example](.env.example)). Preserve the existing Compose project name and
`postgres_data` volume. The helper refuses to overwrite `.env`. URL-encode special
characters if entering a password manually. Never use `down --volumes` on a database
you wish to keep.

[Source development, environment settings and test commands](docs/development.md)

## Five-minute demonstration

1. Choose **New period → Fictional facilities · reassignment chain**, give it a name and create
   it explicitly. Reuse the selector on later visits rather than creating it again.
2. Inspect **Workers** and **Shifts**. All date inputs and schedule times are UTC.
3. In **Schedule**, generate a proposal. The example has 50 staffing positions.
4. Review assignments, coverage and solver status. **Review approval → Confirm
   approval** makes it active; generating alone never approves it.
5. Report a partial absence on 7 December 2026, 09:00–12:00 UTC. To demonstrate the
   chain, inspect Monday morning: if cleaner-6 is unassigned, absent cleaner-1;
   otherwise absent cleaner-6. The interchangeable original optimum determines
   which end of the skills chain needs replacing.
6. Generate recovery, inspect retained/removed/added pairs and proof flags. The
   original remains active until you confirm approval of the revised proposal.
7. Inspect both versions in **History**, then refresh the browser.

For an unavoidable shortage, explicitly create a separate **Fictional facilities · qualified
shortage** period and report a complete absence for cleaner-4 after initial approval.
Do not infer feasibility or optimality from a coloured badge alone: the interface
shows the backend status and proof flags, including unknown and feasible outcomes.

## Objectives and approval

Eligibility, full-shift availability, qualifications, non-overlap, working-minute
limits and staffing ceilings are hard constraints. Unfilled positions are allowed.
Recovery maximises coverage first, then retained original worker–shift pairs with
coverage fixed. Both stages share one time budget. Feasible-only outcomes do not
prove maximum coverage; independent validation proves feasibility, not optimality.

A proposal stores immutable inputs and results. Approval locks the planning period,
checks its input and approval revisions, and changes its single active-version
pointer. Older approved versions remain historical. Editing current inputs does
not rewrite historical schedules. [Details](docs/architecture.md)

## Measured synthetic results

[SS-006 report, raw evidence, checksums and graphs](docs/benchmarks/README.md):
**111 completed comparisons**, including **90 standard comparisons**, with fixed seeds.
At equal coverage, mean original-assignment retention increased from **63.64% to
90.03%** for 10 workers/20 shifts and **32.69% to 92.72%** for 30 workers/100 shifts
versus fresh CP-SAT (30 comparisons per size, 5-second budgets).

The limitations matter: at 100 workers/300 shifts, fresh CP-SAT returned unknown in
28/30 cases; recovery returned validated fallback schedules without coverage proofs
and lost coverage against greedy in 22/30 cases. Stress runs were blocked by the
recorded time/memory bounds. These are synthetic algorithm measurements, not HTTP
latency, production scalability or evidence of business adoption. All original
measurements and negative outcomes are preserved.

## Verification and release

See [development commands](docs/development.md),
[final release verification](docs/releases/ss007-verification.md),
[release summary](docs/releases/v0.1.0.md) and the
[GitHub Actions workflow](.github/workflows/tests.yml). The release checks include
**368 backend tests** (61 PostgreSQL/API), **29 component tests**, **7 real-stack
browser tests**, and **2 production-container browser checks**, including database
persistence after container recreation. Remote CI execution is reported separately
from local verification.

## Limits and licence

This is an **unauthenticated local portfolio demonstration**. Do not expose it
publicly. No payroll, legal compliance, employee messaging or production security
claims. Solver requests are synchronous and bounded; API defaults permit 50 workers,
100 shifts and two simultaneous solves, with a 30-second maximum requested budget.
There are no background jobs or new fairness objectives. Large instances can return
unknown or suboptimal feasible results. Use fictional data only.

Version **0.1.0**, licensed under the existing [MIT licence](LICENSE).
