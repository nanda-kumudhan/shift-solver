# Local development and verification

The packaged quick start is in [README](../README.md). Source development uses
Python 3.13 and Node 24, without replacing system tools. The existing lockfiles
record the tested versions. Run from the repository root:

```bash
uv sync --frozen --extra dev --extra benchmark
python3 scripts/setup_node.py
export PATH="$PWD/.tools/node/bin:$PATH"
(cd frontend && npm ci)
```

If uv is not on PATH, use the existing `.tools/bootstrap/bin/uv`. A fresh machine
needs uv installed by the developer; containers do not require it on the host.
`setup_node.py` downloads a checksummed Node 24.23.0 archive into ignored `.tools`.

## Database and development processes

Create `.env` explicitly with `python3 scripts/configure_local.py`, or preserve and
edit existing settings. Start a private rootless socket as documented in README;
then, in the command terminal:

```bash
export DOCKER_HOST="unix://$PWD/.cache/podman.sock"
podman compose -f compose.yaml -f compose.dev.yaml up -d postgres
set -a
source .env
set +a
.venv/bin/alembic upgrade head
.venv/bin/uvicorn shift_solver.api.application:create_app --factory --host 127.0.0.1 --port 8000
```

In another terminal:

```bash
export PATH="$PWD/.tools/node/bin:$PATH"
cd frontend
npm run dev
```

Open http://127.0.0.1:5173. Vite proxies `/api` to localhost:8000. Set
`SHIFT_SOLVER_API_PROXY` for a different development backend, or `VITE_API_BASE_URL`
in an ignored frontend `.env.local` for an explicitly configured API. Production
images always use the same-origin `/api` proxy. Backend docs directly: localhost:8000/docs.

`.env.example` lists configuration, including body, problem-size, concurrency and
solve-time limits. `DATABASE_URL` is for host processes; `CONTAINER_DATABASE_URL`
uses internal PostgreSQL networking. Never print or commit either populated URL.
The PostgreSQL development override publishes only `127.0.0.1:55432` by default.

## Tests and packaging

```bash
uv sync --frozen --extra dev --extra benchmark
.venv/bin/python scripts/test_postgres.py
(cd frontend && npm run generate:api && npm run format:check && npm run typecheck && npm run lint && npm test && npm run build)
git diff --exit-code -- frontend/openapi.json frontend/src/api/generated.ts
(cd frontend && PLAYWRIGHT_BROWSERS_PATH=../.cache/playwright npx playwright install chromium)
SHIFT_SOLVER_BROWSER_EVIDENCE_DIR="$PWD/.cache/browser-evidence" .venv/bin/python scripts/test_frontend.py
python3 scripts/test_containers.py
uv pip check
(cd frontend && npm ls && npm audit)
python3 scripts/test_package.py
```

The PostgreSQL runner creates a random, isolated container and temporary test
databases, runs all backend tests and removes its own resources. It never uses the
development database. The ordinary browser runner launches PostgreSQL/Uvicorn/Vite;
its negative test deliberately stops only its owned API. Container verification
builds an archive of **committed HEAD**, creates a unique Compose project, runs the
production browser workflow, recreates containers, checks SQL and removes only
that project's volume. Commit release changes before invoking it. The runner prints
recent Compose output on failure. Logs and raw release evidence remain ignored
under `.cache/`.

CI runs `python3 scripts/test_containers.py --engine docker` with the Ubuntu runner's
Docker Compose plugin. The local release command defaults to rootless Podman.
CI also runs Playwright's `--with-deps`. The stress benchmark is outside normal CI.
Local dependency checks and audit tools are useful checks, not comprehensive
application security testing.

## Standalone engine and benchmarks

```bash
.venv/bin/shift-solver examples/full_coverage.json
.venv/bin/shift-solver recover --request examples/recovery/reassignment_chain.json
```

[Engine model, CLI and recovery reference](engine-reference.md) ·
[API contracts and browser behaviour](verification.md#browser-workflows) ·
[Benchmark commands and evidence](benchmarks/README.md)
