"""Verify a tracked-file export with disposable Compose resources and real browsers."""

from argparse import ArgumentParser
from collections import deque
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import time
from urllib.request import urlopen
from uuid import uuid4


def main(engine: str) -> None:
    root = Path(__file__).resolve().parents[1]
    cache = root / ".cache"
    cache.mkdir(exist_ok=True)
    node = root / ".tools/node/bin"
    if not (node / "node").is_file():
        raise RuntimeError("run python3 scripts/setup_node.py and npm ci in frontend first")
    if engine == "podman" and subprocess.check_output(
        [engine, "info", "--format", "{{.Host.Security.Rootless}}"], text=True
    ).strip() != "true":
        raise RuntimeError("rootless Podman is required")
    project = "ss007-" + uuid4().hex[:12]
    evidence = cache / "ss007-container-results.json"
    log_path = cache / "ss007-containers.log"
    with TemporaryDirectory(prefix="release-", dir=cache) as directory, log_path.open("w") as log:
        work = Path(directory)
        export = work / "source"
        export.mkdir()
        # An archive of HEAD contains no ignored dependencies, credentials or generated builds.
        archive = work / "source.tar"
        subprocess.run(["git", "archive", "--format=tar", "-o", str(archive), "HEAD"], cwd=root, check=True)
        with tarfile.open(archive) as source:
            source.extractall(export, filter="data")
        assert not any((export / p).exists() for p in (".venv", "frontend/node_modules", "frontend/dist", ".env"))
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
        password = secrets.token_urlsafe(32)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        config = work / "settings.env"
        config.write_text((export / ".env.example").read_text().replace("replace_with_a_local_password", password)
                          + f"\nWEB_PORT={port}\nIMAGE_TAG={project}\n")
        config.chmod(0o600)
        endpoint = work / "podman.sock"
        env = {**os.environ,
               "PATH": str(node) + os.pathsep + os.environ.get("PATH", ""),
               "PLAYWRIGHT_BROWSERS_PATH": str(cache / "playwright"),
               "SHIFT_SOLVER_WEB_URL": f"http://127.0.0.1:{port}",
               "SHIFT_SOLVER_RELEASE_EVIDENCE": str(evidence)}
        compose = [engine, "compose", "--project-name", project, "--env-file", str(config), "-f", str(export / "compose.yaml")]

        def run(args: list[str], timeout: int = 600) -> None:
            subprocess.run(args, cwd=export, env=env, check=True, stdout=log, stderr=log, timeout=timeout)

        service = None
        started = False
        try:
            if engine == "podman":
                # This socket is private to the test and is never mounted into application containers.
                env["DOCKER_HOST"] = "unix://" + str(endpoint)
                previous_umask = os.umask(0o077)
                try:
                    service = subprocess.Popen([engine, "system", "service", "--time=0", env["DOCKER_HOST"]], stdout=log, stderr=log)
                finally:
                    os.umask(previous_umask)
                deadline = time.monotonic() + 15
                while not endpoint.exists():
                    if service.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError("private Podman socket did not start")
                    time.sleep(.1)
            print(f"building clean tracked export {commit[:12]} with {engine} compose", flush=True)
            run(compose + ["version"], timeout=15)
            run(compose + ["config", "--quiet"])
            run(compose + ["build"])
            started = True
            run(compose + ["up", "-d", "--no-build", "--wait", "--wait-timeout", "120"])

            def ready():
                with urlopen(env["SHIFT_SOLVER_WEB_URL"] + "/api/ready", timeout=5) as response:
                    assert response.status == 200

            ready()
            runtime = {}
            for name in ("backend", "frontend", "postgres"):
                container_id = subprocess.check_output(compose + ["ps", "-q", name], cwd=export, env=env, text=True).strip()
                record = json.loads(subprocess.check_output([engine, "inspect", container_id], text=True))[0]
                assert record["State"]["Health"]["Status"] == "healthy"
                if name != "postgres":
                    assert record["Config"]["User"] in ("10001:10001", "101:101")
                    assert record["HostConfig"]["ReadonlyRootfs"]
                bindings = record["HostConfig"].get("PortBindings") or {}
                if name != "frontend":
                    assert not bindings
                else:
                    assert bindings["8080/tcp"][0]["HostIp"] == "127.0.0.1"
                runtime[name] = {"user": record["Config"]["User"], "healthy": True, "published_ports": bindings,
                                 "read_only": record["HostConfig"]["ReadonlyRootfs"]}

            def database_snapshot():
                query = "SELECT json_build_object('snapshots', (SELECT json_object_agg(id, md5(input_snapshot::text || result_snapshot::text)) FROM schedule_versions), 'assignments', (SELECT md5(coalesce(string_agg(version_id::text || ':' || worker_id || ':' || shift_id, ',' ORDER BY version_id, worker_id, shift_id), '')) FROM assignments));"
                return json.loads(subprocess.check_output(compose + ["exec", "-T", "postgres", "psql", "-U", "shift_solver", "-d", "shift_solver", "-Atc", query], cwd=export, env=env, text=True))

            browser = [str(node / "npm"), "run", "e2e", "--", "--config", "playwright.release.config.ts"]
            subprocess.run(browser + ["--grep", "container workflow"], cwd=root / "frontend", env=env, check=True, timeout=180)
            before_restart = database_snapshot()
            # Container recreation preserves the owned named PostgreSQL volume, unlike a process-only restart.
            run(compose + ["down"])
            run(compose + ["up", "-d", "--no-build", "--wait", "--wait-timeout", "120"])
            ready()
            assert database_snapshot() == before_restart, "stored snapshots or assignments changed during recreation"
            subprocess.run(browser + ["--grep", "container restart"], cwd=root / "frontend", env=env, check=True, timeout=120)
            sql = "SELECT json_build_object('periods', (SELECT count(*) FROM planning_periods), 'versions', (SELECT count(*) FROM schedule_versions), 'approved_versions', (SELECT count(*) FROM schedule_versions WHERE approved_at IS NOT NULL), 'active_versions', (SELECT count(*) FROM planning_periods WHERE active_version_id IS NOT NULL), 'assignments', (SELECT count(*) FROM assignments), 'migration', (SELECT version_num FROM alembic_version));"
            records = subprocess.check_output(compose + ["exec", "-T", "postgres", "psql", "-U", "shift_solver", "-d", "shift_solver", "-Atc", sql], cwd=export, env=env, text=True)
            state = json.loads(evidence.read_text())
            state.update(source_commit=commit, database=json.loads(records), clean_tracked_export=True,
                         runtime=runtime, database_content_hashes=before_restart, database_content_unchanged_after_recreation=True,
                         images={name: json.loads(subprocess.check_output([engine, "image", "inspect", f"localhost/shift-solver-{name}:{project}"], text=True))[0]["Id"] for name in ("backend", "frontend")})
            assert state["database"] == {"periods": 1, "versions": 2, "approved_versions": 2, "active_versions": 1, "assignments": 100, "migration": "0002"}
            evidence.write_text(json.dumps(state, indent=2) + "\n")
        finally:
            failure = sys.exception()
            try:
                if started:
                    try:
                        run(compose + ["logs", "--no-color", "--tail", "20"], timeout=30)
                    except (OSError, subprocess.SubprocessError) as log_error:
                        print(f"could not collect container logs: {log_error}", file=sys.stderr)
                    run(compose + ["down", "--volumes", "--remove-orphans"], timeout=60)
            except (OSError, subprocess.SubprocessError) as cleanup_error:
                if failure is None:
                    raise
                failure.add_note(f"could not remove the release project: {cleanup_error}")
            finally:
                if service is not None:
                    service.terminate()
                    try:
                        service.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        service.kill()
                        service.wait()
                if failure is not None or sys.exception() is not None:
                    log.flush()
                    with log_path.open(errors="replace") as output:
                        tail = "".join(deque(output, maxlen=150)).replace(password, "[redacted]")
                    print(f"recent Compose output ({log_path}):\n{tail}", file=sys.stderr)
        print("verified clean images, browser workflow, container recreation and PostgreSQL records", flush=True)
        print("removed the disposable release project and its database volume", flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=("podman", "docker"), default="podman")
    main(parser.parse_args().engine)
