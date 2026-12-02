# Engine and CLI reference

The standalone engine and file-based CLI need Python 3.13 but no database. See [dependency setup](development.md) for the locked environment.

## CLI

```bash
.venv/bin/shift-solver examples/full_coverage.json --time-limit 10
.venv/bin/shift-solver recover --request examples/recovery/reassignment_chain.json
```

The CLI validates JSON, solves, independently validates the result and prints JSON. Exit codes: 0 for a valid returned schedule, including shortages; 1 for no solution or failed result validation; 2 for input errors. `--output` saves JSON and cannot overwrite an input file.

The five initial examples have manually established optima: full coverage 2/2, insufficient qualifications 1/2, conflicting availability 0/1, overlapping shifts 1/2 and multiple workers 2/2. Thirty seeded initial and thirty recovery problems are tested against independent exhaustive enumeration. PostgreSQL integration tests skip unless explicitly configured; Python has no separate formatter/linter configured.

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

## Recovery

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
preparation and final validation. Fresh scheduling duration measures only its solver call.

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
[`docs/ss-002-results.json`](ss-002-results.json), generated by the comparison command.
Recovery and ordinary CP-SAT reached equal coverage in all seven cases and equal
retention in six. In the unaffected case, recovery retained worker A while fresh
CP-SAT selected worker B. Greedy covered only 2/3 positions in the chain; both
CP-SAT approaches covered 3/3. These tiny runs
demonstrate correctness and behaviour, not representative performance benchmarks.

