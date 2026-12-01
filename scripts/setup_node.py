"""Install the pinned Node LTS release locally without changing system packages."""

import hashlib
from pathlib import Path
import platform
import tarfile
import urllib.request

VERSION = "24.23.0"
ROOT = Path(__file__).resolve().parents[1]
arch = {"x86_64": "x64", "aarch64": "arm64"}.get(platform.machine())
if platform.system() != "Linux" or arch is None:
    raise SystemExit("Use an existing Node 24 installation on this platform.")
name = f"node-v{VERSION}-linux-{arch}"
target = ROOT / ".tools" / name
if not target.exists():
    cache = ROOT / ".cache"
    cache.mkdir(exist_ok=True)
    archive = cache / f"{name}.tar.xz"
    base = f"https://nodejs.org/dist/v{VERSION}/"
    checksums = urllib.request.urlopen(base + "SHASUMS256.txt").read().decode()
    expected = next(line.split()[0] for line in checksums.splitlines() if line.endswith(archive.name))
    urllib.request.urlretrieve(base + archive.name, archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
        raise SystemExit("Node archive checksum mismatch")
    target.parent.mkdir(exist_ok=True)
    with tarfile.open(archive) as source:
        source.extractall(target.parent, filter="data")
link = ROOT / ".tools" / "node"
if not link.exists():
    link.symlink_to(target.name)
print(f'export PATH="{link}/bin:$PATH"')
