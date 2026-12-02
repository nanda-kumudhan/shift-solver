# Architecture

ShiftSolver is one application with a separate computational core. It uses a local
browser/API/database deployment; it has no background queue or external service.

```mermaid
flowchart TB
    UI[React pages · TanStack Query] --> Client[Typed HTTP client]
    Contract[FastAPI OpenAPI → generated TypeScript] -. types .-> Client
    Client --> Nginx[Nginx: SPA routes and /api proxy]
    Nginx --> API[FastAPI synchronous request handlers]
    API --> Solver[Scheduling / two-stage recovery]
    Solver --> CP[OR-Tools CP-SAT]
    Solver --> Check[Independent Python validators]
    API --> Persistence[SQLAlchemy persistence functions]
    Persistence --> DB[(PostgreSQL inputs and immutable versions)]
    Migrate[Alembic one-shot container] --> DB
```

## Scheduling and recovery

[`models.py`](../src/shift_solver/models.py) validates unique worker/shift identifiers,
whole-minute UTC intervals, skills and staffing requirements. Endpoints are
half-open: adjacent shifts can touch without overlapping. The reusable engine has
no SQLAlchemy, HTTP or frontend dependency.

[`solver.py`](../src/shift_solver/solver.py) creates a binary decision for each
eligible worker–shift pair. It excludes unavailable or unqualified workers, then
adds non-overlap, working-minute and staffing-ceiling constraints. Maximising the
sum of decisions maximises filled staffing positions, including shifts requiring
several workers. An empty or partly filled schedule can still be valid.

[`recovery.py`](../src/shift_solver/recovery.py) validates the original schedule and
applies absences/reduced availability to a copy. It first removes directly invalid
original assignments to obtain a feasible fallback. The coverage stage uses the
same model builder as ordinary scheduling. The retention stage fixes achieved
coverage and maximises decisions corresponding to original pairs. Hints carry the
best available assignment into this stage; they do not impose extra constraints.
Both stages share one monotonic budget, including construction and validation.

If coverage is unproven, retention can only be proven at the achieved coverage.
If a stage fails, the best independently validated feasible candidate survives.
`coverage_proven_optimal` and `retention_proven_optimal` express separate claims.
An unknown CP-SAT status is not infeasibility. Model construction and Python work
can overrun a solve budget; the benchmark report records this limitation.

[`validation.py`](../src/shift_solver/validation.py) checks assignments directly
against domain rules, without reading CP-SAT constraints.
[`recovery_validation.py`](../src/shift_solver/recovery_validation.py) independently
checks both schedules and pair-set metrics: retained is the intersection, removed
is original minus revised, added is revised minus original. Direct losses are
original pairs invalidated by the disruption; displaced pairs are other removed
original pairs. These counts need not balance. Validation cannot prove optimality.

## HTTP, state and approval

[`api/application.py`](../src/shift_solver/api/application.py) uses synchronous
FastAPI handlers in worker threads. A semaphore bounds concurrent solvers, input
sizes and requested solve time are limited, and transactions close before CPU work.
Validated results are persisted afterwards; stale revisions prevent their approval.
`/health` is process health; `/ready` checks database connectivity and migration head.

[`persistence.py`](../src/shift_solver/persistence.py) has explicit caller-owned
transactions. Planning inputs are relational workers, availability and shifts.
Each version also stores immutable problem/result snapshots and recovery lineage.
Historical display reads those snapshots, so renaming/removing current workers does
not change a prior schedule. Database triggers protect sealed version content.

Approval locks the planning-period row (`SELECT ... FOR UPDATE`), checks expected
input and approval revisions plus recovery source lineage, marks the proposal
approved and advances the single `active_version_id` pointer. Its composite foreign
key guarantees that the pointer belongs to the same period. Concurrent approvals
serialize; the loser receives a conflict rather than replacing a newer schedule.
Previous approved timestamps remain intact. Initial proposals are also revision
protected. Failed persistence or approval rolls back the transaction.

[`frontend/src/api/client.ts`](../frontend/src/api/client.ts) consumes types generated
from real OpenAPI, including the required `kind` discriminator. Query keys include
the period. Mutations have no automatic retry. UTC form conversion is explicit;
historical comparisons use source snapshots. Approval requires confirmation, and
409 conflicts require a refresh rather than an automatic overwrite.

## Containers and trade-offs

[`compose.yaml`](../compose.yaml) runs PostgreSQL, one migration task, backend and
frontend. Startup waits for PostgreSQL, migration completion and API readiness.
Only Nginx is published on loopback. It serves client routes and proxies `/api` on
the same origin. Uvicorn receives `--root-path /api` so interactive OpenAPI
documentation uses the same proxy prefix. The database volume survives container recreation. Compose is a
single-instance local workflow: do not run competing migration jobs against the
same database or treat this as an orchestrated production deployment.

Pinned base-image digests, frozen uv and npm locks make builds repeatable. Backend
and frontend use separate build/runtime stages, non-root runtime users, read-only
application filesystems, temporary `/tmp`, dropped capabilities and no socket mount.
A private host Podman API socket is only for Compose commands. No credentials are
copied into images. `.env` is explicit local configuration, not a secret vault.

Synchronous requests keep this portfolio project understandable but tie up worker
capacity and require a sufficiently long proxy timeout. There is no authentication,
job queue, cancellation API, fairness objective or production hardening. Benchmark
results motivate reporting large-instance limitations rather than adding speculative
infrastructure.

Review exercise: enumerate feasible assignments for one tiny example, then compare coverage and retained pairs after an absence with the CLI result.
