"""Exercise the local API over real HTTP using fictional data."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

import httpx


def run_workflow(client: httpx.Client, problem: dict) -> dict:
    requests = []

    def call(method, path, body=None, expected=200):
        response = client.request(method, path, json=body) if body is not None else client.request(method, path)
        requests.append({"method": method, "path": path, "status": response.status_code})
        if response.status_code != expected:
            raise ValueError(f"{method} {path} returned {response.status_code}, expected {expected}")
        return response.json()

    call("GET", "/ready")
    period = call("POST", "/planning-periods", {"name": "fictional HTTP demonstration", "problem": problem}, 201)
    initial = call("POST", f"/planning-periods/{period['id']}/schedule-proposals", {"expected_input_revision": 0}, 201)
    inspected = call("GET", f"/schedule-versions/{initial['id']}")
    if inspected != initial or initial["result"]["assignments"] is None:
        raise ValueError("initial proposal could not be inspected")
    call("POST", f"/schedule-versions/{initial['id']}/approval", {"expected_input_revision": 0, "expected_approval_revision": 0})
    assignment = initial["result"]["assignments"][0]
    shift = next(item for item in problem["shifts"] if item["id"] == assignment["shift_id"])
    disruption = call("POST", f"/schedule-versions/{initial['id']}/disruptions", {
        "expected_input_revision": 0, "expected_approval_revision": 1,
        "disruption": {"absences": [{"worker_id": assignment["worker_id"], "start": shift["start"], "end": shift["end"]}]}}, 201)
    path = f"/disruptions/{disruption['id']}/recovery-proposals"
    recovered = call("POST", path, {"expected_input_revision": 0}, 201)
    stale = call("POST", path, {"expected_input_revision": 0}, 201)
    call("GET", f"/schedule-versions/{recovered['id']}")
    active_before = call("GET", f"/planning-periods/{period['id']}/active-schedule")
    if active_before["id"] != initial["id"]:
        raise ValueError("proposal creation changed the active version")
    call("POST", f"/schedule-versions/{recovered['id']}/approval", {"expected_input_revision": 0, "expected_approval_revision": 1})
    stale_error = call("POST", f"/schedule-versions/{stale['id']}/approval",
                       {"expected_input_revision": 0, "expected_approval_revision": 1}, 409)
    active = call("GET", f"/planning-periods/{period['id']}/active-schedule")
    history = call("GET", f"/planning-periods/{period['id']}/versions")
    old = next(item for item in history if item["id"] == initial["id"])
    unchanged = old["problem"] == initial["problem"] and old["result"] == initial["result"]
    if not unchanged or active["id"] != recovered["id"] or sum(item["active"] for item in history) != 1:
        raise ValueError("history or active-version verification failed")
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(), "period_id": period["id"],
        "initial_proposal": initial, "disruption": disruption, "recovery_proposal": recovered,
        "active_before_recovery_approval": active_before["id"], "active_after_recovery_approval": active["id"],
        "historical_content_unchanged": unchanged, "stale_approval": stale_error,
        "history": [{key: item[key] for key in ("id", "number", "kind", "source_version_id", "approval_status", "active")}
                    for item in history], "requests": requests,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    problem = json.loads((Path(__file__).parent / "recovery" / "replacement.json").read_text())["original_problem"]
    with httpx.Client(base_url=args.base_url, timeout=90, trust_env=False) as client:
        result = run_workflow(client, problem)
    serialized = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.write_text(serialized, encoding="utf-8")
    else:
        print(serialized, end="")


if __name__ == "__main__":
    main()
