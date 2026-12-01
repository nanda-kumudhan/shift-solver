import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import UUID

import pytest
from sqlalchemy.orm import Session

from shift_solver.persistence import get_active_version, get_version, list_versions

pytestmark = pytest.mark.integration


def test_persistent_demo_survives_an_entire_process_exit(db_engine, postgres_url, tmp_path):
    root = Path(__file__).resolve().parents[2]
    output = tmp_path / "workflow.json"
    env = {**os.environ, "DATABASE_URL": postgres_url.render_as_string(hide_password=False)}
    subprocess.run([sys.executable, str(root / "examples" / "persistent_workflow.py"), "--output", str(output)],
                   env=env, check=True, capture_output=True, text=True)
    report = json.loads(output.read_text())
    assert report["original_history_unchanged"] and report["fresh_session_retrieval"]
    assert report["independent_validation"]
    assert report["active_before_recovery_approval"] == report["history"][0]["id"]
    assert report["active_after_recovery_approval"] == report["history"][1]["id"]
    with Session(db_engine) as session:
        period_id = UUID(report["period_id"])
        history = list_versions(session, period_id)
        assert len(history) == 2 and sum(item.active for item in history) == 1
        assert get_active_version(session, period_id).id == history[1].id
        assert history[1].source_version_id == history[0].id
        assert get_version(session, history[0].id).result.model_dump(mode="json") == report["history"][0]["result"]
