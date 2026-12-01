import pytest
from sqlalchemy.orm import Session

from shift_solver.models import SchedulingProblem
from shift_solver.persistence import (
    PlanningRevisionError, StaleProposalError, approve_proposal, get_planning_period, get_problem,
    get_version, save_initial_proposal, save_problem, save_worker, update_problem,
)
from shift_solver.solver import solve_schedule

pytestmark = pytest.mark.integration


def test_document_replacement_preserves_history_and_order(db_engine, replacement_request):
    problem = replacement_request.original_problem
    result = solve_schedule(problem)
    with Session(db_engine) as session, session.begin():
        period = save_problem(session, problem, name="revision test")
        version = save_initial_proposal(session, period, problem, result)
        assert get_planning_period(session, period).input_revision == 0
    replacement = SchedulingProblem(workers=[problem.workers[1]], shifts=[])
    with Session(db_engine) as session, session.begin():
        update_problem(session, period, replacement, expected_input_revision=0)
        assert get_problem(session, period) == replacement
        assert get_planning_period(session, period).input_revision == 1
    with Session(db_engine) as session, session.begin():
        reversed_problem = SchedulingProblem(workers=list(reversed(problem.workers)), shifts=problem.shifts)
        update_problem(session, period, reversed_problem, expected_input_revision=1)
        assert get_problem(session, period) == reversed_problem
        assert get_version(session, version).problem == problem
    with pytest.raises(StaleProposalError):
        with Session(db_engine) as session, session.begin():
            approve_proposal(session, version)


def test_conflicting_update_rolls_back(db_engine, problem):
    with Session(db_engine) as session, session.begin():
        period = save_problem(session, problem, name="conflict")
        update_problem(session, period, problem, expected_input_revision=0)
    with pytest.raises(PlanningRevisionError):
        with Session(db_engine) as session, session.begin():
            update_problem(session, period, SchedulingProblem(workers=[], shifts=[]), expected_input_revision=0)
    with Session(db_engine) as session:
        assert get_problem(session, period) == problem
        assert get_planning_period(session, period).input_revision == 1


def test_aba_edit_during_solve_cannot_be_saved(db_engine, problem):
    result = solve_schedule(problem)
    with Session(db_engine) as session, session.begin():
        period = save_problem(session, problem, name="ABA")
        update_problem(session, period, SchedulingProblem(workers=[], shifts=[]), expected_input_revision=0)
        update_problem(session, period, problem, expected_input_revision=1)
    with pytest.raises(PlanningRevisionError):
        with Session(db_engine) as session, session.begin():
            save_initial_proposal(session, period, problem, result, expected_input_revision=0,
                                  expected_approval_revision=0)


def test_legacy_worker_edits_invalidate_pending_approval(db_engine, problem):
    with Session(db_engine) as session, session.begin():
        period = save_problem(session, problem, name="legacy edit")
        version = save_initial_proposal(session, period, problem, solve_schedule(problem))
        save_worker(session, period, problem.workers[0])
    with pytest.raises(StaleProposalError):
        with Session(db_engine) as session, session.begin():
            approve_proposal(session, version)
