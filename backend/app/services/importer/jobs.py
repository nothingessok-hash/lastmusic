"""Background import jobs with real, persisted-in-memory progress stages."""

from __future__ import annotations

import copy
import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from app.errors import AppError, NotFoundError
from app.services.importer.base import STAGE_LABELS, ProgressCallback
from app.services.importer.network import parse_user_url
from app.services.importer.service import ImportService

logger = logging.getLogger(__name__)

FINISHED_STATUSES = {"completed", "failed", "external_only"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class ImportJobManager:
    """Runs imports in worker threads and tracks their real progress stages."""

    def __init__(self, service: ImportService, max_workers: int = 2, max_jobs: int = 100):
        self.service = service
        self.max_jobs = max_jobs
        self._jobs: dict[str, dict[str, Any]] = {}
        self._lock = threading.RLock()
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="music-import"
        )

    def create_job(self, raw_url: str, playlist_id: str) -> dict[str, Any]:
        # Validate the link format and playlist before queueing work.
        url, _parsed = parse_user_url(raw_url)
        self.service.playlists.ensure_exists(playlist_id)

        job_id = uuid.uuid4().hex
        now = _now()
        job: dict[str, Any] = {
            "id": job_id,
            "url": url,
            "playlist_id": playlist_id,
            "status": "queued",
            "message": "Import queued.",
            "percent": None,
            "stages": [],
            "result": None,
            "external_offer": None,
            "error": None,
            "error_code": None,
            "created_at": now,
            "updated_at": now,
        }
        with self._lock:
            self._jobs[job_id] = job
            self._trim_locked()
        self._executor.submit(self._run, job_id, url, playlist_id)
        return self.get(job_id)

    def get(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise NotFoundError(
                    "Import job not found. It may have expired after a server restart.",
                    code="import_job_not_found",
                )
            return copy.deepcopy(job)

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=False)

    # --- Internals -------------------------------------------------------
    def _trim_locked(self) -> None:
        while len(self._jobs) > self.max_jobs:
            oldest_finished = next(
                (
                    job_id
                    for job_id, job in self._jobs.items()
                    if job["status"] in FINISHED_STATUSES
                ),
                None,
            )
            if oldest_finished is None:
                break
            self._jobs.pop(oldest_finished, None)

    def _progress_callback(self, job_id: str) -> ProgressCallback:
        def report(stage_key: str, message: str, percent: int | None = None) -> None:
            with self._lock:
                job = self._jobs.get(job_id)
                if job is None or job["status"] in FINISHED_STATUSES:
                    return
                stages: list[dict[str, Any]] = job["stages"]
                label = STAGE_LABELS.get(stage_key, stage_key)
                current = stages[-1] if stages and stages[-1]["status"] == "active" else None
                if current is not None and current["key"] == stage_key:
                    current["message"] = message
                    current["percent"] = percent
                else:
                    if current is not None:
                        current["status"] = "done"
                        current["percent"] = None
                    stages.append(
                        {
                            "key": stage_key,
                            "label": label,
                            "status": "active",
                            "message": message,
                            "percent": percent,
                        }
                    )
                job["status"] = "running"
                job["message"] = message
                job["percent"] = percent
                job["updated_at"] = _now()

        return report

    def _finish_active_stage(self, job: dict[str, Any], failed: bool = False) -> None:
        stages = job["stages"]
        if stages and stages[-1]["status"] == "active":
            stages[-1]["status"] = "failed" if failed else "done"
            stages[-1]["percent"] = None

    def _fail(self, job_id: str, message: str, code: str) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            if job["stages"] and job["stages"][-1]["status"] == "active":
                job["stages"][-1]["message"] = message
            self._finish_active_stage(job, failed=True)
            job["status"] = "failed"
            job["message"] = message
            job["error"] = message
            job["error_code"] = code
            job["percent"] = None
            job["updated_at"] = _now()

    def _run(self, job_id: str, url: str, playlist_id: str) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            job["status"] = "running"
            job["message"] = "Starting import..."
            job["updated_at"] = _now()

        try:
            outcome = self.service.start_import(
                url, playlist_id, progress=self._progress_callback(job_id)
            )
        except AppError as exc:
            self._fail(job_id, exc.message, exc.code)
            return
        except Exception:
            logger.exception("Unexpected error in import job %s", job_id)
            self._fail(
                job_id,
                "The import failed because of an unexpected error. No track was added.",
                "import_error",
            )
            return

        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            self._finish_active_stage(job, failed=False)
            if outcome.external_offer is not None:
                job["status"] = "external_only"
                job["external_offer"] = outcome.external_offer
                job["result"] = None
                job["message"] = outcome.message
            else:
                job["status"] = "completed"
                job["result"] = {
                    "status": outcome.status,
                    "mode": outcome.mode,
                    "message": outcome.message,
                    "track": outcome.track,
                    "playlist_id": outcome.playlist_id,
                    "added_to_playlist": outcome.added_to_playlist,
                }
                job["stages"].append(
                    {
                        "key": "completed",
                        "label": STAGE_LABELS["completed"],
                        "status": "done",
                        "message": outcome.message,
                        "percent": None,
                    }
                )
                job["message"] = outcome.message
            job["percent"] = None
            job["updated_at"] = _now()
