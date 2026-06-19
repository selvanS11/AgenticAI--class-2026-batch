from __future__ import annotations

import os
from dataclasses import dataclass

from typing import Final

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    openai_api_key: str | None
    # Planner
    openai_planner_model: str = "gpt-4o-mini"
    use_openai_planner: bool = True

    # Text-to-speech
    openai_tts_model: str = "gpt-4o-mini-tts"
    openai_tts_voice_female: str = "nova"
    openai_tts_voice_male: str = "onyx"
    openai_tts_speed: float = 1.0
    use_openai_tts: bool = True

    # Images
    openai_image_model: str = "dall-e-3"
    use_openai_images: bool = True

    # Background music (local synth)
    enable_background_music: bool = True
    # Default volume for background music.
    # NOTE: Higher values can make the synth sound harsh/noisy after mixing.
    # Keep this conservative; users can raise MUSIC_VOLUME if needed.
    music_volume: float = 0.18
    # Music style preset. Use "auto" to infer a style from the plan/content
    # so different videos don't all sound the same.
    # Default to cinematic because it consistently sounds like "theme music".
    # You can still set MUSIC_STYLE=auto if you want variation per video.
    music_style: str = "cinematic"

    # Video composition
    # When enabled, composer uses a parallax-like (fake 3D) effect for depth.
    enable_parallax_3d: bool = True

    # Fallbacks
    # Enable offline TTS fallback by default so voice generation works even when
    # OpenAI TTS is unavailable / rate-limited / misconfigured.
    allow_pyttsx3_fallback: bool = True

    port: int = 9000
    output_dir: str = "outputs"


_TRUE: Final[set[str]] = {"1", "true", "yes", "y", "on"}


def _env_bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in _TRUE


def _env_float(name: str, default: float) -> float:
    v = os.environ.get(name)
    if v is None:
        return default
    try:
        return float(v)
    except Exception:
        return default


def get_settings() -> Settings:
    load_dotenv(override=False)
    key = os.environ.get("OPENAI_API_KEY")
    port = int(os.environ.get("PORT", "9000"))
    return Settings(
        openai_api_key=key,
        openai_planner_model=os.environ.get("OPENAI_PLANNER_MODEL", "gpt-4o-mini"),
        use_openai_planner=_env_bool("USE_OPENAI_PLANNER", True),
        openai_tts_model=os.environ.get("OPENAI_TTS_MODEL", "gpt-4o-mini-tts"),
        openai_tts_voice_female=os.environ.get("OPENAI_TTS_VOICE_FEMALE", "nova"),
        openai_tts_voice_male=os.environ.get("OPENAI_TTS_VOICE_MALE", "onyx"),
        openai_tts_speed=_env_float("OPENAI_TTS_SPEED", 1.0),
        use_openai_tts=_env_bool("USE_OPENAI_TTS", True),
        openai_image_model=os.environ.get("OPENAI_IMAGE_MODEL", "dall-e-3"),
        use_openai_images=_env_bool("USE_OPENAI_IMAGES", True),
        enable_background_music=_env_bool("ENABLE_BACKGROUND_MUSIC", True),
        # Keep default in sync with Settings.music_volume.
        music_volume=_env_float("MUSIC_VOLUME", 0.18),
        music_style=os.environ.get("MUSIC_STYLE", "cinematic"),
        enable_parallax_3d=_env_bool("ENABLE_PARALLAX_3D", True),
        allow_pyttsx3_fallback=_env_bool("ALLOW_PYTTSX3_FALLBACK", True),
        port=port,
        output_dir=os.environ.get("OUTPUT_DIR", "outputs"),
    )
