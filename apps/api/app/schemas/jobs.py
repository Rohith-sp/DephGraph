from datetime import datetime

from pydantic import BaseModel


class JobHealthOut(BaseModel):
    job: str
    last_started_at: datetime | None
    last_success_at: datetime | None
    last_failure_at: datetime | None
    last_error: str | None
    last_duration_ms: int | None
    stale: bool  # no success within the job's expected interval
    failed: bool  # the latest finished run failed
