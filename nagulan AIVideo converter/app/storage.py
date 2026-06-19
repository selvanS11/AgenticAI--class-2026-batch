from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from pathlib import Path

from .schemas import AudioType, VideoPlan


@dataclass
class JobState:
    job_id: str
    content: str
    prompt: str
    plan: VideoPlan | None = None
    audio_type: AudioType | None = None
    duration_minutes: int | None = None
    enable_background_music: bool = True
    fast_mode: bool = False
    status: str = "created"  # created|planned|configured|generating|done|error
    errors: list[str] = field(default_factory=list)
    output_video_path: str | None = None
    attachment_paths: list[str] = field(default_factory=list)


class JobStore:
    def __init__(self, base_dir: str = "outputs") -> None:
        self._lock = threading.RLock()
        self._jobs: dict[str, JobState] = {}
        self._base = Path(base_dir)
        self._base.mkdir(parents=True, exist_ok=True)

    def _job_dir(self, job_id: str) -> Path:
        return self._base / job_id

    def _load_from_disk(self, job_id: str) -> JobState:
        """Best-effort load of an existing job from outputs/<job_id>.

        The server previously stored jobs only in memory, so a server restart
        made existing outputs impossible to download/play ("Job not found").
        This loader reconstructs enough state for /status, /download and /video.
        """

        out = self._job_dir(job_id)
        if not out.exists() or not out.is_dir():
            raise KeyError(job_id)

        meta_path = out / "meta.json"
        plan_path = out / "plan.json"

        meta: dict = {}
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:
                meta = {}

        plan = None
        if plan_path.exists():
            try:
                plan = VideoPlan.model_validate_json(plan_path.read_text(encoding="utf-8"))
            except Exception:
                plan = None

        # Rebuild a minimally viable JobState.
        job = JobState(
            job_id=job_id,
            content=str(meta.get("content") or ""),
            prompt=str(meta.get("prompt") or ""),
            plan=plan,
            audio_type=meta.get("audio_type"),
            duration_minutes=meta.get("duration_minutes"),
            enable_background_music=bool(meta.get("enable_background_music", True)),
            fast_mode=bool(meta.get("fast_mode", False)),
            status=str(meta.get("status") or "done"),
            errors=list(meta.get("errors") or []),
            output_video_path=meta.get("output_video_path"),
            attachment_paths=list(meta.get("attachment_paths") or []),
        )

        # If output exists on disk, ensure output_video_path points to it.
        if not job.output_video_path:
            vp = out / "video.mp4"
            if vp.exists():
                job.output_video_path = str(vp)
                job.status = "done"

        return job

    def create(self, job: JobState) -> None:
        with self._lock:
            self._jobs[job.job_id] = job

    def get(self, job_id: str) -> JobState:
        with self._lock:
            if job_id not in self._jobs:
                # Lazily load from disk so existing outputs remain usable
                # after a server restart.
                self._jobs[job_id] = self._load_from_disk(job_id)
            return self._jobs[job_id]

    def exists(self, job_id: str) -> bool:
        with self._lock:
            if job_id in self._jobs:
                return True
            out = self._job_dir(job_id)
            return out.exists() and out.is_dir()

    def save_plan_snapshot(self, job_id: str) -> None:
        with self._lock:
            job = self._jobs[job_id]
            out = self._job_dir(job_id)
            out.mkdir(parents=True, exist_ok=True)

            if job.plan:
                (out / "plan.json").write_text(
                    job.plan.model_dump_json(indent=2), encoding="utf-8"
                )
            meta = {
                # These are helpful for re-loading jobs after restart.
                "content": job.content,
                "prompt": job.prompt,
                "audio_type": job.audio_type,
                "duration_minutes": job.duration_minutes,
                "enable_background_music": job.enable_background_music,
                "fast_mode": job.fast_mode,
                "status": job.status,
                "errors": job.errors,
                "output_video_path": job.output_video_path,
                "attachment_paths": job.attachment_paths,
            }
            (out / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    def update_status(
        self,
        job_id: str,
        *,
        status: str | None = None,
        output_video_path: str | None = None,
        errors: list[str] | None = None,
    ) -> None:
        """Thread-safe status update usable from background threads."""
        with self._lock:
            job = self._jobs[job_id]
            if status is not None:
                job.status = status
            if output_video_path is not None:
                job.output_video_path = output_video_path
            if errors is not None:
                job.errors = errors
            # Always snapshot after a status update.
            self.save_plan_snapshot(job_id)
