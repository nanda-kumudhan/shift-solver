# SS-007 release verification

Local verification on Fedora 45, 2 December 2026. Release/package version: **0.1.0**.
No remote release, package publication or push was performed by this milestone.
Remote GitHub Actions execution has not been observed.

## Implemented release infrastructure

- Digest-pinned Python 3.13.18 / uv 0.13.10 backend build; frozen runtime dependencies,
  OR-Tools and a non-editable wheel installation. The runtime has no development or
  plotting extras. Existing MIT licensing is included in the package metadata.
- Digest-pinned Node 24.23.0 build with `npm ci`; production assets served by
  Nginx unprivileged 1.30.6 on port 8080. SPA route fallback and same-origin `/api`
  proxying preserve direct navigation. The production build uses `/api`, not Vite's
  localhost backend address. Uvicorn's root path preserves interactive documentation.
- Compose runs PostgreSQL 18.7, one Alembic migration task, backend and frontend.
  Startup checks database health, successful migration completion and API readiness.
  The existing `postgres_data` volume key is preserved. Database and API have no
  published host ports; frontend publication is loopback-only.
- Backend UID 10001 and frontend UID 101, read-only application filesystems, writable
  temporary `/tmp`, dropped capabilities and no-new-privileges. PostgreSQL uses the
  image's normal entry point to initialise its persistent volume and drop privileges.
- Explicit `.env` creation generates a URL-safe password with mode 0600 and refuses
  overwrite. No automatic demo insertion. No credentials are copied into images.
- `compose.dev.yaml` optionally publishes PostgreSQL on loopback for source work.
  No privileged commands, host package changes, system services or socket permissions
  were modified. The private Podman API socket is never mounted into an application.

## Actual checks

| Check | Result |
| --- | --- |
| Complete backend suite | **368 passed in 94.81 s**, including **61 real PostgreSQL/API integration tests**; no skips, failures or test warnings in the final run |
| New configuration regression | Private consistent credentials and overwrite rejection verified |
| New serialisation regression | Worker and shift skills stable across three process hash seeds |
| Focused models/benchmark/recovery tests after correction | **100 passed in 14.50 s** |
| Frontend component tests | **29 passed**, three files; final run 2.96 s |
| TypeScript, ESLint, Prettier | Passed |
| OpenAPI regeneration | No JSON/type drift after the API version correction; required discriminators retained |
| Frontend production build | Passed in 883 ms; JS 349.17 kB / 106.70 kB gzip, CSS 13.03 kB / 3.94 kB gzip |
| Existing real-stack Playwright suite | **7 passed in 41.8 s**, actual PostgreSQL/Uvicorn/Vite, including shortages, conflicts, keyboard use, mobile layout and backend unavailability |
| Clean container browser checks | **2 passed**: production workflow 5.3 s and post-recreation 1.5 s; interactive Swagger rendered and loaded `/api/openapi.json` |
| Python dependency compatibility | **45 installed packages compatible**; isolated runtime **30 packages compatible** |
| npm dependency tree/audit | Tree valid; **zero reported vulnerabilities** |
| Python advisory audit | pip-audit: **44 third-party distributions, zero known advisories**, no skipped distributions |
| Wheel and source distribution | Built successfully; source contains frontend, migrations and containers; no environments/dependencies/private `.env`; wheel contains MIT licence |
| Installed-package smoke tests | New isolated environment, frozen hashed runtime dependencies, outside-source execution: initial **2/2**, recovery **3/3**, both optimal and independently valid; API version 0.1.0 |
| CI workflow | actionlint **1.7.12** passed; equivalent commands executed locally. Remote CI remains unverified |
| Benchmark integrity | All **60** recorded SHA-256 checksums match; no measured file changed |

The container runner archives committed HEAD and explicitly asserts that `.venv`,
`node_modules`, frontend build output and `.env` are absent. It builds through the
actual Compose provider, creates an isolated project/database, and runs Chromium
against the production Nginx origin. Images download their locked dependencies;
host dependencies/assets are not copied into builds. Host Playwright only drives
and asserts browser behaviour.

The browser creates a six-worker, fifty-shift fictional period, generates/approves
an initial result, submits a partial absence and generates a chain recovery. Both
schedules fill **50/50 positions**; recovery retains **47**, removes **3**, adds **3**,
with **1 direct loss**, **2 other displacements** and **4 affected workers**. Both
coverage and retention are proven optimal for this scenario. Initial solver-only
time was **0.004739 s**; end-to-end recovery time was **0.025099 s**, including
both optimisation stages and validation. These are not browser response latencies. The source remains
active before recovery approval, and becomes historical afterwards.

After a complete Compose down/up cycle retaining only its owned named volume,
the browser reopens the historical and active direct routes and refreshes them.
Actual SQL records show **one period, two approved versions, one active pointer,
100 historical assignment rows and migration head 0002**. SQL snapshot/assignment
content hashes are identical across recreation; API snapshots and assignments are
also compared directly. This checks persistence beyond a reused database session.
Raw fictional versions, statuses, durations, image IDs, runtime settings and SQL
checks are retained in [ss007-container-results.json](ss007-container-results.json).

## Defects found and corrected

1. API advertised 0.4.0 while Python and frontend packages were 0.1.0. It now reads
   installed package metadata, with an API assertion and regenerated OpenAPI.
2. Cross-process skill-set JSON ordering changed after API restart. A failing
   three-hash-seed regression preceded sorted JSON field serialisers. Domain sets,
   eligibility, objective sequencing and solver settings are unchanged. Existing
   benchmark canonicalisation already sorted these sets; no benchmark rerun needed.
3. Concurrent ordinary/release browser runs shared Playwright artefact paths and
   deleted each other's trace files. Release artefacts/report now have isolated paths.
4. The backend-loss test reused a keep-alive connection while Uvicorn drained it,
   inadvertently keeping the dying server available to the polling client. Its
   probe now requests `Connection: close`; all existing assertions remain.
5. Swagger HTML behind `/api` referenced unprefixed `/openapi.json`. An actual old
   image reproduced the missing prefix. Container Uvicorn now sets `/api` as root
   path, and release Playwright opens the interactive docs and checks schema loading.
6. Initial helper implementation used `Path.open(opener=...)`, unsupported by Python.
   The configuration test caught it; built-in `open` now provides exclusive mode-0600
   creation. The version fix also initially shadowed a local function name; its API
   tests caught that before the first commit. Both corrections were rerun successfully.

## Warnings, security review and limits

Podman's direct OCI build warns that image `HEALTHCHECK` metadata is ignored. Compose
therefore defines the runtime checks explicitly; real container health was inspected.
Use `podman build --format docker` if building an image alone and relying on its
embedded health check. Rootless Podman also reported an inherited OOM-score adjustment
warning; no privilege or cgroup settings were changed. Playwright emitted the benign
NO_COLOR/FORCE_COLOR warning. Setuptools warned that excluded cache-file patterns
were absent; distribution contents were inspected. pip-audit warned about unhashed
pinned audit input; audit queries used actual installed versions without resolution,
while installation/build used hashed uv locks.

Tracked-path and pattern review found no private environment files, dependencies,
caches, private keys or live credentials. Password matches were placeholders,
explicitly dummy negative-test values or runtime environment-variable construction.
There are no tracked files above 2 MB. Benchmark evidence (~3.3 MB total) and genuine
screenshots (~636 kB total) remain intentional documentation. Author/licence metadata
is retained; workforce records are fictional. No history was rewritten.

These checks do not establish comprehensive application security. Base-image OS
vulnerability scanning, cross-architecture execution and remote CI execution have
not been verified. This remains an unauthenticated local demonstration. API requests
are synchronous and bounded; Docker-style Compose is a single-instance local workflow,
not a production migration coordinator. Interactive docs use FastAPI's upstream CDN
assets and need network access to load them.

SS-006 evidence is unchanged: **111 completed comparisons = 9 smoke + 90 standard +
12 repeated**, with four blocked stress cases. Standard used seeds 0–4 and six
recorded disruption modes per size. Only 62/90 standard comparisons returned three
valid schedules: completion records all outcomes, including unknowns. Equal-coverage mean retention was **63.64% →
90.03%** (10/20) and **32.69% → 92.72%** (30/100). Large fresh CP-SAT was unknown in
28/30; recovery returned feasible survivor fallbacks without coverage proofs and
lost coverage against greedy in 22/30. Stress completed no recovery comparisons.
Solver-only timing, end-to-end algorithm timing and HTTP/browser latency remain
distinct. See [full results, p95 method and threats to validity](../benchmarks/README.md).

## Reproduction and code review

Exact clean startup commands are in [README](../../README.md#quick-start-local-containers).
Verification commands and their isolation/cleanup semantics are in
[development](../development.md). Main executed commands:

```bash
uv sync --frozen --extra dev --extra benchmark
.venv/bin/python scripts/test_postgres.py
(cd frontend && npm run generate:api && npm run format:check && npm run typecheck && npm run lint && npm test && npm run build)
SHIFT_SOLVER_BROWSER_EVIDENCE_DIR="$PWD/.cache/browser-evidence" .venv/bin/python scripts/test_frontend.py
python3 scripts/test_containers.py
python3 scripts/test_package.py
uv pip check
(cd frontend && npm ls && npm audit --json)
uv pip freeze --exclude-editable > .cache/audit-requirements.txt
uvx pip-audit -r .cache/audit-requirements.txt --no-deps --disable-pip --format json
.tools/actionlint/actionlint -shellcheck= -pyflakes= .github/workflows/tests.yml
git diff --check
```

Review `containers/`, `compose.yaml`, `scripts/configure_local.py`,
`scripts/test_containers.py`, `scripts/test_package.py` and the release browser spec.
The existing engine/persistence architecture is explained in
[architecture](../architecture.md); [interview notes](../interview.md) include a
small independent exercise. Local commits and exact source/image identities are
recorded with the release evidence and Git history. No additional milestone started.


## Local commits and CV wording

- `073bd9e` — package the local application with compose
- `68e0de7` — keep skill responses stable across api restarts
- `631e589` — verify browser and installed release workflows
- `2758d55` — serve interactive api docs through the proxy

The final documentation-only commit is visible in Git history. Container evidence
identifies the exact runtime commit `2758d55d4f79ae536475324cf7cd7d774055ae67`;
no application code changed after that verification.

Defensible CV bullets, retaining their conditions:

- Implemented OR-Tools CP-SAT scheduling and two-stage disruption recovery; in 30
  synthetic 30-worker/100-shift comparisons at matched coverage and 5-second budgets,
  mean assignment retention was 92.72% versus 32.69% for fresh CP-SAT.
- Implemented immutable PostgreSQL schedule versions and revision-protected,
  transactional approval, verified by 368 backend tests including 61 real
  PostgreSQL/API integration tests and seven real-stack browser workflows.
- Packaged a React/FastAPI/PostgreSQL MVP with non-root application containers,
  migration-gated startup and same-origin API proxying; verified a 50-position
  reassignment-chain recovery and unchanged historical data after container recreation.
