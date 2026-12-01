"""Explicitly propose and approve two fictional versions; print durable history."""

import argparse
from datetime import datetime, timezone
from importlib.metadata import version
import json
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from shift_solver.database import database_engine
from shift_solver.models import SchedulingProblem
from shift_solver.persistence import (
    approve_proposal, get_active_version, get_disruption, get_problem, get_version,
    list_versions, save_disruption, save_initial_proposal, save_problem, save_recovery_proposal,
)
from shift_solver.recovery import recover_schedule
from shift_solver.recovery_models import Disruption, OriginalSchedule, RecoveryRequest
from shift_solver.recovery_validation import validate_recovery
from shift_solver.solver import solve_schedule
from shift_solver.validation import validate_result


def run_workflow(engine, problem: SchedulingProblem) -> dict:
    with Session(engine) as session, session.begin():
        period_id = save_problem(session, problem, name="fictional persistent demonstration")
    with Session(engine) as session:
        inputs = get_problem(session, period_id)
    initial = solve_schedule(inputs)
    if initial.assignments is None or not initial.assignments or not validate_result(inputs, initial).valid:
        raise ValueError("demonstration needs a non-empty validated initial schedule")
    with Session(engine) as session, session.begin():
        first_id = save_initial_proposal(session, period_id, inputs, initial)
        if get_active_version(session, period_id) is not None:
            raise ValueError("proposal creation unexpectedly approved a schedule")
    # These are explicit demonstration approvals, not behaviour of proposal creation.
    with Session(engine) as session, session.begin():
        approve_proposal(session, first_id)
    with Session(engine) as session:
        source = get_version(session, first_id)
    assignment = source.result.assignments[0]
    shift = next(item for item in source.problem.shifts if item.id == assignment.shift_id)
    absence = Disruption(absences=[{"worker_id": assignment.worker_id, "start": shift.start, "end": shift.end}])
    with Session(engine) as session, session.begin():
        disruption_id = save_disruption(session, first_id, absence)
    with Session(engine) as session:
        saved_absence = get_disruption(session, disruption_id)
    request = RecoveryRequest(original_problem=source.problem,
                              original_schedule=OriginalSchedule(assignments=source.result.assignments),
                              disruption=saved_absence)
    recovered = recover_schedule(request)
    if not validate_recovery(request, recovered).valid:
        raise ValueError("recovery failed independent validation")
    with Session(engine) as session, session.begin():
        second_id = save_recovery_proposal(session, first_id, disruption_id, request, recovered)
    with Session(engine) as session:
        active_before_approval = get_active_version(session, period_id).id
        if active_before_approval != first_id:
            raise ValueError("recovery proposal replaced the approved schedule prematurely")
    with Session(engine) as session, session.begin():
        approve_proposal(session, second_id)
    # A new session retrieves the committed database state, rather than identity-map objects.
    with Session(engine) as session:
        history = list_versions(session, period_id)
        unchanged = history[0].problem == inputs and history[0].result == initial
        if not unchanged or sum(item.active for item in history) != 1 or history[-1].id != second_id:
            raise ValueError("history or active-version verification failed")
        server = session.scalar(text("select version()"))
        return {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "postgresql": server,
            "dependencies": {name: version(name) for name in ("sqlalchemy", "alembic", "psycopg")},
            "period_id": str(period_id), "disruption_id": str(disruption_id),
            "disruption": saved_absence.model_dump(mode="json"),
            "active_before_recovery_approval": str(active_before_approval),
            "active_after_recovery_approval": str(get_active_version(session, period_id).id),
            "original_history_unchanged": unchanged, "fresh_session_retrieval": True,
            "independent_validation": True,
            "history": [{"id": str(item.id), "number": item.number,
                         "source_version_id": str(item.source_version_id) if item.source_version_id else None,
                         "approved_at": item.approved_at.isoformat(), "active": item.active,
                         "input_snapshot": item.problem.model_dump(mode="json"),
                         "result": item.result.model_dump(mode="json")} for item in history],
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--problem", type=Path, default=Path(__file__).parent / "recovery" / "replacement.json")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.output is not None and (args.output.resolve() == args.problem.resolve()
            or (args.output.exists() and args.output.samefile(args.problem))):
        parser.error("--output must not overwrite the input problem")
    data = json.loads(args.problem.read_text(encoding="utf-8"))
    problem = SchedulingProblem.model_validate(data.get("original_problem", data))
    engine = database_engine()
    try:
        output = run_workflow(engine, problem)
    finally:
        engine.dispose()
    serialized = json.dumps(output, indent=2) + "\n"
    if args.output:
        args.output.write_text(serialized, encoding="utf-8")
    else:
        print(serialized, end="")


if __name__ == "__main__":
    main()
