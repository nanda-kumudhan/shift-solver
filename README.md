# ShiftSolver

ShiftSolver generates proposed workforce schedules (SS-001) and recovers them
after worker absences or availability reductions (SS-002). Google OR-Tools CP-SAT
maximises staffing coverage; recovery then minimises assignment changes. Shortages
are allowed and reported. PostgreSQL stores planning inputs, immutable schedule
versions and explicitly approved proposals (SS-003). All example workers are fictional.
SS-004 exposes these workflows through a local FastAPI backend.
SS-005 adds a React browser application for input editing, scheduling, recovery
review, explicit approval and historical inspection.

## Setup

Tested on Fedora 45 with Python 3.13.18, OR-Tools 9.15.6755, Pydantic 2.14.4
and Pytest 9.2.0. Python 3.13 is required by this project; `uv.lock` pins dependencies.
System Python is left untouched. Standalone scheduling and recovery need no database.

If uv is absent, bootstrap it inside this repository using the existing Python:

```bash
python3 -m venv .tools/bootstrap
.tools/bootstrap/bin/python -m pip install uv==0.13.10
export PATH="$PWD/.tools/bootstrap/bin:$PATH"
```

Install an isolated interpreter and the project dependencies:

```bash
export UV_PYTHON_INSTALL_DIR="$PWD/.tools/python"
export UV_PYTHON_BIN_DIR="$PWD/.tools/bin"
export UV_CACHE_DIR="$PWD/.cache/uv"
uv python install 3.13
uv sync --frozen --extra dev
```

The interpreter, `.venv`, bootstrap tools and caches are ignored by Git. If Python
3.13 is already installed, `python3.13 -m venv .venv` followed by
`.venv/bin/python -m pip install -e '.[dev]'` also works, but does not enforce the lockfile.

## Run and test

```bash
.venv/bin/python -m shift_solver examples/full_coverage.json --time-limit 10
.venv/bin/shift-solver examples/multiple_workers.json
for problem in examples/*.json; do
    .venv/bin/python -m shift_solver "$problem"
done
.venv/bin/python -m pytest
```

The executable loads and validates JSON, solves the problem, independently checks
the schedule and its reported coverage, then prints JSON. Exit codes are 0 for a
valid returned schedule (including one with shortages), 1 for no returned solution
or failed independent validation, and 2 for input errors.

These small examples have manually established optima:

| Example | Filled / required positions | Reason |
| --- | --- | --- |
| `full_coverage.json` | 2 / 2 | Each shift has an available qualified worker |
| `insufficient_qualified.json` | 1 / 2 | Only one worker has first aid skills |
| `conflicting_availability.json` | 0 / 1 | No worker is available for the entire shift |
| `overlapping_shifts.json` | 1 / 2 | One worker cannot cover both overlapping shifts |
| `multiple_workers.json` | 2 / 2 | Two of three workers cover the same shift |

Tests cover the domain, every hard constraint, corrupted schedules and statistics,
backend statuses, time budgets, CLI compatibility and every example. Thirty seeded
initial scheduling problems and thirty recovery problems are checked against
independent exhaustive enumeration, including both recovery objective values.
The GitHub Actions workflow runs the locked suite; remote execution is unverified.
The Python code has no separate formatter, linter or type checker configured.
SS-001/002 contribute 242 regression tests. Full SS-004 verification passed 323
tests, including 61 PostgreSQL/API integration tests. Integration tests explicitly
skip without their database configuration; solver and file-based CLI tests run normally.

## Scheduling rules

- A worker must possess **all** skills required by a shift and be available for
  its entire duration. Availability cannot be combined across different workers.
- Worker IDs and shift IDs must each be unique. Skills are sets of identifiers.
  Unknown fields, blank identifiers and invalid intervals are rejected.
- Timestamps need explicit UTC offsets and whole-minute precision. They are
  normalised to UTC. All durations and working limits are integer minutes.
- Intervals include their start and exclude their end, so touching shifts do not
  overlap. Adjacent or overlapping availability windows are merged; gaps remain.
- A worker cannot overlap assignments or exceed `max_working_minutes` across all
  shifts in the input. Duplicate assignments and overstaffing are prohibited.
- Each shift has a positive integer `required_workers`; all assigned workers must
  meet the same required skills. Multiple workers can cover one shift.

The objective is **maximum filled worker positions**, with each assignment worth
one regardless of shift duration. Shifts may be partially or completely unfilled.
Equal-coverage schedules have no preferred tie-break; exact assignments may vary
between solver versions. There is no fairness, preference or stability objective.

Results distinguish `optimal`, `feasible`, `infeasible`, `invalid` and `unknown`.
Only optimal and feasible results contain schedule outputs. The other statuses
return `null` assignments, coverage and shortages. An unknown result does not
prove infeasibility; feasible does not prove optimality. A valid scheduling problem
always permits the empty schedule, so shortages do not make it infeasible.

The non-negative finite time limit applies to CP-SAT search. A zero-second limit
can return unknown. `solve_duration_seconds` measures elapsed time around the
solver call, excluding model construction and validation; the limit is not a strict
end-to-end deadline. Search uses one CPU worker and a fixed random seed.

## Recovery (SS-002)

A `RecoveryRequest` contains `original_problem`, `original_schedule.assignments`,
`disruption` and optional `config`. The original schedule must independently pass
all hard constraints; it need not have maximum coverage.

Disruptions support multiple workers and overlapping absences:

- `absences`: worker ID, start and end; any overlap makes the whole shift unavailable.
  Use an interval covering the horizon for complete absence.
- `availability_reductions`: worker ID and remaining availability windows. These
  must be subsets of original availability; an empty list means fully unavailable.
  Reductions apply first, then absences are subtracted. Original inputs stay immutable.

Recovery reuses the initial constraint builder in two stages:

1. Maximise coverage under disrupted availability.
2. Fix the best validated coverage level and maximise original assignment retention.

Stage two cannot trade coverage for stability. If stage one is only feasible,
maximum coverage remains unproven. `coverage_proven_optimal` and
`retention_proven_optimal` are separate flags: retention proof is conditional on
the returned coverage level. Overall status is optimal only when both are proven.
Each stage reports its actual status, search limit, solve duration and candidate
validation outcome. A null stage status means it was not run.

`config.time_limit_seconds` is one elapsed recovery budget including preparation.
Stage one gets `coverage_time_fraction` (default 0.5) of the remaining budget;
stage two gets all time left, including unused stage-one time. Validated surviving
original assignments are an initial fallback. Each candidate must independently
validate and improve or equal `(coverage, retained assignments)` before replacing
the incumbent. If stage one has no validated solution, stage two is skipped. If
stage two fails, the best validated incumbent remains. A zero budget returns
survivors without optimisation proofs. Final validation always completes, so this
is not a strict wall-clock deadline.

Stage durations measure their CP-SAT calls; recovery `duration_seconds` includes
preparation and final validation. Fresh SS-001 duration measures only its solver call.

For original pair set O and revised pair set N:

| Metric | Definition |
| --- | --- |
| Retained | O ∩ N |
| Removed | O − N |
| Added | N − O |
| Directly lost | Original pairs made unavailable by the disruption |
| Displaced | Removed pairs excluding direct losses |
| Affected workers | Worker IDs in removed or added pairs |

Retention fraction is `len(retained) / len(O)`, or 1 when O is empty. Total pair
changes are `len(removed) + len(added)`; removals and additions need not balance.
At fixed coverage, maximising retention minimises this total. Original/revised
coverage and shortages are recalculated from assignments. Independent validation
checks interval transformation, feasibility, metrics and input snapshots; it does
not prove optimisation optimality.

```bash
.venv/bin/shift-solver recover --request examples/recovery/reassignment_chain.json
.venv/bin/shift-solver recover --request examples/recovery/partial_absence.json \
    --time-limit 10 --output .cache/recovered.json
.venv/bin/shift-solver examples/full_coverage.json --output .cache/original.json
.venv/bin/shift-solver recover --problem examples/full_coverage.json \
    --schedule .cache/original.json --disruption examples/disruptions/worker_a_absent.json
.venv/bin/python examples/compare_recovery.py --output .cache/recovery-comparison.json
```

Omit `--schedule` with `--problem` to generate an original schedule first, using a
separate initial solver budget. Schedule files can contain `{"assignments": [...]}`
or saved initial/recovery CLI JSON; imported coverage is always recalculated.
`--output` saves JSON instead of printing and cannot overwrite an input file.
A valid fallback is a successful CLI result, with feasible status and proof flags
showing what remains unproven. No recovered schedule is automatically approved.

The seven requests in `examples/recovery/` cover replacement, a reassignment chain,
unavoidable shortage, simultaneous absences, partial absence, availability reduction
and unaffected assignments. Actual schedules, changes, statuses and timings are in
[`docs/ss-002-results.json`](docs/ss-002-results.json), generated by the comparison command.
Recovery and ordinary CP-SAT reached equal coverage in all seven cases and equal
retention in six. In the unaffected case, recovery retained worker A while fresh
CP-SAT selected worker B. Greedy covered only 2/3 positions in the chain; both
CP-SAT approaches covered 3/3. The ordinary solver is unchanged. These tiny runs
demonstrate correctness and behaviour, not representative performance benchmarks.

## Local PostgreSQL (SS-003)

Persistence uses PostgreSQL 18, SQLAlchemy, Alembic and Psycopg. No database is
contacted by the existing file-based solver commands. Copy `.env.example` to
`.env`, replace both password placeholders (URL-encode special characters in the
URL password), then run from the repository root:

```bash
set -a
source .env
set +a
podman run -d --name shift-solver-postgres --env-file .env \
    -p "127.0.0.1:${POSTGRES_PORT}:5432" \
    -v shift-solver-postgres:/var/lib/postgresql docker.io/library/postgres:18
.venv/bin/alembic upgrade head
```

Wait for `podman exec shift-solver-postgres pg_isready -U "$POSTGRES_USER" -d
"$POSTGRES_DB"` to succeed before migrating. The named volume preserves local data.
Never remove that volume or downgrade an existing development database to run tests.
`compose.yaml` is also provided. The Docker Compose 5.8.0 provider requires a Podman
API socket, which was initially absent. A private, foreground user process resolves
this without system services or sudo. This path was verified with Podman 6.2.1:

```bash
# Terminal 1, from the repository root; stop this process with Ctrl-C after use.
mkdir -p .cache
(umask 077; podman system service --time=0 "unix://$PWD/.cache/podman.sock")
```

```bash
# Terminal 2, with .env configured:
DOCKER_HOST="unix://$PWD/.cache/podman.sock" podman compose up -d --wait
# Stop the local database without removing its persistent volume:
DOCKER_HOST="unix://$PWD/.cache/podman.sock" podman compose stop
```

The socket is private to the current user and must not be exposed over TCP.
Verified versions: PostgreSQL 18.7, SQLAlchemy 2.0.58, Alembic 1.20.1 and Psycopg 3.3.9.

The seven tables hold planning periods, period-scoped workers, availability,
shifts, versions, assignments and disruptions. Skills are PostgreSQL text arrays.
Versions hold JSONB input/result snapshots; composite foreign keys keep references
within their planning period. Timestamps are UTC instants and working limits are
integer minutes. Sealed schedule content and disruptions are immutable in PostgreSQL.

`persistence.py` provides direct SQLAlchemy session functions for input upserts,
problem retrieval, proposals, disruptions, version listing and explicit approval.
Callers use `with Session(engine) as session, session.begin():`; functions flush but
never commit. Run solvers after closing read transactions, then validate and save
their results in a new transaction. No solver module imports SQLAlchemy.

Saving a proposal does not change the approved schedule. A planning period has one
nullable active-version pointer and a monotonic approval revision. Proposals
capture that revision; recovery also references its exact source version and
stored disruption. Approval locks the period row, checks the revision/source,
records approval once and atomically switches the pointer. Historical approval
timestamps remain; `active` identifies the current version. Stale proposals fail.
Reads use the same lock to avoid mixed snapshots during concurrent edits/approvals.
Keep these transactions short and operate on one planning period per transaction.

SS-004 adds an independent `input_revision`. Whole-document edits compare the
expected revision and advance it once. Proposals capture both input and approval
revisions; edits invalidate pending approval even if inputs are later restored to
identical values. Removed workers/shifts remain as excluded rows for historical
foreign keys. Regenerate and approve an initial schedule after editing inputs
before requesting recovery from the active snapshot.

Current worker/shift information can be updated independently. Historical reads
use the version's complete input snapshot and independently validate its stored
results and assignment rows. Approval changes the active pointer, not editable
planning inputs. IDs remain period-scoped; omitted input IDs are excluded rather
than physically deleted. Results
without a feasible schedule are stored accurately but cannot be approved.
Stored staffing counts must fit PostgreSQL `bigint`. Skills use text arrays rather
than a separate skill catalogue; all validation continues to use the domain models.

After configuring `DATABASE_URL` and applying migrations, execute the persistent
demonstration. Each run creates a new fictional planning period and explicitly
approves its two proposals; existing periods are untouched:

```bash
.venv/bin/python examples/persistent_workflow.py --output .cache/persistent-demo.json
.venv/bin/python scripts/test_postgres.py
```

The demonstration saves/reloads inputs, solves and independently validates an
initial proposal, explicitly approves it, saves an absence, solves and validates
recovery from that approved snapshot, and saves a second version. It verifies that
proposal creation leaves the original active, explicitly approves recovery, then
retrieves both versions using fresh sessions. Actual results are recorded in
[`docs/ss-003-results.json`](docs/ss-003-results.json): 2/2 positions in both versions,
one retained assignment, one removal and one addition, with exactly one active
approved version. Historical inputs and assignment content remained unchanged.

The test runner needs rootless Podman. It creates a private PostgreSQL container
on a random loopback port, generates temporary credentials and runs the full suite.
Each integration test creates a randomly named database, runs Alembic and removes
only that database. The runner removes its container and tmpfs data in `finally`.
It never resets a development database. To select just database checks:

```bash
.venv/bin/python scripts/test_postgres.py tests/integration
# With an already disposable server and a role allowed to create databases:
SHIFT_SOLVER_TEST_DATABASE_URL="$DATABASE_URL" .venv/bin/python -m pytest tests/integration
```

Tests cover migration upgrade/downgrade and model agreement, relational constraints,
input/result round trips, immutable snapshots after workforce edits, stale and
concurrent approvals, consistent history reads, rollback, and retrieval after an
entire application process exits. GitHub Actions includes a separate PostgreSQL job;
remote CI execution remains unverified.

## HTTP API (SS-004)

After the PostgreSQL/environment setup above, apply migrations and start one local
Uvicorn worker:

```bash
.venv/bin/alembic upgrade head
.venv/bin/uvicorn shift_solver.api.application:create_app --factory --host 127.0.0.1 --port 8000 --workers 1
```

Interactive documentation is at <http://127.0.0.1:8000/docs>, with ReDoc at `/redoc`
and the OpenAPI document at `/openapi.json`. This is a local, single-organisation
demonstration without authentication. Do not expose it publicly without
authentication and additional security controls. The factory can serve health
and documentation without a database; readiness requires migrated PostgreSQL.

| Method and path | Purpose |
| --- | --- |
| `GET /health`, `GET /ready` | Process health and database/migration readiness |
| `POST /planning-periods` | Create `{name, problem}` |
| `GET /planning-periods` | List summaries with `offset`/`limit` |
| `GET /planning-periods/{id}` | Retrieve planning inputs and revisions |
| `PUT /planning-periods/{id}/inputs` | Replace `{expected_input_revision, problem}` |
| `POST /planning-periods/{id}/schedule-proposals` | Generate using `{expected_input_revision, time_limit_seconds?}` |
| `GET /planning-periods/{id}/active-schedule` | Current approved version, or null |
| `GET /planning-periods/{id}/versions` | Paginated historical versions |
| `GET /schedule-versions/{id}` | Initial/recovery result, inputs, lineage and approval status |
| `POST /schedule-versions/{id}/approval` | Explicit approval with expected input and approval revisions |
| `POST /schedule-versions/{id}/disruptions` | Submit `{expected_input_revision, expected_approval_revision, disruption}` |
| `GET /disruptions/{id}` | Retrieve the disruption and its source |
| `POST /disruptions/{id}/recovery-proposals` | Generate using `{expected_input_revision, time_limit_seconds?}` |

Versions are a discriminated union (`kind: initial | recovery`), reusing domain
models for assignments, UTC times, coverage, shortages, statuses, proof flags and
change metrics. `input_revision` and `base_approval_revision` on a version capture
its generation context. Planning-period responses contain the current revisions.
All edits, completed computations and approvals recheck revisions under the period
lock. An edit during solving, including an edit later reversed, rejects the stale
result. Solver results are independently validated before persistence. Creation
returns 201; uncovered positions are valid results. A completed unknown initial
result can be retrieved but cannot be approved.

Errors use `{"error":{"code":"...","message":"...","details":[]}}`. Validation
is 422, missing resources 404, revision/approval conflicts 409, oversized bodies
413, unexpected failures 500, and database unavailability or exhausted solver
capacity 503. Details identify invalid fields without echoing request bodies;
responses omit SQL, credentials and tracebacks. CORS allows only the explicit local
origins configured in `.env.example`; arbitrary origins and credentials are not enabled.

Defaults are a 1 MiB body (actual bytes, including chunked requests), 50 workers,
100 shifts, 5000 worker/shift candidate pairs and 2000 availability/disruption
intervals. IDs/skill names are limited to 128 characters, skill sets to 50 items,
and staffing to 1000 per shift. The default solve limit is 10 seconds, maximum 30,
with two simultaneous solves per process; overrides use `SHIFT_SOLVER_API_*`
variables in `.env.example`. Pagination allows at most 100 results per request.

Synchronous routes run in worker threads. A non-waiting semaphore bounds solver
concurrency; excess requests receive 503. Database sessions close before solving
and results save in a new transaction. Solve limits bound CP-SAT search rather
than total HTTP latency. Disconnection does not cancel an in-flight solve; retries
can create another complete proposal. There are no background jobs or idempotency
keys. Use one Uvicorn worker for the documented process-wide capacity limits.

With the API running, execute the complete HTTP example:

```bash
.venv/bin/python examples/http_workflow.py --base-url http://127.0.0.1:8000 --output .cache/http-demo.json
# Automated real Uvicorn + disposable PostgreSQL verification, including restart:
.venv/bin/python scripts/test_postgres.py tests/integration/test_http_server.py
```

The example creates a period, generates/inspects/approves an initial schedule,
submits an absence, generates recovery proposals, explicitly approves one, checks
history and rejects the other as stale. [`docs/ss-004-results.json`](docs/ss-004-results.json)
records actual HTTP statuses, schedules, changes, database rows and application
restart verification. Both schedules covered 2/2 positions; recovery retained one
assignment, removed one and added one. The original remained active until explicit
approval; the later stale approval returned 409. Documentation endpoints returned
200, and the approved version remained accessible after Uvicorn restarted.

Verified dependencies: FastAPI 0.165.0, Uvicorn 0.55.0, HTTPX 0.29.0 and Starlette
1.10.0. API tests use HTTPX ASGI transport with explicit lifespan handling and
real PostgreSQL; the HTTP workflow additionally uses actual network requests.

## Browser application (SS-005)

Use Node.js 24 LTS (verified: 24.23.0, bundled npm 11.21.3). If Node is absent,
the checksum-verified bootstrap installs it inside this repository without changing
system packages. An existing compatible Node 24 installation also works:

```bash
# Repository root:
python3 scripts/setup_node.py
export PATH="$PWD/.tools/node/bin:$PATH"
cd frontend
npm ci
npm run dev
```

Start PostgreSQL, apply migrations and start Uvicorn using the commands above in
separate terminals. Open <http://127.0.0.1:5173>. Vite binds to localhost and proxies
`/api` to `http://127.0.0.1:8000`; no browser database credentials are needed.
`frontend/.env.example` documents the optional `SHIFT_SOLVER_API_PROXY` and
`VITE_API_BASE_URL` settings. Use `.env.local` inside `frontend/` for overrides.
Every `VITE_*` value is public browser configuration: never put secrets there.

The routes `/periods/:periodId/overview`, `/workers`, `/shifts`, `/schedule` and
`/history` share the selected period in the URL. Refreshes and direct version links
preserve context. The overview reads actual approved coverage and recent versions.
Workers have identifiers, skills, multiple availability windows and a horizon-wide
minute limit; shifts have UTC intervals, skills and staffing counts. Edits replace
the validated planning document with its captured revision. They never alter
approved historical snapshots.

A complete demonstration through the browser:

1. Choose **New period**, give it a name, then choose empty inputs or explicitly
   select a fictional facilities dataset. Creation adds a new period only.
2. Under **Workers** and **Shifts**, add or edit inputs. Every displayed date/time
   is UTC, including `datetime-local` fields; browser timezone does not reinterpret it.
3. Under **Schedule**, generate a proposal. Inspect the weekly view or assignment
   table, coverage, shortages and solver status. Overnight and multi-day shifts are
   labelled on every displayed day they overlap.
4. Choose **Review approval**, then **Confirm approval**. Generation never approves.
5. Choose **Report absence** for the active snapshot. Add partial/complete absences,
   multiple workers or remaining availability windows; generate a recovery proposal.
6. Review before/after coverage, retained/removed/added pairs, direct losses,
   displaced assignments, affected workers and separate optimisation proofs.
   The original remains active until explicitly confirming recovery approval.
7. Open **History** to inspect both immutable versions. Editing or removing current
   inputs leaves historical worker identifiers, shift intervals and assignments intact.

The facilities examples cover 7–11 December 2026:

- **Reassignment chain:** six cleaners with neighbouring specialisms cover 50
  positions. Inspect Monday morning assignments to identify the spare cleaner.
  If the spare is cleaner 4–6, report cleaner 1 absent on Monday 09:00–12:00 UTC;
  otherwise report cleaner 6 absent for that interval. This requires a chain of
  at least two displaced assignments while retaining full coverage. The spare is
  chosen from the actual initial result; no solver tie-break is assumed.
- **Qualified shortage:** four cleaners cover 40 positions, including shifts
  needing two floor cleaners. Complete absence of cleaner 4 removes the only
  secure-area specialist, leaving ten unavoidable unfilled positions.

React Router handles navigation; TanStack Query owns server state. The small
`src/api/client.ts` uses OpenAPI-generated types and the required `kind` discriminator.
`src/InputsPage.tsx` captures revisions when editors open; `src/SchedulePage.tsx`
loads immutable version snapshots and recovery sources. Coverage and change metrics
come from the backend. HTTP errors retain backend codes and field details. Conflicts
require refresh/review; mutations are never automatically retried. Pending controls
prevent duplicate submission. Unknown initial outcomes have no coverage display or
approval action; feasible results retain their unproven status.

Regenerate the checked-in API contract and run frontend checks:

```bash
# With frontend as the working directory and Node 24 on PATH:
npm run generate:api
npm run format:check
npm run typecheck
npm run lint
npm test
npm run build
npm ls
npm audit
# One-time project-local Chromium download; do not install host packages with sudo:
PLAYWRIGHT_BROWSERS_PATH="$PWD/../.cache/playwright" npx playwright install chromium
# Repository root, using an owned disposable rootless PostgreSQL/API/Vite stack:
cd ..
.venv/bin/python scripts/test_frontend.py
.venv/bin/python scripts/test_postgres.py
```

The browser runner applies migrations to its empty temporary PostgreSQL database,
starts actual Uvicorn and Vite on random loopback ports, runs Chromium with a
non-UTC timezone and removes only its own processes/container/credentials in
`finally`. No existing development database is reset. Ignored traces and failure
screenshots are in `frontend/test-results/`; private local service logs are in
`.cache/browser-stack.log`. The backend-loss test intentionally stops the runner's
own Uvicorn process. Fedora Chromium launched successfully with Playwright's
Ubuntu-compatible browser download; no system packages were changed.

Verified locally: **29 frontend tests**, **7 real-stack Playwright tests** and
**323 backend tests**, including **61 PostgreSQL/API integration tests**. Strict
TypeScript, ESLint, formatting checks and the production build passed. A clean
`npm ci`, `npm ls`, `npm audit` (zero vulnerabilities) and Python dependency checks
also passed. The chain retained 47/50 assignments with 50/50 coverage; the qualified
shortage returned 30/40 coverage. See [verification details](docs/ss005-verification.md)
for versions, commands, measured durations and corrected defects.

Actual browser results, complete original/revised assignments, statuses, proof
flags and measured solve durations are recorded in
[`docs/ss005-browser-results.json`](docs/ss005-browser-results.json).
Genuine Playwright screenshots, inspected at desktop and 390-pixel mobile widths:

[Overview](docs/screenshots/overview.png) · [Workers](docs/screenshots/workers.png) ·
[Schedule](docs/screenshots/schedule.png) · [Recovery comparison](docs/screenshots/recovery.png) ·
[History](docs/screenshots/history.png) · [Mobile](docs/screenshots/mobile.png).

![Recovery comparison from the working application](docs/screenshots/recovery.png)

The frontend remains a local demonstration without authentication. Scheduling uses
synchronous HTTP requests; closing a tab does not cancel the backend solve. After a
network failure, refresh before manually retrying because the outcome may be
uncertain. A disruption may have saved even if its subsequent recovery request
failed; there is no disruption browsing/retry screen yet. Input changes require a
new initial approval before recovery. The UI shows the backend's default solve
maximum (30 s); customised limits are enforced by backend error responses. Large
history lists are fetched in pages of 100 but rendered together. Chromium desktop
and mobile viewport behaviour are verified; other browser engines, full screen-reader
usability and remote CI execution remain unverified. No production deployment or
release packaging is included.

## Reproducible benchmarks (SS-006)

The benchmark package is independent of PostgreSQL, HTTP and the browser. It
generates seeded fictional facilities workloads and compares the unchanged greedy
baseline, fresh CP-SAT and two-stage recovery on identical disrupted inputs and
the same validated original assignments. Fresh search deducts model construction
from its soft budget; recovery shares its budget between both stages. Defaults
are five seconds per comparison, twenty seconds for original generation, a
30-second hard process limit, 2 GiB address-space limit and 900 seconds overall.

```bash
.venv/bin/python -m shift_solver.benchmarks --profile smoke --output .cache/benchmark-smoke
.venv/bin/python -m shift_solver.benchmarks --profile standard --output .cache/benchmark-standard
# Optional plotting dependencies; the runner itself only needs the existing engine:
.tools/bootstrap/bin/uv sync --frozen --extra dev --extra benchmark
.venv/bin/python -m shift_solver.benchmarks.plots .cache/benchmark-standard/results.json \
    --output .cache/benchmark-standard/charts
```

Standard sizes are 10/20, 30/100 and 100/300 workers/shifts, with seeds 0–4 and six
disruption types. Even seeds use fully qualified/available workers; odd seeds use
skill scarcity, restricted availability, overlaps and tighter minute limits. The
optional stress profile uses 250 workers and 1,000 shifts. `--sizes`, `--seeds`,
`--modes`, `--repeats`, `--solve-seconds`, `--initial-seconds`, `--wall-seconds`,
`--overall-seconds` and `--memory-mib` bound or customise execution.
`--generator-config file.json` accepts a validated `GeneratorConfig` for custom
counts, horizon, staffing, skills, qualifications, availability and minute limits.
`--original-source greedy` explicitly chooses an unproven greedy original instead
of CP-SAT; there is no silent fallback. `--requests file.json[.gz] ...` runs recorded
or deliberately constructed recovery requests; `--sizes` with no values disables
random workloads for such a replay.

Each output directory must be empty. It contains JSON and CSV metrics, compressed
exact input requests and raw per-run outcomes, plus checkpointed summaries.
Interrupted, blocked, unknown and invalid results remain distinguishable from
valid empty schedules. Retention comparisons require equal coverage. Percentiles
use linear interpolation at `(n-1)*q` (type 7); sample counts and censored outcomes
are retained. Solver search, algorithm, audit and subprocess durations have
separate meanings; none measures HTTP or browser latency.

The [SS-006 report](docs/benchmarks/README.md) records actual measurements, graphs,
raw evidence, reproduction commands, failures and limitations. Standard completed
90 comparisons across five seeds per size. At 30 workers/100 shifts, recovery and
fresh CP-SAT always tied coverage; mean retention was 92.72% versus 32.69% across
30 matched cases. At 100/300, recovery lost coverage to greedy in 22/30 cases, while
fresh returned unknown in 28/30. Both bounded 250/1,000 original-generation attempts
timed out, so their four planned comparisons were recorded as blocked.

Benchmark tests bring the backend suite to **366 passing tests**, including the
61 PostgreSQL/API integration tests. Frontend 29 tests and all seven real-stack
browser tests also passed. Plotting uses optional Matplotlib 3.11.2. The report
documents a corrected ordered-configuration metadata bug; archived requests remain
the authoritative inputs, with corrected generator metadata supplied separately.

## Code to review

- `src/shift_solver/models.py`: immutable Pydantic input and output models,
  UTC normalisation and interval merging. Start with the JSON examples for the schema.
- `src/shift_solver/solver.py`: `solve_schedule()` creates one binary decision per
  eligible worker/shift pair, constrains overlaps, working minutes and shift
  staffing, then maximises the sum of those decisions.
- `src/shift_solver/validation.py`: `validate_schedule()` checks assignments from
  any source; `validate_result()` also compares reported counts and shortages.
  Neither imports the solver or OR-Tools. Invalid assignments get errors rather
  than coverage that counts illegal work. Validation does not prove optimality.
- `src/shift_solver/baseline.py`: `greedy_schedule()` tries workers in input order
  for chronological shifts, using the independent validator. It is a simple valid
  reference, and can miss an optimal schedule by consuming a specialist too early.
- `src/shift_solver/recovery_models.py` and `disruptions.py`: validated recovery
  inputs and immutable availability subtraction.
- `src/shift_solver/recovery.py`: `recover_schedule()` manages the shared deadline,
  two objectives, proof flags and validated incumbent. `_solve_model()` in
  `solver.py` executes both objectives using the same constraint model.
- `src/shift_solver/recovery_validation.py`: `calculate_changes()` uses pair sets;
  `validate_recovery()` checks availability by endpoint membership independently of
  subtraction, then validates the schedules, reports and optional input snapshot.
- `src/shift_solver/__main__.py`: JSON input → domain validation → solver →
  independent result validation → JSON output. The same functions work without the CLI.
- `src/shift_solver/db_models.py`: seven SQLAlchemy tables and relational constraints;
  `alembic/versions/0001_add_planning_tables.py` also installs immutability guards.
- `src/shift_solver/persistence.py`: caller-owned transactions, input upserts,
  snapshot validation, proposal creation and row-locked approval. `database.py`
  reads configuration only when explicitly requested.
- `src/shift_solver/api/`: `config.py` reads bounded settings, `schemas.py` defines
  public request/response contracts, and `application.py` maps routes to short
  persistence transactions and the unchanged solvers. Body limits and safe error
  middleware run inside CORS, including sanitised server-error responses.
- `frontend/src/api/client.ts` and `api/generated.ts`: typed HTTP calls, version
  discrimination and structured errors; regenerate from the actual FastAPI schema.
- `frontend/src/App.tsx` and `queries.ts`: URL-based period selection, navigation,
  health/readiness and server-state caching without automatic mutation retries.
- `frontend/src/InputsPage.tsx` and `lib.ts`: revision-protected worker/shift
  editors and explicit UTC conversion/interval display.
- `frontend/src/SchedulePage.tsx`: immutable schedule views, disruption submission,
  recovery comparison, explicit approval and history. No solver runs in the browser.
- `frontend/e2e/workflows.spec.ts` and `scripts/test_frontend.py`: actual browser
  workflows and owned, disposable infrastructure; component mocks remain separate.
- `src/shift_solver/benchmarks/`: seeded generation, isolated execution, measured
  calls to the existing engines, matched-coverage analysis and optional charts.
  `scripts/archive_benchmark.py` revalidates and compacts the recorded evidence.

The computational engine only proposes schedules; persistence requires explicit
save and approval operations. There is no fairness or preference objective or
automated legal-compliance checking. Pairwise overlap
constraints and the deliberately simple greedy baseline suit small problems;
larger standalone workloads are evaluated with explicit limitations in the SS-006
report; database throughput remains unmeasured. Reads and writes
within a planning period are serialised for consistency. The persistence API and
demonstration have no authentication or multi-user approval hierarchy.

Small exercise: open a worker editor, update the same period through a second browser
tab, then save the first editor. Trace the captured revision from `WorkerEditor`
through `api.update()` to the 409 response, and explain why history is unchanged.
