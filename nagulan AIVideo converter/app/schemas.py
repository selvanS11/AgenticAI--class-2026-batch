from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class SubtitleLine(BaseModel):
    """A single subtitle segment shown on screen."""

    start: float = Field(ge=0)
    end: float = Field(gt=0)
    text: str = Field(min_length=1, max_length=220)


class PlanScene(BaseModel):
    index: int
    title: str
    narration: str
    image_prompt: str
    # On-screen text shown during the scene.
    subtitle: str = ""
    # Optional per-scene subtitle timing (relative to the start of the scene).
    subtitles: list[SubtitleLine] = []
    # Optional motion/transition hints (best-effort; compositor may ignore unknown values).
    motion: str = "kenburns"
    transition: str = "crossfade"
    # Allow longer scenes for longer videos.
    seconds: int = Field(ge=1, le=600)


class VideoPlan(BaseModel):
    title: str
    style: str
    duration_minutes: int = Field(ge=1, le=30)
    scenes: list[PlanScene]


AudioType = Literal["single", "two"]


class CreatePlanResponse(BaseModel):
    job_id: str
    plan: VideoPlan


class UpdatePlanRequest(BaseModel):
    plan: VideoPlan


class ConfigureRequest(BaseModel):
    audio_type: AudioType
    duration_minutes: int = Field(ge=1, le=30)
    # Whether to add synthesized background music under the narration.
    enable_background_music: bool = True
    # When enabled, generation is much faster (skip OpenAI images).
    fast_mode: bool = False


class GenerateResponse(BaseModel):
    job_id: str
    status: str
    video_url: str | None = None
    play_url: str | None = None
    errors: list[str] = []


class StatusResponse(BaseModel):
    job_id: str
    status: str
    video_url: str | None = None
    play_url: str | None = None
    errors: list[str] = []


class FeedbackRequest(BaseModel):
    feedback: str = Field(min_length=1, max_length=2000)
