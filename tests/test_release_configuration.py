import importlib.util
from io import BytesIO
import os
from pathlib import Path
import subprocess
import tarfile
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("configure_local", ROOT / "scripts/configure_local.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_local_configuration_is_private_consistent_and_never_overwritten(tmp_path):
    (tmp_path / ".env.example").write_text((ROOT / ".env.example").read_text())
    target = module.configure(tmp_path)
    values = dict(line.split("=", 1) for line in target.read_text().splitlines() if line and not line.startswith("#"))
    password = values["POSTGRES_PASSWORD"]
    assert len(password) >= 32 and "replace_with" not in password
    assert f":{password}@127.0.0.1:" in values["DATABASE_URL"]
    assert f":{password}@postgres:" in values["CONTAINER_DATABASE_URL"]
    assert os.stat(target).st_mode & 0o777 == 0o600
    before = target.read_bytes()
    with pytest.raises(FileExistsError):
        module.configure(tmp_path)
    assert target.read_bytes() == before


def test_container_startup_error_survives_failed_cleanup(tmp_path, monkeypatch, capsys):
    runner = importlib.util.spec_from_file_location("test_containers", ROOT / "scripts/test_containers.py")
    container_checks = importlib.util.module_from_spec(runner)
    runner.loader.exec_module(container_checks)
    monkeypatch.setattr(container_checks, "__file__", str(tmp_path / "scripts/test_containers.py"))
    node = tmp_path / ".tools/node/bin/node"
    node.parent.mkdir(parents=True)
    node.touch()
    password = "disposable-test-password"
    monkeypatch.setattr(container_checks.secrets, "token_urlsafe", lambda _: password)
    monkeypatch.setattr(container_checks.subprocess, "check_output", lambda *args, **kwargs: "fixture-commit\n")
    sockets = MagicMock()
    sockets.socket.return_value.__enter__.return_value.getsockname.return_value = ("127.0.0.1", 40000)
    monkeypatch.setattr(container_checks, "socket", sockets)

    def run(args, **kwargs):
        if args[:2] == ["git", "archive"]:
            template = b"POSTGRES_PASSWORD=replace_with_a_local_password\n"
            entry = tarfile.TarInfo(".env.example")
            entry.size = len(template)
            with tarfile.open(args[4], "w") as archive:
                archive.addfile(entry, BytesIO(template))
        elif "up" in args:
            kwargs["stderr"].write(f"PostgreSQL failed to start with password {password}\n")
            raise subprocess.CalledProcessError(5, args)
        elif "logs" in args:
            raise subprocess.TimeoutExpired(args, kwargs["timeout"])
        elif "down" in args:
            raise subprocess.CalledProcessError(9, args)

    monkeypatch.setattr(container_checks.subprocess, "run", run)

    with pytest.raises(subprocess.CalledProcessError) as error:
        container_checks.main("docker")

    assert error.value.returncode == 5
    assert any("could not remove the release project" in note for note in error.value.__notes__)
    stderr = capsys.readouterr().err
    assert "could not collect container logs" in stderr
    assert "PostgreSQL failed to start with password [redacted]" in stderr
    assert password not in stderr
