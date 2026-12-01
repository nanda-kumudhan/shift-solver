from importlib.metadata import version
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from uuid import UUID

import httpx
import pytest
from sqlalchemy import text

pytestmark = pytest.mark.integration


def test_real_uvicorn_workflow_restart_and_database_records(db_engine, postgres_url, tmp_path):
    root = Path(__file__).resolve().parents[2]
    result_path = tmp_path / "http-results.json"
    log_path = tmp_path / "uvicorn.log"
    env = {**os.environ, "DATABASE_URL": postgres_url.render_as_string(hide_password=False)}
    process = None
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener, log_path.open("w") as log:
        listener.bind(("127.0.0.1", 0))
        listener.listen(128)
        base_url = f"http://127.0.0.1:{listener.getsockname()[1]}"

        def start():
            process = subprocess.Popen([sys.executable, "-m", "uvicorn", "shift_solver.api.application:create_app",
                "--factory", "--fd", str(listener.fileno()), "--no-access-log"], env=env, cwd=root,
                pass_fds=(listener.fileno(),), stdout=log, stderr=log)
            deadline = time.monotonic() + 20
            with httpx.Client(base_url=base_url, timeout=0.5, trust_env=False) as client:
                while True:
                    if process.poll() is not None:
                        raise RuntimeError("Uvicorn exited before becoming ready")
                    try:
                        if client.get("/ready").status_code == 200:
                            return process
                    except httpx.HTTPError:
                        pass
                    if time.monotonic() >= deadline:
                        process.terminate()
                        process.wait(timeout=10)
                        raise RuntimeError("Uvicorn readiness timed out")
                    time.sleep(0.1)

        try:
            process = start()
            subprocess.run([sys.executable, str(root / "examples" / "http_workflow.py"), "--base-url", base_url,
                            "--output", str(result_path)], check=True, capture_output=True, text=True)
            report = json.loads(result_path.read_text())
            with httpx.Client(base_url=base_url, trust_env=False) as client:
                docs = {path: client.get(path).status_code for path in ("/docs", "/redoc", "/openapi.json")}
                schema = client.get("/openapi.json").json()
            assert set(docs.values()) == {200}
            assert schema["info"]["title"] == "ShiftSolver" and len(schema["paths"]) == 13
            assert all("kind" in schema["components"]["schemas"][name]["required"]
                       for name in ("InitialVersion", "RecoveryVersion"))
            process.terminate()
            process.wait(timeout=10)
            process = start()
            with httpx.Client(base_url=base_url, trust_env=False) as client:
                active = client.get(f"/planning-periods/{report['period_id']}/active-schedule").json()
                old = client.get(f"/schedule-versions/{report['initial_proposal']['id']}").json()
            assert active["id"] == report["recovery_proposal"]["id"]
            assert old["problem"] == report["initial_proposal"]["problem"]
            assert old["result"] == report["initial_proposal"]["result"]
            with db_engine.connect() as connection:
                rows = connection.execute(text("select v.number, v.kind, v.sealed, v.approved_at is not null as approved, "
                    "v.id=p.active_version_id as active from schedule_versions v join planning_periods p on p.id=v.period_id "
                    "where p.id=:id order by v.number"), {"id": UUID(report["period_id"])}).mappings().all()
                revision = connection.execute(text("select input_revision,approval_revision from planning_periods where id=:id"),
                                               {"id": UUID(report["period_id"])}).mappings().one()
            assert len(rows) == 3 and sum(row["active"] for row in rows) == 1
            assert sum(row["approved"] for row in rows) == 2
            report.update({"restart_verified": True, "documentation_http_statuses": docs, "required_version_discriminators": True,
                "openapi_paths": sorted(schema["paths"]), "database_versions": [dict(row) for row in rows],
                "planning_revisions": dict(revision), "dependencies": {name: version(name) for name in ("fastapi", "uvicorn", "httpx")}})
            if destination := os.environ.get("SHIFT_SOLVER_HTTP_REPORT"):
                Path(destination).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        finally:
            if process is not None and process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
