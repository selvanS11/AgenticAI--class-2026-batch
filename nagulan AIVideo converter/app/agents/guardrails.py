from __future__ import annotations

import re


class GuardrailError(Exception):
    pass


_BANNED = [
    r"\bsexual\b",
    r"\bchild\b",
    r"\bhate\b",
    r"\bterror\b",
    r"\bweapon\b",
]


def validate_user_text(content: str, prompt: str) -> None:
    text = f"{content}\n{prompt}".lower()
    for pat in _BANNED:
        if re.search(pat, text):
            raise GuardrailError(
                "Your request appears to include restricted content. "
                "Please remove unsafe topics and try again."
            )


def validate_attachments(filenames: list[str]) -> None:
    # Allow common image formats + docs + optional user-provided background music.
    # (Music is optional; if provided it can be used as background audio.)
    allowed = {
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
        ".txt",
        ".pdf",
        ".docx",
        ".wav",
        ".mp3",
        ".m4a",
        ".aac",
        ".ogg",
        ".flac",
    }
    for name in filenames:
        lower = name.lower()
        ext = "." + lower.split(".")[-1] if "." in lower else ""
        if ext and ext not in allowed:
            raise GuardrailError(
                f"Unsupported attachment format: {name}. Allowed: {sorted(allowed)}"
            )


def validate_plan(plan) -> None:
    """Basic sanity checks so we don't generate garbage videos."""

    if plan is None:
        raise GuardrailError("Missing plan")
    scenes = getattr(plan, "scenes", None) or []
    if not scenes:
        raise GuardrailError("Plan has no scenes")
    if len(scenes) > 12:
        raise GuardrailError("Plan has too many scenes (max 12)")

    total = 0
    for i, s in enumerate(scenes, start=1):
        title = (getattr(s, "title", "") or "").strip()
        narr = (getattr(s, "narration", "") or "").strip()
        imgp = (getattr(s, "image_prompt", "") or "").strip()
        if not title:
            raise GuardrailError(f"Scene {i} missing title")
        if not narr:
            raise GuardrailError(f"Scene {i} missing narration")
        if not imgp:
            raise GuardrailError(f"Scene {i} missing image_prompt")
        sec = int(getattr(s, "seconds", 0) or 0)
        if sec <= 0:
            raise GuardrailError(f"Scene {i} has invalid seconds")
        total += sec

    if total <= 0:
        raise GuardrailError("Invalid total duration")
