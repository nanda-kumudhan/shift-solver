import pytest
from contextlib import asynccontextmanager

import httpx

from shift_solver.models import SchedulingProblem
from shift_solver.recovery_models import RecoveryRequest


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def asgi_client():
    @asynccontextmanager
    async def connect(app):
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                                         base_url="http://testserver") as client:
                yield client
    return connect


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


@pytest.fixture
def replacement_request(problem_data):
    problem_data["workers"].append({**problem_data["workers"][0], "id": "worker-b"})
    return RecoveryRequest.model_validate({
        "original_problem": problem_data,
        "original_schedule": {"assignments": [{"worker_id": "worker-a", "shift_id": "morning"}]},
        "disruption": {"absences": [{"worker_id": "worker-a", "start": "2026-12-01T08:00Z",
                                     "end": "2026-12-01T18:00Z"}]},
    })
