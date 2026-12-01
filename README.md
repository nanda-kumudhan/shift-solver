# ShiftSolver

A small workforce scheduling engine using fictional worker data. SS-001 is being
implemented in tested increments. Domain models are in `models.py`;
`validation.py` checks schedules independently of any solver and recalculates
coverage and shortages. Invalid schedules receive errors rather than coverage
that counts illegal assignments. `baseline.py` provides a simple first-fit greedy
reference; it produces valid schedules but does not guarantee maximum coverage.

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
