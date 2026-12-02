# ShiftSolver

A workforce scheduling application for assigning available, qualified workers to shifts and repairing schedules after absences. It uses fictional facilities data to demonstrate scheduling, recovery, proposal review and persistent history.

## Features

- Worker skills, availability, working-minute limits and shifts with multiple staffing positions.
- OR-Tools CP-SAT scheduling with explicit shortages and independent result validation.
- Recovery that maximises coverage, then maximises original assignment retention at that coverage.
- React input editors, UTC schedules and before/after recovery comparisons.
- Immutable PostgreSQL schedule versions and explicit approval with stale-revision checks.

## Demo

The recorded reassignment chain keeps 50/50 positions filled and retains 47 assignments:

![Approved weekly schedule](docs/screenshots/schedule.png)
![Recovery comparison showing retained, removed and added assignments](docs/screenshots/recovery.png)

## Tech stack

Python 3.13, OR-Tools, FastAPI, Pydantic, SQLAlchemy, Alembic, PostgreSQL, React, TypeScript, Vite, Tailwind CSS and Nginx.

## Getting started

Requires Python 3, rootless Podman and a Compose provider. Images install locked Python/npm dependencies and build the application; no host Python environment or Node installation is needed for this path.

```bash
python3 scripts/configure_local.py
mkdir -p .cache
(umask 077; podman system service --time=0 "unix://$PWD/.cache/podman.sock")
```

Keep that terminal open. From the repository in another terminal:

```bash
export DOCKER_HOST="unix://$PWD/.cache/podman.sock"
podman compose up --build -d --wait
# Open http://127.0.0.1:8080; API docs: /api/docs
```

Configuration creates private local credentials and refuses to overwrite `.env`. Existing users should preserve their credentials and add `CONTAINER_DATABASE_URL` with internal host `postgres` if absent; see [.env.example](.env.example). Keep the existing Compose project name and database volume. `podman compose down` stops the app and preserves data; stop the private socket with Ctrl+C afterwards. Startup does not insert demo records.

For Python 3.13/Node 24 source installation, native startup and configuration, see [development setup](docs/development.md).

## Usage

1. Create a **Fictional facilities · reassignment chain** period and inspect workers/shifts.
2. Generate a schedule, review its coverage/status, then confirm approval.
3. Inspect Monday morning's spare worker. If the spare is cleaner 4–6, report cleaner 1 absent on 7 December 2026, 09:00–12:00 UTC; otherwise report cleaner 6 absent for that interval.
4. Generate recovery and compare assignments. The original stays active until the revised proposal is explicitly approved. Inspect both versions in **History**.

A feasible result does not prove maximum coverage. Coverage and retention have separate proof flags, and retention proof is conditional on the achieved coverage. Both recovery stages share one time budget; shortages are allowed.

The engine also works without a database:

```bash
.venv/bin/shift-solver recover --request examples/recovery/reassignment_chain.json
```

## Testing

After native dependency setup:

```bash
.venv/bin/python -m pytest
.venv/bin/python scripts/test_postgres.py
(cd frontend && npm run format:check && npm run typecheck && npm run lint && npm test && npm run build)
SHIFT_SOLVER_BROWSER_EVIDENCE_DIR="$PWD/.cache/browser-evidence" .venv/bin/python scripts/test_frontend.py
```

PostgreSQL and browser runners create disposable infrastructure. [Verification notes](docs/verification.md) distinguish recorded local results from remote CI; [development commands](docs/development.md) include packaging and container checks.

## Results

| Recorded synthetic workload | Mean assignment retention at equal coverage |
| --- | --- |
| 30 workers / 100 shifts; 30 comparisons; five-second budgets | Recovery 92.72%; fresh CP-SAT 32.69% |

The standard benchmark covers 90 comparisons across five seeds per size. Recovery took more computation at small/medium sizes. See [methodology, raw results and checksums](docs/benchmarks/README.md).

## Limitations

At 100 workers/300 shifts, recovery lost coverage to greedy in 22/30 cases and fresh CP-SAT returned unknown in 28/30. Both 250/1,000 original-generation attempts exceeded their 20-second process limit; no stress recovery comparisons ran. Time-limited feasible results may be suboptimal, and model construction/validation can exceed soft solve budgets.

This is a local, unauthenticated application with synchronous solver requests. API defaults cap inputs at 50 workers/100 shifts. There is no fairness objective, payroll or legal-compliance checking. Use fictional data and keep the service local. [Design notes](docs/architecture.md) explain constraints and approval. Code is [MIT-licensed](LICENSE).
