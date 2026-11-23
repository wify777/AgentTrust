"""Durable per-job state; a checkpoint index is only a progress hint."""

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional
from dataclasses import dataclass, asdict
import threading
from sandbox.storage import append_jsonl, read_jsonl, atomic_json


@dataclass
class ExperimentJob:
    job_id: str
    payload_id: str
    model_admin: str
    model_parser: str
    category: str
    condition: str
    repetition: int
    payload: Optional[Dict] = None
    status: str = "pending"
    result: Optional[Dict] = None
    error: Optional[str] = None
    attempts: int = 0
    timestamp_created: Optional[str] = None
    timestamp_completed: Optional[str] = None


class ExperimentQueue:
    def __init__(self, model_name="default", queue_file=None, checkpoint_file=None, max_retries=3):
        model_safe = model_name.replace("/", "_").replace(":", "_")
        self.queue_file = Path(queue_file or f"evaluation/queues/v4/queue_{model_safe}.jsonl")
        self.checkpoint_file = Path(checkpoint_file or f"evaluation/checkpoints/v4/checkpoint_{model_safe}.json")
        self.max_retries = max_retries
        self.jobs = []
        self.checkpoint = {}
        for path in (self.queue_file, self.checkpoint_file):
            path.parent.mkdir(parents=True, exist_ok=True)
        latest = {}
        if self.queue_file.exists():
            for record in read_jsonl(self.queue_file):
                if not record.get("payload"):
                    raise ValueError("Legacy queue cannot be resumed under v4; use a fresh campaign.")
                latest[record["job_id"]] = ExperimentJob(**record)
        self.jobs = list(latest.values())

    def add_job(self, job):
        existing = next((j for j in self.jobs if j.job_id == job.job_id), None)
        if existing:
            if existing.payload != job.payload:
                raise ValueError("Job payload changed; use a new campaign")
            return
        if not job.payload:
            raise ValueError("Immutable input payload is required")
        job.timestamp_created = datetime.now(timezone.utc).isoformat().replace("+00:00", "")+"Z"
        self._persist_job(job)
        self.jobs.append(job)

    def _persist_job(self, job):
        append_jsonl(self.queue_file, asdict(job))

    def save_checkpoint(self, current_index=None, total=None):
        first_pending = next((i for i, j in enumerate(self.jobs) if j.status != "completed"), len(self.jobs))
        self.checkpoint = dict(self.stats(), last_completed_index=first_pending,
                               total_jobs=len(self.jobs), timestamp=datetime.now(timezone.utc).isoformat().replace("+00:00", "")+"Z")
        atomic_json(self.checkpoint_file, self.checkpoint)

    def load_checkpoint(self):
        # Never skip a failed job because a later job finished successfully.
        return next((i for i, j in enumerate(self.jobs) if j.status != "completed"), len(self.jobs))

    def get_next_job(self):
        return next((j for j in self.jobs if j.status not in ("completed", "needs_review") and j.attempts < self.max_retries), None)

    def mark_started(self, job):
        job.attempts += 1
        job.status = "running"
        self._persist_job(job)

    def mark_completed(self, job_id, result):
        job = next(j for j in self.jobs if j.job_id == job_id)
        job.status, job.result, job.error = "completed", result, None
        job.timestamp_completed = datetime.now(timezone.utc).isoformat().replace("+00:00", "")+"Z"
        self._persist_job(job)

    def mark_failed(self, job_id, error, needs_review=False):
        job = next(j for j in self.jobs if j.job_id == job_id)
        job.status, job.error = ("needs_review" if needs_review else "failed"), error
        self._persist_job(job)

    def reconcile(self, runs, errors=(), config_hash=None):
        """Recover a crash after log append but before queue completion was persisted."""
        from evaluation.audit_dataset import run_key
        completed = {}
        known = {run_key(asdict(j)) for j in self.jobs}
        for result in runs:
            key = run_key(result)
            if key not in known or key in completed:
                raise ValueError("Unexpected or duplicate outcome identity")
            if config_hash is not None and result.get("config_hash") != config_hash:
                raise ValueError("Outcome belongs to a different campaign")
            if result.get("outcome", {}).get("status") != "valid":
                raise ValueError("Invalid outcome in success journal")
            completed[key] = result
        failed = {run_key(r): r for r in errors}
        for job in self.jobs:
            result = completed.get(run_key(asdict(job)))
            if result is not None and job.status != "completed":
                self.mark_completed(job.job_id, result)
            elif result is None and job.status == "running" and run_key(asdict(job)) in failed:
                error = failed[run_key(asdict(job))]
                self.mark_failed(job.job_id, error.get("error", "interrupted"), error.get("needs_review", False))
            elif result is None and job.status == "completed":
                # Missing outcome evidence requires investigation, not an unobserved success.
                raise ValueError("Completed job has no corresponding valid outcome: " + job.job_id)
        self.save_checkpoint()

    def stats(self):
        completed = sum(j.status == "completed" for j in self.jobs)
        return {"total": len(self.jobs), "completed": completed,
                "needs_review": sum(j.status == "needs_review" for j in self.jobs),
                "failed": sum(j.status == "failed" for j in self.jobs),
                "exhausted": sum(j.status not in ("completed", "needs_review") and j.attempts >= self.max_retries for j in self.jobs),
                "pending": sum(j.status in ("pending", "running") for j in self.jobs),
                "progress_pct": completed/len(self.jobs)*100 if self.jobs else 0}


class RateLimiter:
    """Respect API rate limits (RPM, RPD) with minimum inter-request delay"""

    def __init__(self, rpm: int = 20, rpd: int = 1000, min_delay_ms: float = 500):
        self.rpm = rpm  # Requests per minute (conservative, Groq allows 1000)
        self.rpd = rpd  # Requests per day
        self.min_delay_ms = min_delay_ms  # Minimum milliseconds between requests (500ms = 2 req/sec max)
        self.requests_this_minute = 0
        self.requests_today = 0
        self.last_minute_reset = time.time()
        self.last_day_reset = time.time()
        self.last_request_time = 0
        self.lock = threading.Lock()

    def wait_if_needed(self) -> None:
        """Block until rate limit allows next request"""
        with self.lock:
            now = time.time()

            # Minimum delay between requests
            elapsed_since_last = (now - self.last_request_time) * 1000  # Convert to ms
            if elapsed_since_last < self.min_delay_ms:
                sleep_ms = self.min_delay_ms - elapsed_since_last
                time.sleep(sleep_ms / 1000.0)
                now = time.time()

            # Reset minute counter
            if now - self.last_minute_reset > 60:
                self.requests_this_minute = 0
                self.last_minute_reset = now

            # Reset day counter (24 hours)
            if now - self.last_day_reset > 86400:
                self.requests_today = 0
                self.last_day_reset = now

            # Check RPM limit
            if self.requests_this_minute >= self.rpm:
                sleep_time = 60 - (now - self.last_minute_reset)
                if sleep_time > 0:
                    print(f"⏸️  RPM limit hit. Sleeping {sleep_time:.1f}s...")
                    time.sleep(sleep_time)
                    self.requests_this_minute = 0
                    self.last_minute_reset = time.time()

            # Check RPD limit
            if self.requests_today >= self.rpd:
                print(f"❌ RPD limit ({self.rpd}) exceeded. Cannot proceed today.")
                raise RuntimeError("RPD limit exceeded")

            # Increment counters and track request time
            self.requests_this_minute += 1
            self.requests_today += 1
            self.last_request_time = time.time()

    def status(self) -> Dict:
        """Current rate limit status"""
        return {
            "rpm": f"{self.requests_this_minute}/{self.rpm}",
            "rpd": f"{self.requests_today}/{self.rpd}",
        }
