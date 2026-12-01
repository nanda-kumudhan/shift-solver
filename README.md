# ShiftSolver

A small workforce scheduling engine using fictional worker data. Domain models are in `models.py`;
`validation.py` checks schedules independently of any solver and recalculates
coverage and shortages. Invalid schedules receive errors rather than coverage
that counts illegal assignments. `baseline.py` provides a simple first-fit greedy
reference; it produces valid schedules but does not guarantee maximum coverage.

`solver.solve_schedule(problem, time_limit_seconds=10)` maximises the number of
filled worker positions with OR-Tools CP-SAT. Only qualified workers available
for the entire shift have binary decision variables. Constraints prevent worker
overlaps, excess working minutes and overstaffing. Multiple workers can cover a
shift, and shortages are allowed. There are no preference or fairness objectives.
The returned schedule is a proposal; this engine does not approve or persist it.

Results distinguish `optimal`, `feasible`, `infeasible`, `invalid` and `unknown`.
Only the first two have assignments, coverage and per-shift shortages. The others
have `null` schedule outputs, rather than fabricated coverage. A valid scheduling
problem always permits an empty schedule, so ordinary shortages do not make it
infeasible. A zero-second time limit can produce `unknown`. The reported duration
measures the solver call, excluding model construction; the time limit applies to
CP-SAT search and is not a strict end-to-end deadline. Call
`validation.validate_result(problem, result)` to verify any returned schedule.

Python 3.13 is used for OR-Tools wheel compatibility. With uv available:

```bash
export UV_PYTHON_INSTALL_DIR="$PWD/.tools/python"
export UV_PYTHON_BIN_DIR="$PWD/.tools/bin"
export UV_CACHE_DIR="$PWD/.cache/uv"
uv python install 3.13
uv sync --frozen --extra dev
.venv/bin/python -m pytest
```

All timestamps require explicit UTC offsets and whole-minute precision. They are
normalised to UTC. Intervals include their start and exclude their end; adjacent
availability intervals are merged. Staffing counts must be positive integers,
and each worker has an explicit non-negative limit in minutes across the problem.
