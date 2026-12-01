import pytest

from shift_solver.models import SchedulingProblem


@pytest.fixture
def problem_data():
    return {
        "workers": [{
            "id": "worker-a", "skills": ["first-aid"], "max_working_minutes": 480,
            "availability": [{"start": "2026-12-01T08:00Z", "end": "2026-12-01T18:00Z"}],
        }],
        "shifts": [{
            "id": "morning", "start": "2026-12-01T09:00Z", "end": "2026-12-01T13:00Z",
            "required_skills": ["first-aid"], "required_workers": 1,
        }],
    }


@pytest.fixture
def problem(problem_data):
    return SchedulingProblem.model_validate(problem_data)
