"""The admin contract with inroad-api, which reads these fields by name."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel

from app.jobs.last_build import LastBuild

JobState = Literal["idle", "queued", "running"]
RunStatus = Literal["succeeded", "failed"]


class QueueOut(BaseModel):
    service: str
    queue: str
    waiting: int
    oldest_waiting_seconds: float | None
    in_progress: int
    worker_heartbeat: bool


class StatusOut(BaseModel):
    service: str
    queues: list[QueueOut]


class CountsOut(BaseModel):
    opportunities: int
    current: int
    newest_observed: datetime | None
    last_ingested: datetime | None
    matches: int
    last_match: datetime | None
    profiles: int
    last_profile_match: datetime | None
    feedback: int


class CursorOut(BaseModel):
    name: str
    position_at: datetime
    updated_at: datetime


class SignalTypeOut(BaseModel):
    signal_type: str
    n: int
    last_at: datetime


class FeedOut(BaseModel):
    checked_at: datetime
    matching_enabled: bool
    job_id: str
    job_state: JobState
    last_build: LastBuild | None
    counts: CountsOut
    cursors: list[CursorOut]
    by_signal_type: list[SignalTypeOut]


class JobSummaryOut(BaseModel):
    service: str
    function: str
    is_cron: bool
    runs: int
    failed: int
    last_started_at: datetime | None
    last_status: RunStatus | None
    last_success_at: datetime | None
    last_error: str | None


class JobRunOut(BaseModel):
    id: UUID
    service: str
    function: str
    job_id: str
    job_try: int
    is_cron: bool
    status: RunStatus
    enqueued_at: datetime | None
    started_at: datetime
    finished_at: datetime
    duration_ms: int
    error: str | None
    summary: dict[str, Any] | None


class JobsOut(BaseModel):
    jobs: list[JobSummaryOut]
    recent: list[JobRunOut]


class RebuildOut(BaseModel):
    state: Literal["queued", "already_running"]
