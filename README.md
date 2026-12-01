# ShiftSolver

SS-001 generates proposed workforce schedules using Google OR-Tools CP-SAT.
It allows shortages and reports filled positions, per-shift uncovered positions,
the actual solver status and measured solve duration. All example workers are fictional.

SS-002 disruption inputs are in `recovery_models.py`. Absences subtract half-open
intervals; availability reductions specify the worker's remaining windows and
must be subsets of their original availability. An empty reduction means complete
unavailability. Multiple and overlapping absences are supported. `RecoveryRequest`
checks the original schedule and all disrupted worker references before recovery.
`disruptions.apply_disruption()` returns a new problem without mutating its inputs.

`recovery.recover_schedule(request)` reuses the SS-001 constraint builder. It first
maximises coverage, then fixes the best validated coverage level and maximises
original assignment retention. It keeps a validated incumbent if either search
times out or returns an invalid schedule. The overall result is optimal only if
both objectives are proven. Retention optimality is conditional on the returned
coverage level; it does not establish maximum coverage when stage one is feasible.
The stages share one elapsed-time budget, including preparation: by default the
coverage stage gets half the remaining time and the retention stage gets all time
left. Final validation completes even if the budget expires. A zero budget returns
the valid surviving original assignments with no optimisation proof.

## Setup

Tested on Fedora 45 with Python 3.13.18, OR-Tools 9.15.6755, Pydantic 2.14.4
and Pytest 9.2.0. Python 3.13 is required by this project; `uv.lock` pins dependencies.
System Python is left untouched. No containers or services are needed.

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
all five backend statuses, CLI behaviour and every example. Thirty seeded small
problems are checked against exhaustive enumeration without reusing solver or
validator logic. GitHub Actions runs the locked test suite; remote execution has
not been verified locally. No formatter, linter or separate type checker is configured.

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
- `src/shift_solver/__main__.py`: JSON input → domain validation → solver →
  independent result validation → JSON output. The same functions work without the CLI.

The engine only proposes schedules. It has no persistence or approval workflow,
and never commits a schedule version. There is no absence recovery, legal-compliance
automation, database, web application or performance claim. Pairwise overlap
constraints and the deliberately simple greedy baseline suit small problems;
larger workloads have not been benchmarked.

Small exercise: independently solve the specialist-allocation example in
`test_cp_sat_improves_on_greedy`, then explain why first-fit covers one position
while CP-SAT can cover two.
