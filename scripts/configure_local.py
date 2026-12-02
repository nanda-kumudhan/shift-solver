"""Explicitly create private local configuration without overwriting existing settings."""

import os
from pathlib import Path
import secrets


def configure(root: Path) -> Path:
    target = root / ".env"
    settings = (root / ".env.example").read_text().replace(
        "replace_with_a_local_password", secrets.token_urlsafe(32)
    )
    # Exclusive creation also protects against concurrent initialisation.
    with open(target, "x", opener=lambda path, flags: os.open(path, flags, 0o600)) as stream:
        stream.write(settings)
    return target


if __name__ == "__main__":
    try:
        configure(Path(__file__).resolve().parents[1])
    except FileExistsError:
        raise SystemExit(".env already exists; preserve its credentials and edit it explicitly") from None
    print("created private .env; no database records were changed")
