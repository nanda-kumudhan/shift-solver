# ShiftSolver

Generate workforce schedules and repair them after unexpected absences. Manage workers
and availability, inspect the weekly calendar, then review and explicitly approve proposals.
The facilities examples use fictional workers.

![Worker-based weekly scheduling calendar](docs/screenshots/schedule.png)

- Qualifications, availability, non-overlap, working-minute limits and multiple staffing positions.
- OR-Tools CP-SAT scheduling with explicit shortages and independent validation.
- Recovery prioritises coverage, then retains original assignments at that coverage.
- Before/after comparison, immutable history and revision-protected approval.

![Recovery changes grouped by affected shift](docs/screenshots/recovery.png)

Python 3.13, OR-Tools, FastAPI, PostgreSQL, SQLAlchemy/Alembic, React, TypeScript,
Vite and Tailwind. The packaged frontend uses Nginx with a same-origin API proxy.

## Run locally

Requires Python 3, rootless Podman and Compose. First build downloads locked dependencies.

```bash
python3 scripts/configure_local.py
mkdir -p .cache
(umask 077; podman system service --time=0 "unix://$PWD/.cache/podman.sock")
```

Keep that terminal open. In another terminal, from this repository:

```bash
export DOCKER_HOST="unix://$PWD/.cache/podman.sock"
podman compose up --build -d --wait
# http://127.0.0.1:8080 · API docs: /api/docs
```

Existing users should preserve `.env`, credentials and the database volume; the helper
refuses overwrite. [Development setup](docs/development.md) covers configuration,
source installation and CLI use. `podman compose down` retains the database.

## Try recovery

1. **New period → Fictional facilities · reassignment chain**. Inspect workers and shifts.
2. Generate a schedule and explicitly approve it. The example fills 50 positions.
3. Inspect Monday morning's spare worker. If the spare is cleaner 4–6, report cleaner 1
   absent on 7 December 2026, 09:00–12:00 UTC; otherwise report cleaner 6 absent.
4. Compare the recovery proposal with its source. Approve it, then inspect both in History.

Proposals never replace approved schedules automatically. All times are UTC. Both
recovery stages share one time budget; feasible results need not be optimal.

## Verify

After [native setup](docs/development.md):

```bash
.venv/bin/python scripts/test_postgres.py
(cd frontend && npm run typecheck && npm run lint && npm test && npm run build)
SHIFT_SOLVER_BROWSER_EVIDENCE_DIR="$PWD/.cache/browser-evidence" .venv/bin/python scripts/test_frontend.py
```

The runners use disposable databases. [Verification notes](docs/verification.md) and
[architecture](docs/architecture.md) describe the checks and approval guarantees.

Across **30 synthetic 30-worker/100-shift comparisons**, with equal coverage and
five-second budgets, mean retention was **92.72% for recovery versus 32.69% for fresh
CP-SAT**. [Evidence, checksums and reproduction](docs/benchmarks/README.md) retain all
111 completed comparisons, including negative results. At 100/300, recovery lost
coverage to greedy in 22/30 cases; stress recovery was blocked by execution limits.

This is an unauthenticated local demonstration, with synchronous bounded solves.
Large instances may return unknown or suboptimal results. No fairness, payroll or
employment-law compliance claims. Keep the service local. [MIT licence](LICENSE).
