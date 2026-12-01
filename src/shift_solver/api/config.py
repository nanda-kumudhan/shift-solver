import os
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ApiSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")
    max_body_bytes: int = Field(default=1_048_576, ge=1, le=10_485_760)
    max_workers: int = Field(default=50, ge=1, le=500)
    max_shifts: int = Field(default=100, ge=1, le=1000)
    max_candidate_pairs: int = Field(default=5000, ge=1, le=50_000)
    max_intervals: int = Field(default=2000, ge=1, le=10_000)
    default_solve_seconds: float = Field(default=10, ge=0, le=60)
    max_solve_seconds: float = Field(default=30, ge=0, le=60)
    max_concurrent_solves: int = Field(default=2, ge=1, le=8)

    @field_validator("cors_origins")
    @classmethod
    def local_origins(cls, origins: tuple[str, ...]) -> tuple[str, ...]:
        for origin in origins:
            parsed = urlsplit(origin)
            if (parsed.scheme not in ("http", "https") or parsed.hostname not in ("localhost", "127.0.0.1", "::1")
                    or parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password):
                raise ValueError("CORS origins must be explicit local HTTP origins without paths")
            _ = parsed.port  # Reject malformed port numbers as configuration errors.
        return origins

    @model_validator(mode="after")
    def solve_defaults(self):
        if self.default_solve_seconds > self.max_solve_seconds:
            raise ValueError("default solve time exceeds maximum solve time")
        return self

    @classmethod
    def from_env(cls):
        values = {name: os.environ["SHIFT_SOLVER_API_" + name.upper()] for name in cls.model_fields
                  if "SHIFT_SOLVER_API_" + name.upper() in os.environ}
        if "cors_origins" in values:
            values["cors_origins"] = tuple(item.strip() for item in values["cors_origins"].split(",") if item.strip())
        return cls.model_validate(values)
