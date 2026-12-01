"""Run tests against an owned disposable rootless PostgreSQL container, then remove it."""

import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from uuid import uuid4

import psycopg


def main() -> int:
    if not shutil.which("podman"):
        raise RuntimeError("rootless Podman is required for the disposable PostgreSQL test runner")
    rootless = subprocess.check_output(["podman", "info", "--format", "{{.Host.Security.Rootless}}"], text=True)
    if rootless.strip() != "true":
        raise RuntimeError("run this test command with rootless Podman")
    root = Path(__file__).resolve().parents[1]
    cache = root / ".cache"
    cache.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="postgres-test-", dir=cache) as directory:
        password = secrets.token_urlsafe(24)
        config = Path(directory) / "postgres.env"
        config.write_text(f"POSTGRES_USER=shift_solver\nPOSTGRES_DB=shift_solver\nPOSTGRES_PASSWORD={password}\n")
        config.chmod(0o600)
        name = "shift-solver-test-" + uuid4().hex
        started = False
        try:
            subprocess.run(["podman", "run", "--detach", "--name", name, "--env-file", str(config),
                            "--publish", "127.0.0.1::5432", "--tmpfs", "/var/lib/postgresql:rw,size=512m",
                            "docker.io/library/postgres:18"], check=True, capture_output=True, text=True)
            started = True
            port = subprocess.check_output(["podman", "port", name, "5432"], text=True).strip().rsplit(":", 1)[1]
            native_url = f"postgresql://shift_solver:{password}@127.0.0.1:{port}/shift_solver"
            deadline = time.monotonic() + 30
            while True:
                try:
                    with psycopg.connect(native_url, connect_timeout=1):
                        break
                except psycopg.OperationalError:
                    if time.monotonic() >= deadline:
                        raise RuntimeError("disposable PostgreSQL did not become ready") from None
                    time.sleep(0.2)
            print("running tests against disposable rootless PostgreSQL", flush=True)
            env = {**os.environ, "SHIFT_SOLVER_TEST_DATABASE_URL": native_url.replace("postgresql://", "postgresql+psycopg://", 1)}
            return subprocess.call([sys.executable, "-m", "pytest", *sys.argv[1:]], cwd=root, env=env)
        finally:
            if started:
                subprocess.run(["podman", "rm", "--force", name], check=True, capture_output=True)
                print("removed disposable PostgreSQL container and its temporary data", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
