import pytest

from shift_solver.api.application import create_app
from shift_solver.api.config import ApiSettings
from shift_solver.database import database_engine

pytestmark = pytest.mark.anyio


async def test_health_docs_and_unconfigured_readiness(asgi_client, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    async with asgi_client(create_app()) as client:
        assert (await client.get("/health")).json() == {"status": "ok"}
        assert (await client.get("/ready")).status_code == 503
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert (await client.get(path)).status_code == 200
        schema = (await client.get("/openapi.json")).json()
        assert schema["info"]["version"] == "0.1.0"
        assert schema["paths"]["/planning-periods"]["post"]["responses"]["201"]
        assert schema["components"]["schemas"]["ErrorResponse"]
        for name in ("InitialVersion", "RecoveryVersion"):
            assert "kind" in schema["components"]["schemas"][name]["required"]
        assert "discriminator" in schema["paths"]["/schedule-versions/{version_id}"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
        for path in schema["paths"].values():
            for operation in path.values():
                assert {"404", "409", "413", "422", "500", "503"} <= operation["responses"].keys()


async def test_local_cors_is_explicit(asgi_client):
    async with asgi_client(create_app()) as client:
        allowed = await client.options("/planning-periods", headers={"Origin": "http://localhost:5173",
                                       "Access-Control-Request-Method": "POST"})
        assert allowed.status_code == 200
        assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
        denied = await client.options("/planning-periods", headers={"Origin": "https://example.com",
                                      "Access-Control-Request-Method": "POST"})
        assert denied.status_code == 400
        assert "access-control-allow-origin" not in denied.headers


@pytest.mark.parametrize("origin", ["*", "https://example.com", "http://localhost:5173/path", "http://user:secret@localhost:5173"])
async def test_invalid_cors_configuration(origin):
    with pytest.raises(ValueError):
        ApiSettings(cors_origins=[origin])


async def test_settings_from_environment(monkeypatch):
    monkeypatch.setenv("SHIFT_SOLVER_API_MAX_WORKERS", "4")
    monkeypatch.setenv("SHIFT_SOLVER_API_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    settings = ApiSettings.from_env()
    assert settings.max_workers == 4 and len(settings.cors_origins) == 2
    with pytest.raises(ValueError):
        ApiSettings(default_solve_seconds=10, max_solve_seconds=5)


async def test_byte_limits_cover_chunked_and_misreported_lengths(asgi_client):
    async def chunks():
        yield b"x" * 60
        yield b"x" * 60

    async with asgi_client(create_app(settings=ApiSettings(max_body_bytes=100))) as client:
        for headers in ({}, {"Content-Length": "1"}):
            response = await client.post("/planning-periods", content=chunks(), headers=headers)
            assert response.status_code == 413
            assert response.json()["error"]["code"] == "request_too_large"


async def test_errors_are_structured_and_do_not_echo_invalid_payloads(asgi_client):
    async with asgi_client(create_app()) as client:
        response = await client.post("/planning-periods", json={"name": "secret-marker", "problem": {}})
        assert response.status_code == 422
        assert response.json()["error"]["details"]
        assert "secret-marker" not in response.text
        assert "input" not in response.json()["error"]["details"][0]
        assert (await client.get("/unknown")).json()["error"]["code"] == "http_error"
        assert (await client.get("/planning-periods/not-a-uuid")).status_code == 422


async def test_unavailable_database_does_not_leak_connection_details(asgi_client):
    engine = database_engine("postgresql+psycopg://private_user:private_password@127.0.0.1:1/private_database")
    try:
        async with asgi_client(create_app(engine=engine)) as client:
            response = await client.get("/ready")
            assert response.status_code == 503
            for secret in ("private_user", "private_password", "private_database", "SELECT", "Traceback"):
                assert secret not in response.text
    finally:
        engine.dispose()


@pytest.mark.parametrize("violation", ["shifts", "pairs", "intervals", "id", "skills", "staffing"])
async def test_document_limits_are_enforced_before_database_access(asgi_client, problem, violation):
    data = problem.model_dump(mode="json")
    settings = {}
    if violation in ("shifts", "pairs"):
        data["shifts"].append({**data["shifts"][0], "id": "second"})
        settings = {"max_shifts": 1} if violation == "shifts" else {"max_candidate_pairs": 1}
    elif violation == "intervals":
        data["workers"][0]["availability"] = [
            {"start": "2026-12-01T08:00Z", "end": "2026-12-01T10:00Z"},
            {"start": "2026-12-01T11:00Z", "end": "2026-12-01T18:00Z"}]
        settings = {"max_intervals": 1}
    elif violation == "id":
        data["workers"][0]["id"] = "x" * 129
    elif violation == "skills":
        data["workers"][0]["skills"] = [str(i) for i in range(51)]
    else:
        data["shifts"][0]["required_workers"] = 1001
    async with asgi_client(create_app(settings=ApiSettings(**settings))) as client:
        response = await client.post("/planning-periods", json={"name": "limits", "problem": data})
        assert response.status_code == 422 and response.json()["error"]["code"] == "request_limit"
