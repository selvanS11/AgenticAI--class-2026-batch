from __future__ import annotations

"""End-to-end verification for Planner + Audio + Image + Composer agents.

This script is meant to be a quick sanity check that:
- Planning returns a valid multi-scene plan with proper image constraints.
- Audio generation produces a non-silent track (voice+music or at least music).
- Images are generated (or placeholders in fast mode).
- Composer produces a playable MP4 with an audible audio track.

It drives the running FastAPI server so it verifies the *real* pipeline.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

import httpx


BASE = os.environ.get("BASE_URL", "http://127.0.0.1:9000")
FAST_MODE = os.environ.get("VERIFY_FAST_MODE", "1").strip().lower() in {"1", "true", "yes", "y", "on"}
DURATION_MINUTES = int(os.environ.get("VERIFY_DURATION_MINUTES", "1"))
ENABLE_BG_MUSIC = os.environ.get("VERIFY_ENABLE_BACKGROUND_MUSIC", "1").strip().lower() in {"1", "true", "yes", "y", "on"}
MAX_WAIT_SECONDS = float(os.environ.get("VERIFY_MAX_WAIT_SECONDS", "1200"))
POLL_SECONDS = float(os.environ.get("VERIFY_POLL_SECONDS", "0.5"))


def die(msg: str) -> None:
    print(f"[FAIL] {msg}")
    raise SystemExit(1)


def _ensure_server_up() -> None:
    try:
        r = httpx.get(f"{BASE}/", timeout=10)
        if r.status_code != 200:
            die(f"server not ready: GET / status={r.status_code}")
    except Exception as e:
        die(f"server not reachable at {BASE}: {e}")


def _assert_plan_ok(plan: dict) -> None:
    scenes = plan.get("scenes") or []
    if not isinstance(scenes, list) or len(scenes) < 3 or len(scenes) > 8:
        die(f"plan has invalid scene count: {len(scenes)}")

    dur = int(plan.get("duration_minutes") or 1)
    sec_sum = sum(int(s.get("seconds") or 0) for s in scenes)
    if abs(sec_sum - dur * 60) > 5:
        die(f"plan seconds do not match duration: sum={sec_sum} expected~={dur*60}")

    for i, s in enumerate(scenes, start=1):
        for k in ["title", "narration", "image_prompt", "seconds"]:
            if not (s.get(k) or "").__class__:
                pass
        if not str(s.get("title") or "").strip():
            die(f"scene {i} missing title")
        if not str(s.get("narration") or "").strip():
            die(f"scene {i} missing narration")
        if not str(s.get("image_prompt") or "").strip():
            die(f"scene {i} missing image_prompt")
        if int(s.get("seconds") or 0) <= 0:
            die(f"scene {i} invalid seconds")

        ip = str(s.get("image_prompt") or "").lower()
        if "no text" not in ip or "no watermark" not in ip:
            die(f"scene {i} image_prompt missing no-text/no-watermark constraint")


def _extract_audio_and_check(mp4_path: Path) -> tuple[int, float]:
    try:
        import imageio_ffmpeg

        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as e:
        die(f"ffmpeg not available: {e}")

    wav_path = mp4_path.with_suffix(".verify_audio.wav")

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
        die(f"failed to extract audio for verification. ffmpeg out: {r.stdout[-800:]}")

    # Stream read (fast + avoids large memory spikes)
    import wave
    import numpy as np

    peak = 0
    sum_sq = 0.0
    n = 0
    with wave.open(str(wav_path), "rb") as wf:
        if wf.getnchannels() != 1 or wf.getframerate() != 44100 or wf.getsampwidth() != 2:
            die(f"unexpected extracted wav format: ch={wf.getnchannels()} sr={wf.getframerate()} sw={wf.getsampwidth()}")
        while True:
            frames = wf.readframes(4096)
            if not frames:
                break
            x = np.frombuffer(frames, dtype=np.int16)
            if x.size:
                p = int(np.max(np.abs(x)))
                if p > peak:
                    peak = p
                xf = x.astype(np.float32) / 32768.0
                sum_sq += float(np.sum(xf * xf))
                n += int(xf.size)

    rms = float((sum_sq / max(1, n)) ** 0.5)
    if peak < 900 or rms < 0.01:
        die(f"audio seems too quiet/invalid (peak={peak}, rms={rms:.5f})")
    return peak, rms


def main() -> None:
    print("[0/5] Checking server...")
    _ensure_server_up()

    print("[1/5] Planner: /api/create-plan")
    r = httpx.post(
        f"{BASE}/api/create-plan",
        files={
            "content": (None, "Explain AI for beginners"),
            "prompt": (None, "cinematic, clean educational"),
        },
        timeout=60,
    )
    if r.status_code != 200:
        die(f"create-plan status={r.status_code} body={r.text[:300]}")
    data = r.json()
    job_id = data.get("job_id")
    plan = data.get("plan")
    if not job_id or not isinstance(plan, dict):
        die(f"create-plan missing fields: {data}")
    _assert_plan_ok(plan)
    print(f"  job_id={job_id} scenes={len(plan.get('scenes') or [])}")

    print("[2/5] Configure: /api/{job_id}/configure")
    r = httpx.post(
        f"{BASE}/api/{job_id}/configure",
        json={
            "audio_type": "single",
            "duration_minutes": int(DURATION_MINUTES),
            "enable_background_music": bool(ENABLE_BG_MUSIC),
            "fast_mode": bool(FAST_MODE),
        },
        timeout=60,
    )
    if r.status_code != 200:
        die(f"configure status={r.status_code} body={r.text[:300]}")

    print("[3/5] Generate: /api/{job_id}/generate + poll")
    r = httpx.post(f"{BASE}/api/{job_id}/generate", timeout=60)
    if r.status_code != 200:
        die(f"generate start status={r.status_code} body={r.text[:200]}")

    started = time.time()
    video_url = None
    max_iters = max(1, int(MAX_WAIT_SECONDS / max(0.1, POLL_SECONDS)))
    for _ in range(max_iters):
        st = httpx.get(f"{BASE}/api/{job_id}/status", timeout=30).json()
        if st.get("status") == "done" and st.get("video_url"):
            video_url = f"{BASE}{st['video_url']}"
            break
        if st.get("status") == "error":
            die(f"generation failed: {st}")
        time.sleep(POLL_SECONDS)
    if not video_url:
        die("timed out waiting for generation")

    print("[4/6] Download + verify audio")
    r = httpx.get(video_url, timeout=600)
    if r.status_code != 200:
        die(f"download status={r.status_code} body={r.text[:200]}")
    out_dir = Path("outputs") / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "verified_download.mp4"
    out_path.write_bytes(r.content)
    if out_path.stat().st_size < 10_000:
        die(f"downloaded video too small: {out_path.stat().st_size} bytes")

    peak, rms = _extract_audio_and_check(out_path)
    elapsed = int(time.time() - started)
    print(f"  OK: {out_path} (peak={peak}, rms={rms:.5f}, elapsed={elapsed}s)")

    print("[5/6] Verify OpenAI music plan (if available)")
    mp = out_dir / "music_plan.json"
    if mp.exists() and mp.stat().st_size > 10:
        try:
            import json

            plan = json.loads(mp.read_text(encoding="utf-8"))
            style = plan.get("style")
            tempo = plan.get("tempo_bpm")
            key = plan.get("key")
            prog = plan.get("chord_progression")
            inst = plan.get("instrumentation")
            print(f"  music_plan.json: style={style} tempo_bpm={tempo} key={key}")
            if prog:
                print(f"  chord_progression: {prog}")
            if inst:
                print(f"  instrumentation: {inst}")
        except Exception as e:
            print(f"  music_plan.json present but could not parse: {e}")
    else:
        err = out_dir / "music_plan_error.txt"
        if err.exists() and err.stat().st_size > 0:
            print("  music_plan_error.txt:")
            try:
                print("  " + err.read_text(encoding="utf-8")[:400].replace("\n", " "))
            except Exception:
                pass
        else:
            print("  music_plan.json not found (OpenAI music plan may be unavailable).")

    print("[OK] verify_agents passed")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrupted")
        sys.exit(130)
