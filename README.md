# ShiftSolver

ShiftSolver generates proposed workforce schedules (SS-001) and recovers them
after worker absences or availability reductions (SS-002). Google OR-Tools CP-SAT
maximises staffing coverage; recovery then minimises assignment changes. Shortages
are allowed and reported. All example workers are fictional.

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
No formatter, linter or separate type checker is configured.
The SS-002 local verification run passed all 242 tests, including all 122 SS-001
regressions. Dependency compatibility, wheel and source-archive checks are also run.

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
`compose.yaml` is also provided (`podman compose up -d`), but requires a working
Podman API socket. The inspected Docker Compose 5.8.0 provider had no rootless
socket available, so the verified setup uses rootless `podman run` with no service changes.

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

Current worker/shift information can be updated independently. Historical reads
use the version's complete input snapshot and independently validate its stored
results and assignment rows. Approval changes the active pointer, not editable
planning inputs. IDs remain period-scoped and there is no deletion API. Results
without a feasible schedule are stored accurately but cannot be approved.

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

The computational engine only proposes schedules; persistence requires explicit
save and approval operations. There is no fairness or preference objective,
legal-compliance automation or web application. Pairwise overlap
constraints and the deliberately simple greedy baseline suit small problems;
larger workloads have not been benchmarked.

Small exercise: trace `reassignment_chain.json` by hand and explain why restoring
3/3 coverage requires displacing two original assignments that the absence did
not directly invalidate.
