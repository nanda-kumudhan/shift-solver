"""Build distributions and verify the installed CLI outside the source directory."""

import json
from pathlib import Path
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory
import zipfile


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    uv = shutil.which("uv") or str(root / ".tools/bootstrap/bin/uv")
    subprocess.run([uv, "build"], cwd=root, check=True)
    wheel = root / "dist/shift_solver-0.1.0-py3-none-any.whl"
    with tarfile.open(root / "dist/shift_solver-0.1.0.tar.gz") as archive:
        names = archive.getnames()
        assert not any("/node_modules/" in p or "/.venv/" in p or p.endswith("/.env") for p in names)
        for suffix in ("compose.yaml", "frontend/package-lock.json", "containers/backend.Dockerfile",
                       "alembic/versions/0002_add_input_revisions.py"):
            assert any(p.endswith(suffix) for p in names), suffix
    with zipfile.ZipFile(wheel) as archive:
        assert any(p.endswith("licenses/LICENSE") for p in archive.namelist())
    cache = root / ".cache"
    cache.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="installed-package-", dir=cache) as directory:
        work = Path(directory)
        env = work / "venv"
        requirements = work / "requirements.txt"
        subprocess.run([uv, "export", "--frozen", "--no-dev", "--no-emit-project", "--output-file", str(requirements)], cwd=root, check=True, stdout=subprocess.DEVNULL)
        subprocess.run([uv, "venv", "--python", "3.13", str(env)], check=True)
        subprocess.run([uv, "pip", "install", "--python", str(env / "bin/python"), "--require-hashes", "-r", str(requirements)], check=True)
        subprocess.run([uv, "pip", "install", "--python", str(env / "bin/python"), "--no-deps", str(wheel)], check=True)
        subprocess.run([uv, "pip", "check", "--python", str(env / "bin/python")], check=True)
        subprocess.run([str(env / "bin/python"), "-c", "from shift_solver.api.application import create_app; assert create_app().version == '0.1.0'"], cwd=work, check=True)
        for name, arguments, filled in (
            ("initial", [str(root / "examples/full_coverage.json")], 2),
            ("recovery", ["recover", "--request", str(root / "examples/recovery/reassignment_chain.json")], 3),
        ):
            data = json.loads(subprocess.check_output([str(env / "bin/shift-solver"), *arguments], cwd=work, text=True))
            assert data["validation"]["valid"]
            assert data["result"]["coverage"]["filled_positions"] == filled
            assert data["result"]["status"] == "optimal"
            print(f"installed {name} CLI: {filled}/{filled}, optimal, independently valid", flush=True)
    print("verified wheel, source distribution and isolated installed package", flush=True)


if __name__ == "__main__":
    main()
