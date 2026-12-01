"""Export the actual FastAPI contract without connecting to a database."""
import json
from pathlib import Path

from shift_solver.api.application import create_app

root = Path(__file__).resolve().parents[1]
target = root / "frontend" / "openapi.json"
target.write_text(json.dumps(create_app().openapi(), indent=2, sort_keys=True) + "\n")
