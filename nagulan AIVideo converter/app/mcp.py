from __future__ import annotations

import uuid
from pathlib import Path

from openai import OpenAI

from .agents.audio_agent import AudioAgent
from .agents.guardrails import validate_attachments, validate_plan, validate_user_text
from .agents.image_agent import ImageAgent
from .agents.planning_agent import PlanningAgent
from .agents.video_composer import VideoComposerAgent
from .config import get_settings
from .schemas import AudioType, VideoPlan
from .storage import JobState, JobStore


class MCPOrchestrator:
    """A minimal MCP-like orchestrator coordinating agents."""

    def __init__(self, store: JobStore, output_dir: str = "outputs") -> None:
        self.store = store
        self.output_dir = Path(output_dir)
        settings = get_settings()
        # Use a bounded network timeout so API calls can't hang forever.
        client = OpenAI(api_key=settings.openai_api_key, timeout=60.0) if settings.openai_api_key else None
        self.planner = PlanningAgent(
            openai_client=client if settings.use_openai_planner else None,
            model=settings.openai_planner_model,
        )
        self.audio = AudioAgent()
        self.images = ImageAgent()
        self.composer = VideoComposerAgent()
        self._settings = settings

    def create_job(
        self,
        *,
        content: str,
        prompt: str,
        attachment_paths: list[str],
        filenames: list[str],
        job_id: str | None = None,
    ) -> str:
        validate_user_text(content, prompt)
        validate_attachments(filenames)
        job_id = job_id or uuid.uuid4().hex
        self.store.create(
            JobState(
                job_id=job_id,
                content=content,
                prompt=prompt,
                attachment_paths=attachment_paths,
            )
        )
        return job_id

    def plan(self, *, job_id: str) -> VideoPlan:
        job = self.store.get(job_id)
        plan = self.planner.create_plan(content=job.content, prompt=job.prompt)
        job.plan = plan
        job.status = "planned"
        self.store.save_plan_snapshot(job_id)
        return plan

    def update_plan(self, *, job_id: str, plan: VideoPlan) -> VideoPlan:
        job = self.store.get(job_id)
        job.plan = plan
        job.status = "planned"
        self.store.save_plan_snapshot(job_id)
        return plan

    def configure(
        self,
        *,
        job_id: str,
        audio_type: AudioType,
        duration_minutes: int,
        enable_background_music: bool = True,
        fast_mode: bool = False,
    ) -> None:
        job = self.store.get(job_id)
        if not job.plan:
            raise ValueError("Job has no plan")
        job.audio_type = audio_type
        job.duration_minutes = duration_minutes
        job.enable_background_music = bool(enable_background_music)
        job.fast_mode = bool(fast_mode)

        # Rescale scene timings to match requested duration.
        scenes = list(job.plan.scenes)
        if scenes:
            total = max(30, int(duration_minutes) * 60)
            base = total // len(scenes)
            remainder = total - (base * len(scenes))
            new_scenes = []
            for i, s in enumerate(scenes):
                sec = base + (remainder if i == len(scenes) - 1 else 0)
                # IMPORTANT: Do NOT pad narration here with generic filler.
                # We'll (optionally) improve narration pacing later in `generate()`
                # using OpenAI (or keep it as-is). Generic filler made narration
                # sound like the app is "reading the plan".
                new_scenes.append(s.model_copy(update={"seconds": int(sec)}))
            job.plan = job.plan.model_copy(update={"duration_minutes": duration_minutes, "scenes": new_scenes})
        else:
            job.plan = job.plan.model_copy(update={"duration_minutes": duration_minutes})

        job.status = "configured"
        self.store.save_plan_snapshot(job_id)

    def generate(self, *, job_id: str) -> Path:
        job = self.store.get(job_id)
        if not job.plan or not job.audio_type or not job.duration_minutes:
            raise ValueError("Job not configured")

        # Validate plan before spending API calls / compute.
        validate_plan(job.plan)
        job.status = "generating"
        job.errors = []
        self.store.save_plan_snapshot(job_id)

        out_dir = self.output_dir / job_id
        out_dir.mkdir(parents=True, exist_ok=True)
        uploaded_images = [
            Path(p)
            for p in job.attachment_paths
            if p.lower().endswith((
                ".png",
                ".jpg",
                ".jpeg",
                ".jfif",
                ".webp",
                ".bmp",
                ".tif",
                ".tiff",
                ".heic",
                ".heif",
            ))
        ]

        uploaded_music = None
        for p in job.attachment_paths:
            pl = p.lower()
            if pl.endswith((".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac")):
                uploaded_music = Path(p)
                break

        # In the background generation thread, we can afford an extra OpenAI call
        # to improve narration pacing (won't block the browser).
        try:
            job.plan = self.planner.adjust_narrations_to_timing(plan=job.plan)
            self.store.save_plan_snapshot(job_id)
        except Exception:
            pass

        fast_mode = bool(getattr(job, "fast_mode", False))
        enable_bg_music = bool(getattr(job, "enable_background_music", True))
        audio_path = self.audio.generate_audio(
            plan=job.plan,
            audio_type=job.audio_type,
            out_dir=out_dir,
            # Fast mode should still be able to keep background music if the user wants it.
            enable_background_music=enable_bg_music,
            fast_mode=fast_mode,
            user_music_path=uploaded_music,
        )
        images = self.images.generate_images(
            plan=job.plan,
            out_dir=out_dir,
            uploaded_images=uploaded_images,
            force_placeholders=fast_mode,
        )
        video_path = self.composer.compose(
            plan=job.plan,
            images=images,
            audio_path=audio_path,
            out_dir=out_dir,
            fast_mode=fast_mode,
            enable_parallax_3d=bool(getattr(self._settings, "enable_parallax_3d", True)),
        )
        job.output_video_path = str(video_path)
        job.status = "done"
        self.store.save_plan_snapshot(job_id)
        return video_path

    def apply_feedback(self, *, job_id: str, feedback: str) -> VideoPlan:
        job = self.store.get(job_id)
        if not job.plan:
            raise ValueError("Job has no plan")
        new_plan = self.planner.revise_plan(plan=job.plan, feedback=feedback)
        job.plan = new_plan
        job.status = "planned"
        self.store.save_plan_snapshot(job_id)
        return new_plan
