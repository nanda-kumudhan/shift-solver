# SS-006: synthetic scheduling evaluation

Measured locally on 1 December 2026. This evaluates the standalone computational
engine, not HTTP/browser latency, database throughput or production deployments.
All workforce data is fictional. All results, including unsuccessful pilots and
stress attempts, are retained below.

## Scope and method

The questions are whether recovery preserves assignments at the same coverage,
what extra computation it costs, and where bounded execution stops producing useful
solutions. The existing greedy baseline, constraint builder, CP-SAT search settings,
recovery algorithm and independent validators were unchanged.

For each random problem we generated one CP-SAT original schedule with a separate
20-second budget and independently validated it. All 15 standard originals proved
optimal coverage. Each recorded disruption was applied to that same original.
Greedy, fresh CP-SAT and recovery received identical disrupted problems; compressed
input hashes are recorded for every measured comparison. Algorithm order was
seeded and shuffled. Each call ran in a fresh subprocess, sequentially, without
concurrent application/regression workloads during the performance experiments.

Fresh CP-SAT reuses the original `_build_model()` and `_solve_model()` without
hints or a retention objective. Its five-second soft budget deducts model
construction before search. Recovery uses its unchanged five-second overall budget,
with half the remaining time allocated to coverage and the remainder available for
retention. Unknown primary search skips retention and keeps validated survivors.
Internal validation/transformations are part of recovery's existing computation
cost; they were not removed to improve timings. Greedy has no search-time setting
and is subject to the same external process wall/memory guards.

These soft limits are not strict deadlines: CP-SAT loading, extraction and final
validation can overrun them. A 30-second process wall limit and 2 GiB **address-space**
limit separately bound normal runs; stress used a 20-second process limit. The
overall execution limits stop new algorithm calls; bounded input preparation and
checkpoint writing can add overhead. Results are atomically checkpointed after
each call. A terminated computation never becomes an empty successful schedule.

## Synthetic workloads

| Profile | Workers / shifts | Seeds and disruptions | Completed comparisons / planned | Elapsed |
| --- | --- | --- | --- | --- |
| Smoke plus constructed fixtures | 10/20 plus seven small fixtures | seed 0; single/unaffected; seven existing requests | 9/9 | 13.00 s |
| Standard | 10/20, 30/100, 100/300 | seeds 0–4 at every size; six disruption modes | 90/90 | 646.24 s |
| Repeated/higher severity | 30/100 | seeds 0,1; multiple/unaffected; three repeats each | 12/12 | 28.70 s |
| Stress attempt | 250/1,000 | seeds 0,1; multiple/unaffected planned | 0/4; four blocked | 40.18 s |

The main evaluation completed **111 comparisons** and recorded **four blocked
stress comparisons**. A comparison means three algorithm calls; it does not
necessarily mean three schedules were returned. Standard completed all 270 calls,
but 28 fresh calls returned unknown, leaving 62 cases with three valid schedules.
There were 242 valid rescheduling outputs plus 15 valid originals in standard,
and **zero invalid schedules**. The smoke and repeated profiles returned another
63 valid rescheduling outputs and three valid originals.

The generator uses a fixed UTC origin, 4 January 2027. Standard horizons are seven
days; stress is fourteen. Duties last 180 minutes, require one or two workers and
one of floor, washroom, glass or secure qualifications. Even seeds 0,2,4 use fully
qualified/available workers and a horizon limit of `days*480` minutes. Odd seeds
1,3 use 0.6 ordinary-skill probability, 0.08 secure-skill probability, 0.25 secure
demand, 0.75 daily availability probability, `days*240` working minutes and 0.3
probability of an overlapping 11:00 duty instead of the ordinary 09:00/13:00 slots.
Availability windows are 08:00–20:00 UTC on selected days. The per-day configuration
value scales the horizon limit; it does not introduce a daily working-hours rule.
An "easy" regime describes availability/qualifications, not computational ease or
a guarantee of full coverage. Random concurrent demand can still exceed capacity.

Disruption modes are single whole-horizon absence, multiple whole-horizon absences,
partial absence over half a selected assigned duty, removal of an availability
window, absence targeting the least-supported assigned qualification, and absence
outside all shift times. Multiple/partial/reduced modes select 20% of the workforce
(rounded up) from actually assigned workers. The repeated profile increases this
to 40%. Seeds and exact intervals are stored; empty original schedules explicitly
produce no-impact disruptions.

The seven existing JSON fixtures are deliberately constructed correctness cases,
including a reassignment chain and unavoidable shortage. They are separate from
random generation and are not pooled into standard performance statistics.

## Hardware, software and timing scopes

Main performance code: **`468a638b76d0c58c72c1c16d76213ba332845279`**, clean at
experiment start. The later reporting/metadata correction did not change generated
problems, solver code or measured outcomes. Every manifest records its actual Git
revision and dirty-tree flag; exploratory pilots are labelled as such.

| Setting | Recorded value |
| --- | --- |
| CPU | Intel Core i7-8665U @ 1.90 GHz; 8 logical CPUs |
| Memory at standard start | 16,002,720 KiB total; 9,262,844 KiB available |
| OS | Fedora Linux 45, Workstation Edition |
| Python / OR-Tools / Pydantic | 3.13.18 / 9.15.6755 / 2.14.4 |
| Plotting | Optional Matplotlib 3.11.2, non-interactive Agg backend |
| Solver settings | One CP-SAT worker, random seed 0; existing defaults otherwise |
| Library threads | `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1` |
| Comparison / original budgets | 5 s / 20 s; recovery coverage fraction 0.5 |
| Standard overall bound | 900 s; completed in 646.24 s |

`solve_seconds` surrounds CP-SAT calls, including presolve. Recovery adds both
stage-call durations. `algorithm_seconds` measures function-level computation,
including model/result construction and the engine's internal validation.
Fresh model construction is also timed directly; recovery's non-search residual
combines construction, validation and result work. Common preparation and the
additional independent audit have separate durations. `process_seconds` includes
cold interpreter/import/input/output overhead. `cpu_seconds` uses process CPU time;
other durations use monotonic `perf_counter`. Peak RSS is observed in the worker
before output serialisation and includes imports/input/audit overhead.

Maximum observed completed-call RSS in standard was 477.94 MiB for fresh CP-SAT,
436.32 MiB for recovery and 105.91 MiB for greedy at large size. These observations
are not the address-space cap and do not measure terminated stress workers' peaks.

## Results

Mean staffing coverage among valid schedules, with sample counts G/F/R:

| Size / regime | Greedy | Fresh CP-SAT | Recovery | Valid n G/F/R |
| --- | --- | --- | --- | --- |
| Small / easy | 100.00% | 100.00% | 100.00% | 18/18/18 |
| Small / constrained | 77.38% | 78.68% | 78.68% | 12/12/12 |
| Medium / easy | 100.00% | 100.00% | 100.00% | 18/18/18 |
| Medium / constrained | 79.66% | 82.87% | 82.87% | 12/12/12 |
| Large / easy | 100.00% | No schedule | 94.70% | 18/0/18 |
| Large / constrained | 84.72% | 81.75% | 81.52% | 12/2/12 |

The last row's different sample counts prevent a direct aggregate quality ranking.
The two returned fresh schedules are not representative of its ten unknown cases.
Missing schedules are never counted as zero coverage. Full min/max, mean/median
quality and per-regime timing statistics are in [the generated tables](standard/tables.md).

![Mean staffing coverage and returned-schedule counts](standard/charts/coverage.png)

At **equal coverage**, recovery versus fresh CP-SAT:

| Size | Matched pairs | Mean retained, fresh → recovery | Retention wins / ties / losses |
| --- | --- | --- | --- |
| Small | 30 | 63.64% → 90.03% | 24 / 6 / 0 |
| Medium | 30 | 32.69% → 92.72% | 25 / 5 / 0 |
| Large | 0 | No matched comparison | Not applicable |

Versus greedy, matched coverage occurred in 25 small, 18 medium and three large
cases; recovery retained more assignments in those matched cases. The three large
ties in coverage were easy, unaffected cases using the survivor fallback, not
evidence that large recovery optimisation completed. Standard unaffected fresh
runs matched recovery's retention at small/medium sizes. The constructed unaffected
fixture showed a one-assignment retention benefit; neither observation was omitted.

![Retention only among equal-coverage valid pairs](standard/charts/retention.png)

Completed-call algorithm runtime, **median / p95 seconds**, n=30 calls per cell:

| Size | Greedy | Fresh CP-SAT | Recovery |
| --- | --- | --- | --- |
| Small | 0.003781 / 0.005955 | 0.015635 / 0.020535 | 0.032474 / 0.043124 |
| Medium | 0.162665 / 0.314643 | 0.495853 / 0.619850 | 1.005259 / 1.382561 |
| Large | 3.648562 / 7.113827 | 5.004691 / 5.226217 | 3.936349 / 4.402448 |

These rows use the declared three-easy/two-constrained seed mix at each size.
They do not pool different sizes. Large fresh timing includes 28 unknown calls;
all large recovery calls returned unproven survivor fallbacks. Their shorter
runtime is not a successful optimisation speedup. The percentile is type 7:
sort n observations and interpolate at `(n-1)*0.95`. These are descriptive
percentiles, not confidence bounds or service-level guarantees.

Coverage is filled/required positions, or 1 with no required positions. Retention
is retained/original pairs, or 1 with an empty original schedule. Empty statistical
samples are null/"—", not zero. Removed and added counts are independent set
differences and need not balance. Direct losses are original pairs made unavailable;
other displaced pairs are removals excluding those direct losses.

![Algorithm runtime with per-regime sample counts](standard/charts/runtime.png)

### Underperformance and outcomes

At large size recovery lost coverage to greedy in **22/30** cases, tied in three
and beat it in five. It lost coverage in both cases where fresh returned a valid
schedule; the other 28 pairs are unavailable, not wins. For `large-s1-multiple`,
461 positions were required, the original filled 402 and disruption left 281
survivors. Greedy filled 369, fresh proved 374, and recovery returned the 281
survivors. Its 281 retained assignments cannot be claimed as a retention improvement
over fresh because coverage differs. For `large-s0-multiple`, greedy filled all
449 positions while recovery left 96 shortages and fresh returned unknown.

At small/medium sizes recovery and fresh always tied coverage. Greedy tied recovery
in 25/30 small and 18/30 medium cases, losing coverage in the remaining cases.
Recovery's higher retention costs additional computation: it was slower than fresh
at both smaller sizes. No universal speed or quality improvement is claimed.

| Size | Fresh coverage proof | Fresh unknown overall | Recovery coverage/retention proof | Recovery primary unknown / secondary not run |
| --- | --- | --- | --- | --- |
| Small | 30/30 | 0/30 | 30/30, 30/30 | 0/30, 0/30 |
| Medium | 30/30 | 0/30 | 30/30, 30/30 | 0/30, 0/30 |
| Large | 2/30 | 28/30 | 0/30, 0/30 | 30/30, 30/30 |

Greedy reports feasibility without proof flags. All large recovery overall statuses
were feasible, despite unknown primary searches. Retention proof, when present,
is conditional on returned coverage. Stage counts are also stored in
[tables.stages.json](standard/tables.stages.json). No standard process was cancelled
and no result was invalid. The solver binding does not expose an authoritative
termination-reason enum: unproven outcomes are not automatically labelled timeouts.
Recorded allotted stage limits, observed budget exhaustion and unknown counts are
reported separately from definite external wall cancellations.

![Overall status counts](standard/charts/outcomes.png)
![Shortages by disruption type and workload](standard/charts/shortages.png)

The repeated medium experiment used the exact same originals as standard, with
three measurements each for two seeds and two disruption types. Its 40% absence
sets contained the corresponding 20% sets (12 versus six workers). In the constrained
seed-1 multiple-absence case the proven optimum fell from 118 to 106 filled
positions; greedy filled 110 and 96 respectively. Both CP-SAT methods reached 106
in all three repeated high-severity calls. Repeats are not additional independent
seeds and are not pooled into the standard summaries.

### Stress limitation and pilots

At 250 workers/1,000 shifts, even original generation with the unchanged greedy
baseline exceeded the 20-second process limit for both seeds. Both processes were
terminated; no valid original was returned. All four planned comparison cases
(12 algorithm rows) were therefore explicitly blocked. Fresh/recovery comparisons
at stress size **were not executed**, and no stress quality/proof/runtime claim
is made. Exit status was 1, manifest `finished_with_incomplete`; this is retained
in [stress results](stress/results.json). The attempted stress profile did not
reach its 120-second overall limit; the two cancellations took 40.18 seconds total.
The 2 GiB memory limit was not observed to cause these cancellations.

All exploratory pilots are preserved under [pilots](pilots/): one-second smoke
passed; one-second size pilots blocked both large cases; five-second large original
generation still returned unknown for both seeds; increasing original generation
to twenty seconds produced valid large originals. The standard suite then used
twenty seconds only for originals, with five-second comparison budgets unchanged.
Pilots have their actual revision/dirty-tree metadata and are not pooled into
standard summaries or CV findings.

The shared model uses pairwise overlap constraints. Dense all-qualified workloads
create many eligible pairs and are computationally harder despite straightforward
staffing feasibility. Constraint construction/presolve and greedy's repeated full
validation limit scalability. The current API defaults cap inputs at 50 workers
and 100 shifts; larger measurements here call the standalone engine directly.

## Correctness, defect and evidence integrity

Every returned schedule was independently validated, and recovery/change metrics
were recalculated from assignment pairs. The export audit repeats that validation,
checks per-run input hashes and checks CSV/JSON row agreement. No solver or
schedule-validator defect was found. Four new tiny generated recovery problems
match exhaustive lexicographic optima; the existing thirty initial and thirty
recovery enumeration regressions also pass.

An evidence audit found one **benchmark metadata defect**: canonical JSON sorted
the generator's ordered `skills` palette as though it were a worker's unordered
skill set. The last palette entry selects the scarce qualification, so rebuilding
a generator directly from that metadata could produce different problems. A failing
regression reproduced this; **`a8163e2`** fixes configuration ordering while retaining
canonical worker/shift skill sets. No problem snapshot, schedule, timing, constraint
or optimisation result changed. A post-fix small benchmark completed successfully.

All 135 affected archived seeded problem snapshots, including repeated copies and
pilots, were regenerated from their correct configurations and seeds and matched
exactly. `generator-configs.json` in each affected experiment supplies corrected
configuration metadata and verification counts. **Original raw records remain
unchanged**, including their sorted palette field; use the supplement or, preferably,
the exact input request for replay. The main timing experiments were not rerun
because only post-measurement configuration serialisation was affected. Do not
mistake the preserved defective metadata for the authoritative generator settings.

`results.json`, `runs.csv` and `summary.json` retain per-run scalar metrics and
aggregates. `evidence.tar.gz` contains the exact compressed `inputs/` and `raw/`
files, including all assignments, shortages, changes, proof evidence and stage
durations. Its ownership metadata omits host usernames. `audit.json` records
independent rechecks and missing outcomes; `sha256.json` checksums the bundle and
other exported files. The entire retained evidence is approximately 3.2 MB,
including charts. Extract the bundle before following `input_file`/`raw_file` links.
An exact archived-request replay was executed successfully: its input hash matched
the standard run and all three results validated (110/118/118 greedy/fresh/recovery
positions for `medium-s1-multiple`). This and the post-fix smoke are correctness
checks, separate from the performance samples above.

## Reproduction

From the repository root with the existing Python environment:

```bash
.tools/bootstrap/bin/uv sync --frozen --extra dev --extra benchmark
.venv/bin/python -m shift_solver.benchmarks --profile smoke --solve-seconds 5 \
  --initial-seconds 20 --wall-seconds 30 --overall-seconds 120 \
  --requests examples/recovery/*.json --output .cache/ss006-smoke
.venv/bin/python -m shift_solver.benchmarks --profile standard --solve-seconds 5 \
  --initial-seconds 20 --wall-seconds 30 --overall-seconds 900 --output .cache/ss006-standard
.venv/bin/python -m shift_solver.benchmarks --profile standard --sizes medium --seeds 0 1 \
  --modes multiple unaffected --disruption-fraction 0.4 --repeats 3 --solve-seconds 5 \
  --initial-seconds 20 --wall-seconds 30 --overall-seconds 180 --output .cache/ss006-repeated
# Expected incomplete outcome; shell limit affects only this shell and its children:
(ulimit -c 0
 .venv/bin/python -m shift_solver.benchmarks --profile stress --seeds 0 1 \
   --modes multiple unaffected --original-source greedy --solve-seconds 5 \
   --initial-seconds 20 --wall-seconds 20 --overall-seconds 120 --output .cache/ss006-stress)
.venv/bin/python -m shift_solver.benchmarks.plots .cache/ss006-standard/results.json \
  --output .cache/ss006-standard/charts
.venv/bin/python -m shift_solver.benchmarks.report .cache/ss006-standard/results.json \
  --output .cache/ss006-standard/tables.md
# Archive into a new empty destination, never overwrite an existing experiment:
.venv/bin/python scripts/archive_benchmark.py .cache/ss006-standard .cache/ss006-archived
```

Output directories must be empty; choose a new name when rerunning. For exact
original/disruption replay, bypass initial generation:

```bash
mkdir -p .cache/ss006-replay
tar -xzf docs/benchmarks/standard/evidence.tar.gz -C .cache/ss006-replay
.venv/bin/python -m shift_solver.benchmarks --sizes \
  --requests .cache/ss006-replay/inputs/medium-s1-multiple.json.gz \
  --solve-seconds 5 --overall-seconds 60 --output .cache/ss006-replayed-case
```

Regenerating seeds reproduces inputs under the recorded generator/Python version.
Time-limited search, exact assignments and timings need not reproduce across
hardware, OR-Tools versions or background load. Archived original assignments make
paired comparisons independent of new original-generation tie breaks.

## Verification and limits

After the metadata correction, the complete backend suite passed **366 tests**,
including **61 real PostgreSQL/API integration tests** (77.31 seconds). The frontend
passed strict TypeScript, lint, formatting, **29 tests**, production build and npm
dependency/audit checks (zero vulnerabilities). Existing real-stack Playwright
passed **seven tests** in 24.0 seconds. Its new evidence was routed into ignored
`.cache/ss006-browser`, preserving approved SS-005 screenshots/results.

Python dependency compatibility and frozen-lock checks passed. Source/wheel builds
passed; archive contents excluded environments, caches and credentials. An installed
wheel in a separate local environment executed the benchmark chain (greedy 2/3,
fresh/recovery 3/3), and installed benchmark modules were compared against source.
Installed standalone initial and recovery CLIs still validate their 2/2 and 3/3
examples. Temporary application processes, test containers and credentials were
removed; development databases were not accessed or reset. No SS-007 release
packaging, publication or deployment was started.

Key checks executed:

```bash
.venv/bin/python scripts/test_postgres.py
export PATH="$PWD/.tools/node/bin:$PATH"
(cd frontend && npm run typecheck && npm run lint && npm run format:check && npm test && npm run build && npm audit)
SHIFT_SOLVER_BROWSER_EVIDENCE_DIR="$PWD/.cache/ss006-browser" .venv/bin/python scripts/test_frontend.py
.tools/bootstrap/bin/uv pip check
.tools/bootstrap/bin/uv lock --check
.tools/bootstrap/bin/uv build --out-dir .cache/ss006-dist
```

Threats to validity: one laptop, five seeds per standard size, correlated disruption
cases, cold process starts, uncontrolled CPU frequency/background OS activity,
simple synthetic qualification/availability distributions and only one qualification
per generated shift. Multiple-skill constraints remain tested by engine regressions
but are not represented in these random workloads. Availability windows and duty
times use a small fixed template. Summary means weight cases equally; they are not
population estimates. Quality summaries condition on returned schedules, and
censored/incomplete calls are not successful timing observations. No statistical
significance, real-world adoption, employee satisfaction or financial saving is claimed.

The stress limit is an observed execution limitation, not an unverified promise
to complete 250/1,000 scheduling. Other budgets, larger inputs, multi-threaded
search, HTTP performance and production traffic remain unmeasured.

## Defensible CV statements and learning

- Built a reproducible Python evaluation harness comparing three scheduling methods
  across **90 synthetic cases**, five seeds at each of **10/20, 30/100 and 100/300**
  workers/shifts, independently validating every returned schedule and retaining
  unknown/failed outcomes with raw evidence.
- At **30 workers/100 shifts**, two-stage recovery retained **92.72% versus 32.69%**
  of original assignments on average across **30 equal-coverage comparisons** with
  fresh CP-SAT, using five-second budgets on this laptop; it required more runtime.
- Characterised a scalability limit: at **100/300**, recovery lost coverage to greedy
  in **22/30 cases**, while fresh CP-SAT returned unknown in **28/30**; bounded
  **250/1,000** original-generation attempts both exceeded twenty seconds. This
  identifies limitations rather than claiming production-ready scalability.

Review `generate.py` → `runner.py`/`worker.py` → `measure.py` → independent validators
→ `analysis.py`/`report.py`/`plots.py`. The runner supplies isolation and checkpoints;
the measurement layer calls the existing engines; analysis refuses unmatched
retention comparisons. Suggested exercise: replay `large-s1-multiple`, recompute
removed/added pairs from the archived assignments, and explain why its larger
retained count does not make its lower-coverage recovery result better.
