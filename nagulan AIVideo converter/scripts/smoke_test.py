from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx


def _assert_download_has_audible_audio(*, mp4_path: Path) -> None:
    """Fail the smoke test if the resulting video has effectively silent audio."""

    try:
        import imageio_ffmpeg

        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as e:
        die(f"ffmpeg not available to validate audio: {e}")

    # Extract mono PCM so we can compute simple stats.
    wav_path = mp4_path.with_suffix(".audio_check.wav")
    import subprocess

    cmd = [
        ffmpeg,
        "-hide_banner",
        "-y",
        "-i",
        str(mp4_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "44100",
        "-c:a",
        "pcm_s16le",
        str(wav_path),
    ]
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if r.returncode != 0 or (not wav_path.exists()) or wav_path.stat().st_size < 10_000:
        die(f"failed to extract audio for validation. ffmpeg out: {r.stdout[-800:]}")

    import wave
    import numpy as np

    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        n = wf.getnframes()
        frames = wf.readframes(n)
    x = np.frombuffer(frames, dtype=np.int16)
    peak = int(np.max(np.abs(x))) if x.size else 0
    rms = float(np.sqrt(np.mean((x.astype(np.float32) / 32768.0) ** 2))) if x.size else 0.0

    # Thresholds chosen to catch the reported issue (near-silent or just hiss),
    # while allowing normal narration+music mixes.
    if peak < 900 or rms < 0.01:
        die(f"audio seems too quiet/invalid (peak={peak}, rms={rms:.5f}). Expected narration/music.")


BASE = os.environ.get("BASE_URL", "http://127.0.0.1:9000")
POLL_SECONDS = float(os.environ.get("SMOKE_POLL_SECONDS", "0.5"))
# OpenAI images + TTS can take a while, so default to a more forgiving timeout.
# Optional toggles to make the smoke test faster / offline-safe.
SMOKE_FAST_MODE = os.environ.get("SMOKE_FAST_MODE", "0").strip().lower() in {"1", "true", "yes", "y", "on"}
SMOKE_DURATION_MINUTES = int(os.environ.get("SMOKE_DURATION_MINUTES", "1"))
SMOKE_ENABLE_BACKGROUND_MUSIC = os.environ.get("SMOKE_ENABLE_BACKGROUND_MUSIC", "1").strip().lower() in {"1", "true", "yes", "y", "on"}
MAX_WAIT_SECONDS = float(os.environ.get("SMOKE_MAX_WAIT_SECONDS", "1200"))


def _set_env_cmd_example() -> str:
    return (
        "PowerShell:  $env:SMOKE_MAX_WAIT_SECONDS='1200'; a\\Scripts\\python.exe scripts\\smoke_test.py\n"
        "CMD:        set SMOKE_MAX_WAIT_SECONDS=1200 & a\\Scripts\\python.exe scripts\\smoke_test.py"
    )


def die(msg: str) -> None:
    print(f"[FAIL] {msg}")
    print("\nTip: generation with OpenAI images/TTS can take several minutes.")
    print("You can increase the wait time with:\n" + _set_env_cmd_example())
    raise SystemExit(1)


def main() -> None:
    print("[1/4] Planning agent: /api/create-plan")
    r = httpx.post(
        f"{BASE}/api/create-plan",
        files={
            "content": (None, "Explain AI for beginners"),
            "prompt": (None, "clean educational"),
        },
        timeout=60,
    )
    if r.status_code != 200:
        die(f"create-plan status={r.status_code} body={r.text}")
    data = r.json()
    job_id = data.get("job_id")
    plan = data.get("plan")
    if not job_id or not plan:
        die(f"create-plan missing fields: {data}")
    print(f"  job_id={job_id}")

    print("[2/4] Plan update: /api/{job_id}/plan")
    plan["title"] = "Edited Title"
    if plan.get("scenes"):
        plan["scenes"][0]["title"] = "Edited Scene 1"
    r = httpx.post(
        f"{BASE}/api/{job_id}/plan",
        json={"plan": plan},
        timeout=60,
    )
    if r.status_code != 200:
        die(f"update plan status={r.status_code} body={r.text}")

    print("[3/4] Configure: /api/{job_id}/configure + status")
    r = httpx.post(
        f"{BASE}/api/{job_id}/configure",
        json={
            "audio_type": "single",
            "duration_minutes": SMOKE_DURATION_MINUTES,
            "enable_background_music": SMOKE_ENABLE_BACKGROUND_MUSIC,
            "fast_mode": SMOKE_FAST_MODE,
        },
        timeout=60,
    )
    if r.status_code != 200:
        die(f"configure status={r.status_code} body={r.text}")
    r = httpx.get(f"{BASE}/api/{job_id}/status", timeout=30)
    if r.status_code != 200:
        die(f"status status={r.status_code} body={r.text}")
    st = r.json()
    if st.get("status") != "configured":
        die(f"expected configured, got {st}")

    print("[4/4] Generate video: /api/{job_id}/generate + poll status + download")
    r = httpx.post(f"{BASE}/api/{job_id}/generate", timeout=60)
    if r.status_code != 200:
        die(f"generate start status={r.status_code} body={r.text}")

    # Poll status until done
    download_url: str | None = None
    # With OpenAI images+TTS enabled, generation can take several minutes.
    max_iters = max(1, int(MAX_WAIT_SECONDS / max(0.1, POLL_SECONDS)))
    for _ in range(max_iters):
        try:
            st = httpx.get(f"{BASE}/api/{job_id}/status", timeout=30).json()
        except Exception as e:
            # Occasionally on Windows, the dev server may restart mid-run
            # (file watcher / transient error). Retry polling instead of failing.
            import time

            time.sleep(POLL_SECONDS)
            continue
        if st.get("status") == "done" and st.get("video_url"):
            download_url = f"{BASE}{st['video_url']}"
            break
        if st.get("status") == "error":
            die(f"generation failed: {st}")
        import time

        time.sleep(POLL_SECONDS)

    if not download_url:
        die("timed out waiting for generation")

    r = httpx.get(download_url, timeout=600)
    if r.status_code != 200:
        die(f"download status={r.status_code} body={r.text[:200]}")
    out_dir = Path("outputs") / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "downloaded.mp4"
    out_path.write_bytes(r.content)
    if out_path.stat().st_size < 10_000:
        die(f"downloaded video too small: {out_path.stat().st_size} bytes")
    print(f"  saved: {out_path} ({out_path.stat().st_size} bytes)")

    # Extra validation: ensure audio track is not effectively silent.
    _assert_download_has_audible_audio(mp4_path=out_path)

    print("[OK] smoke test passed")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrupted")
        sys.exit(130)
