"""Run real browser tests against an owned, disposable PostgreSQL/API/Vite stack."""

import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.error import URLError
from urllib.request import urlopen
from uuid import uuid4

import psycopg


def unused_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_http(url: str, process: subprocess.Popen) -> None:
    deadline = time.monotonic() + 30
    while process.poll() is None and time.monotonic() < deadline:
        try:
            with urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except (URLError, TimeoutError):
            pass
        time.sleep(0.2)
    raise RuntimeError(f"local service did not become ready: {url}; see .cache/browser-stack.log")


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    node = root / ".tools/node/bin"
    if not (node / "node").is_file():
        raise RuntimeError("run python3 scripts/setup_node.py first")
    if not shutil.which("podman") or subprocess.check_output(
        ["podman", "info", "--format", "{{.Host.Security.Rootless}}"], text=True
    ).strip() != "true":
        raise RuntimeError("rootless Podman is required")
    cache = root / ".cache"
    cache.mkdir(exist_ok=True)
    name = "shift-solver-browser-" + uuid4().hex
    started = False
    processes: list[subprocess.Popen] = []
    # Logs stay ignored and credentials are never included in command arguments or output.
    with TemporaryDirectory(prefix="browser-stack-", dir=cache) as directory, (cache / "browser-stack.log").open("w") as log:
        password = secrets.token_urlsafe(24)
        config = Path(directory) / "postgres.env"
        config.write_text(f"POSTGRES_USER=shift_solver\nPOSTGRES_DB=shift_solver\nPOSTGRES_PASSWORD={password}\n")
        config.chmod(0o600)
        try:
            subprocess.run(["podman", "run", "--detach", "--name", name, "--env-file", str(config),
                            "--publish", "127.0.0.1::5432", "--tmpfs", "/var/lib/postgresql:rw,size=512m",
                            "docker.io/library/postgres:18"], check=True, capture_output=True)
            started = True
            port = subprocess.check_output(["podman", "port", name, "5432"], text=True).strip().rsplit(":", 1)[1]
            url = f"postgresql://shift_solver:{password}@127.0.0.1:{port}/shift_solver"
            deadline = time.monotonic() + 30
            while True:
                try:
                    with psycopg.connect(url, connect_timeout=1):
                        break
                except psycopg.OperationalError:
                    if time.monotonic() >= deadline:
                        raise RuntimeError("disposable PostgreSQL did not become ready") from None
                    time.sleep(0.2)
            api_port, web_port = unused_port(), unused_port()
            api_url, web_url = f"http://127.0.0.1:{api_port}", f"http://127.0.0.1:{web_port}"
            env = {**os.environ, "DATABASE_URL": url.replace("postgresql://", "postgresql+psycopg://", 1),
                   "PATH": str(node) + os.pathsep + os.environ.get("PATH", ""),
                   "PLAYWRIGHT_BROWSERS_PATH": str(cache / "playwright"),
                   "VITE_API_BASE_URL": "/api",
                   "SHIFT_SOLVER_API_PROXY": api_url, "SHIFT_SOLVER_WEB_URL": web_url,
                   "SHIFT_SOLVER_HTTP_URL": api_url}
            subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=root, env=env, check=True)
            backend = subprocess.Popen([sys.executable, "-m", "uvicorn", "shift_solver.api.application:create_app",
                                        "--factory", "--host", "127.0.0.1", "--port", str(api_port)], cwd=root, env=env, stdout=log, stderr=log)
            processes.append(backend)
            wait_http(api_url + "/ready", backend)
            frontend = subprocess.Popen([str(node / "npm"), "run", "dev", "--", "--port", str(web_port)],
                                        cwd=root / "frontend", env=env, stdout=log, stderr=log)
            processes.append(frontend)
            wait_http(web_url, frontend)
            env["SHIFT_SOLVER_API_PID"] = str(backend.pid)
            print("running Playwright against disposable PostgreSQL, Uvicorn and Vite", flush=True)
            return subprocess.call([str(node / "npm"), "run", "e2e", "--", *sys.argv[1:]], cwd=root / "frontend", env=env)
        finally:
            for process in reversed(processes):
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
            if started:
                subprocess.run(["podman", "rm", "--force", name], check=True, capture_output=True)
            print("removed owned browser stack and temporary database", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
