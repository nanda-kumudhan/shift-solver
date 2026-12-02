# Recorded local verification

These are measurements from the browser and release checks on Fedora 45, 1–2 December 2026. They predate the documentation cleanup. Remote GitHub Actions execution was not observed. Current commands and isolation rules are in [development.md](development.md).

## Release checks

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

The release container runner builds an archive of committed HEAD without environments, credentials or generated assets. It creates a unique Compose project, uses the production Nginx origin and removes only its own resources. Images install their locked dependencies; host Playwright drives Chromium.

The chain demonstration filled 50/50 positions before and after absence, retaining 47 assignments, removing three and adding three. There was one direct loss, two displaced assignments and four affected workers. Both proof flags were true. Initial solver time was 0.004739 s; recovery including preparation/validation was 0.025099 s. Neither measures HTTP/browser latency.

After container recreation, SQL showed one period, two approved versions, one active pointer, 100 historical assignments and migration head 0002. Content hashes and API snapshots matched across recreation. [Raw container evidence](releases/ss007-container-results.json) retains source commit `2758d55d4f79ae536475324cf7cd7d774055ae67`, image IDs, settings, fictional versions, statuses and SQL checks.

## Browser workflows

The earlier source-stack suite used disposable PostgreSQL, migrations, Uvicorn, Vite and Chromium with Pacific/Auckland browser time; form/API times remained UTC. Its seven tests covered editing, multiple availability windows, overnight display, initial/recovery approval, absences, shortages, revision conflicts, unknown outcomes, keyboard use, mobile layout, refresh and backend shutdown. Component tests use mocks; these browser workflows do not.

| Browser scenario |Original → revised coverage | Retained / removed / added | Direct losses / other displaced | Recovery duration |
| --- | --- | --- | --- | --- |
| Manual workforce with overnight shift | 2/2 → 2/2 | 1 / 1 / 1 | 1 / 0 | 0.003069 s |
| Facilities reassignment chain | 50/50 → 50/50 | 47 / 3 / 3 | 1 / 2 | 0.018828 s |
| Sole secure-area specialist absent | 40/40 → 30/40 | 30 / 10 / 0 | 10 / 0 | 0.008112 s |
| Multiple absences and reduced availability | 50/50 → 48/50 | 47 / 3 / 1 | 3 / 0 | 0.018416 s |

Both optimisation stages were optimal for these small recovered schedules. They are functional demonstrations, not workload benchmarks. The zero-budget initial result was unknown with null assignments/coverage and no approval action. Snapshots were captured while still proposals; tests separately verified approved pointers and unchanged historical inputs after current inputs were edited.

[Raw browser responses](ss005-browser-results.json) preserve complete original/revised assignments, proof flags and durations. Genuine screenshots remain under `screenshots/`: [schedule](screenshots/schedule.png), [recovery](screenshots/recovery.png), [overview](screenshots/overview.png), [workers](screenshots/workers.png), [history](screenshots/history.png), [mobile](screenshots/mobile.png). Desktop captures used 1440×1000; mobile used 390×844.

In the recorded chain, cleaner 6 was absent on Monday 09:00–12:00 UTC. Waste moved from cleaner 4 to 3, windows from 5 to 4 and secure from 6 to 5; the other 47 assignments stayed unchanged. The qualified-shortage case lost ten secure-area assignments and added none.

## Relevant corrections

- API version now comes from package metadata (0.1.0); generated OpenAPI is checked for drift. Uvicorn's `/api` root path preserves Swagger schema links behind Nginx.
- Sorted skill JSON is stable across process hash seeds. Domain sets and solver behaviour did not change; benchmark canonicalisation already sorted these sets.
- Input revisions are captured when editors open, and navigation discards drafts. Historical snapshots preserve creation times and source inputs. Stale edits/approvals return conflicts.
- Dialog focus runs after `showModal()`; shrinkable grids and wrapping controls keep the mobile document within its viewport. Checked text contrast was corrected, but no full accessibility audit is claimed.
- Browser runners have separate artefact paths. The backend-loss probe closes keep-alive connections so shutdown can finish. Configuration creation uses exclusive mode-0600 `open` and refuses overwrite.

## Limits

Only local Chromium desktop/mobile viewport behaviour was verified. Other engines, full screen-reader use, cross-architecture builds, base-image vulnerability scanning and remote CI remain unverified. Recorded dependency audits describe their execution date, not a continuing security guarantee.

Compose supplies health checks because Podman's OCI build ignores image health metadata. Interactive API docs load upstream CDN assets and require network access. Synchronous requests can outlive browser disconnection; refresh before retrying an uncertain mutation. A saved disruption can remain after its recovery request fails; there is no disruption browsing/retry screen. Input edits require a new initial approval before recovery. History is fetched in pages of 100 but rendered together.

The application is unauthenticated and local. It does not add automatic approval, manual assignment editing, payroll or legal-compliance checking. [Benchmark evidence](benchmarks/README.md) covers synthetic engine workloads separately from browser/database behaviour.
