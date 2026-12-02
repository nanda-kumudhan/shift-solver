import importlib.util
import os
from pathlib import Path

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
