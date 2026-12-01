# SS-005 verification

Implemented and executed locally on Fedora 45 on 1 December 2026. The frontend
uses the existing FastAPI, PostgreSQL and CP-SAT implementation. No public
deployment, real employee data or new scheduling objective was introduced.

## Implementation and code paths

The five pages share `/periods/:periodId/` followed by `overview`, `workers`,
`shifts`, `schedule` or `history`. A `?version=<UUID>` schedule link opens its
immutable snapshot. The URL selects the period; TanStack Query keys include its
identifier. Navigation discards open editor drafts rather than carrying them
onto another page or version.

`App.tsx` supplies navigation, explicit period creation, fictional demo selection,
health/readiness and the overview. `InputsPage.tsx` edits the complete planning
document and captures its revision when opening a dialog. `lib.ts` treats all date
inputs as UTC and splits multi-day intervals at UTC day boundaries.

`SchedulePage.tsx` displays the actual schedule result, weekly intervals, shortages,
history, disruption forms and recovery comparisons. Recovery sources come from
their stored version documents, never current planning inputs. Pair lists, coverage,
retention fractions, proof flags and durations come from the backend. Approval
opens a confirmation dialog and submits the proposal's captured revisions.

The API client uses types generated from the actual OpenAPI schema. Required
`kind` values distinguish initial and recovery results. Queries may be explicitly
refreshed; mutations have automatic retries disabled. Structured error codes and
field details remain visible. A stale revision or approval is never overridden.

Data flows from a form through the typed HTTP client and Vite's local proxy to
FastAPI validation, short persistence transactions and the unchanged solver.
Independent backend validation precedes persistence; approval uses existing
transactional revision checks. The browser does not implement solver constraints
or recompute optimisation claims.

Main additions are `frontend/` (source, generated contracts, lockfile, unit and
browser tests), `scripts/setup_node.py`, `scripts/export_openapi.py` and
`scripts/test_frontend.py`. README, ignore rules and CI were updated. The sole
backend integration change exposes the already-stored immutable `created_at`
through `StoredVersion` and the API metadata, with an integration assertion.
There is no new database migration or Python dependency.

## Toolchain

| Component | Verified version |
| --- | --- |
| Node.js / npm | 24.23.0 LTS / 11.21.3 |
| React / React DOM | 19.3.1 |
| TypeScript | 5.9.3, strict mode |
| Vite / React plugin | 8.4.0 / 6.3.0 |
| Tailwind CSS | 4.3.5 |
| React Router | 7.18.7 |
| TanStack Query | 5.108.4 |
| Lucide | 1.85.0 |
| openapi-typescript | 7.13.0 |
| Vitest / React Testing Library | 5.1.2 / 16.3.3 |
| Playwright | 1.65.1, bundled Chromium 159 |
| ESLint / Prettier | 10.16.0 / 3.10.1 |
| Python / Pytest | 3.13.18 / 9.2.0 |
| FastAPI / Uvicorn / HTTPX | 0.165.0 / 0.55.0 / 0.29.0 |
| OR-Tools / Pydantic | 9.15.6755 / 2.14.4 |
| SQLAlchemy / Alembic / Psycopg | 2.0.58 / 1.20.1 / 3.3.9 |

Node is installed under ignored `.tools/`; Python remains in `.venv`. npm packages
are pinned in `package-lock.json`. TypeScript 5 satisfies the generator's peer
requirements. No host packages or system services were changed.

## Executed checks

| Check | Actual outcome |
| --- | --- |
| Frontend unit/component suite | 29 passed; final run 2.00 s |
| Complete backend suite with real PostgreSQL | 323 passed in 42.25 s, including 61 integration tests |
| Real browser suite | 7 passed in 21.8 s after corrections |
| TypeScript, ESLint, Prettier | Passed |
| Production frontend build | Passed; JS 349.17 kB / 106.70 kB gzip; CSS 12.75 kB / 3.88 kB gzip |
| Clean npm install and dependency tree | `npm ci` and `npm ls` passed |
| npm vulnerability audit | Zero vulnerabilities at execution |
| Python dependency compatibility | All 38 installed packages compatible; frozen sync passed |
| OpenAPI regeneration | No drift in JSON or generated TypeScript |
| Proxy configuration | `.env.local` override loaded and asserted in a temporary repository-local directory |
| Standalone installed CLI | Initial full-coverage example 2/2; recovery chain example 3/3; independent validation valid |

The browser tests use actual rootless PostgreSQL, migrations, Uvicorn, Vite and
Chromium. No API or solver is mocked in these tests. Browser timezone is
Pacific/Auckland while forms and API timestamps remain UTC. Component tests use
mocks only for isolated UI behaviour.

The seven tests verify manual input creation/editing/removal, multiple availability
windows, overnight display, initial generation/approval, partial and complete
absence, a reassignment chain, qualified shortages, multiple simultaneous absences
with reduced availability, revision conflicts, stale approval, unknown outcomes,
keyboard actions, mobile width, browser refresh and actual backend shutdown.
Historical inputs and assignments stay equal after current inputs are renamed or
removed. The source version remains active until explicit recovery approval.

No unexpected console or page errors occurred in the final suite. Only the tests
that deliberately produce conflicts or a stopped backend permit their expected
HTTP 409 or proxy 502 console messages. Temporary processes, PostgreSQL containers
and credentials were removed; existing development databases were not used.

## Actual scheduling outcomes

Complete generation responses and assignment pairs are in
[`ss005-browser-results.json`](ss005-browser-results.json). The original/revised
objects were captured when proposals were generated, before approval; their
recorded `approval_status` therefore remains `proposal`. The tests separately
check the active pointers and historical records following explicit approvals.

| Browser scenario | Original → revised coverage | Retained / removed / added | Direct losses / other displaced | Recovery duration |
| --- | --- | --- | --- | --- |
| Manual workforce with overnight shift | 2/2 → 2/2 | 1 / 1 / 1 | 1 / 0 | 0.003069 s |
| Facilities reassignment chain | 50/50 → 50/50 | 47 / 3 / 3 | 1 / 2 | 0.018828 s |
| Sole secure-area specialist absent | 40/40 → 30/40 | 30 / 10 / 0 | 10 / 0 | 0.008112 s |
| Multiple absences and reduced availability | 50/50 → 48/50 | 47 / 3 / 1 | 3 / 0 | 0.018416 s |

Both optimisation stages returned `optimal` in all four recovered schedules, with
both proof flags true. These are small functional demonstrations, not performance
benchmarks. Independent feasibility validation does not itself prove optimality.
The zero-budget initial solve returned `unknown`, null assignments and null
coverage, and the browser disabled approval instead of presenting an empty success.

In the recorded chain, cleaner 6 was absent on Monday 7 December, 09:00–12:00 UTC:

| Shift | Original worker | Recovered worker |
| --- | --- | --- |
| `mon-am-waste` | cleaner 4 | cleaner 3 |
| `mon-am-windows` | cleaner 5 | cleaner 4 |
| `mon-am-secure` | cleaner 6 | cleaner 5 |

All other 47 assignments were retained. The qualified-shortage run lost ten
secure-area assignments and added none; removal and addition counts need not match.

## Screenshots and corrected defects

Actual screenshots were captured with Playwright and visually inspected:
[overview](screenshots/overview.png), [workers](screenshots/workers.png),
[schedule](screenshots/schedule.png), [recovery](screenshots/recovery.png),
[history](screenshots/history.png) and [mobile](screenshots/mobile.png).
Desktop viewport is 1440×1000; mobile is 390×844. Workers and recovery use complete
table/panel captures; other images capture the actual viewport. Long schedule
tables scroll rather than squeezing interval text into unreadable columns.

Defects discovered and corrected:

- History lacked the API creation timestamp despite storing it in PostgreSQL.
  The metadata now exposes that existing timestamp; approval preserves it.
- React focused hidden inputs before native `showModal()`, leaving focus on the
  close button. Dialogs now focus their first form field after opening.
- A mobile grid's minimum content width expanded the document to 530 pixels.
  Explicit shrinkable grid tracks, constrained selectors and wrapping navigation
  now pass the 390-pixel document-width check.
- Browser Back with an open shift editor carried its state onto Workers and
  crashed while reading worker skills. A failing real-browser regression reproduced
  this; URL-keyed page mounting now discards those drafts, and the regression passes.
- The recovery comparison was beneath the entire assignment table. It now appears
  before that table for practical proposal review.
- Vite proxy configuration initially read only process variables. It now also loads
  `.env.local`; the browser runner explicitly overrides the API base/proxy to keep
  tests isolated from any developer configuration.
- Muted text had a measured 4.40:1 contrast on the grey page background. A darker
  text colour raises this to 4.78:1; the checked green, amber and red status palettes
  exceed 6:1. This is a targeted colour check, not a full accessibility audit.

Test-harness corrections included selecting comboboxes by accessible role rather
than their wrapping label's option text, scoping duplicate history links, waiting
for owned Uvicorn shutdown before testing unavailability, and allowing its expected
proxy 502 only in that negative test. Assertions of actual functionality remained.

## Reproduction and limits

Setup/startup and the complete browser workflow are in the README. The principal
commands executed were:

```bash
python3 scripts/setup_node.py
export PATH="$PWD/.tools/node/bin:$PATH"
cd frontend
npm ci
npm run generate:api
git diff --exit-code -- openapi.json src/api/generated.ts
npm run format:check
npm run typecheck
npm run lint
npm test
npm run build
npm ls --depth=0
npm audit
PLAYWRIGHT_BROWSERS_PATH="$PWD/../.cache/playwright" npx playwright install chromium
cd ..
.venv/bin/python scripts/test_frontend.py
.venv/bin/python scripts/test_postgres.py
.tools/bootstrap/bin/uv pip check
.tools/bootstrap/bin/uv sync --frozen --extra dev
.venv/bin/shift-solver examples/full_coverage.json --output .cache/ss005-initial-cli.json
.venv/bin/shift-solver recover --request examples/recovery/reassignment_chain.json --output .cache/ss005-recovery-cli.json
```

Development uses the existing local PostgreSQL/Podman workflow, Alembic,
`uvicorn ... --host 127.0.0.1 --port 8000` and `npm run dev` on localhost 5173.
The automated runner applies migrations and launches these services itself.

There are no execution blockers for the requested local Chromium demonstration.
There is no authentication, public deployment, production packaging, automatic
approval, manual assignment editing or new optimisation objective. Other browser
engines, full screen-reader usability and remote GitHub Actions execution remain
unverified. Synchronous request/disconnection limits and saved-disruption retry
limitations are documented in the README. SS-006 and SS-007 were not started.

Learning exercise: open a worker editor in one tab, update the same period in a
second tab, then save the first draft. Trace the revision through `WorkerEditor`,
`api.update()` and FastAPI's 409 response; explain why approval and history remain safe.
