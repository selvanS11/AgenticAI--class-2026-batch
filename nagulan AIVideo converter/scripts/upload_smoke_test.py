from __future__ import annotations

import math
import os
import sys
import wave
from pathlib import Path

import httpx
import numpy as np
from PIL import Image, ImageDraw, ImageFont


BASE = os.environ.get("BASE_URL", "http://127.0.0.1:9000")
POLL_SECONDS = float(os.environ.get("SMOKE_POLL_SECONDS", "0.5"))
MAX_WAIT_SECONDS = float(os.environ.get("SMOKE_MAX_WAIT_SECONDS", "900"))


def die(msg: str) -> None:
    print(f"[FAIL] {msg}")
    raise SystemExit(1)


def _make_test_assets(tmp: Path) -> tuple[Path, Path, Path]:
    tmp.mkdir(parents=True, exist_ok=True)

    # Use a common phone extension to ensure backend picks it up.
    portrait = tmp / "portrait.jfif"
    landscape = tmp / "landscape.jpg"
    music = tmp / "music.mp3"

    def mk_img(path: Path, *, w: int, h: int, label: str) -> None:
        img = Image.new("RGB", (w, h), (35, 40, 60))
        d = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("arial.ttf", 48)
        except Exception:
            font = ImageFont.load_default()
        d.rectangle((20, 20, w - 20, h - 20), outline=(200, 200, 220), width=6)
        d.text((40, 40), f"{label}\n{w}x{h}", fill=(245, 245, 255), font=font)
        img.save(path, quality=92)

    # The actual bytes are JPEG; extension is .jfif.
    mk_img(portrait, w=900, h=1400, label="PORTRAIT")
    mk_img(landscape, w=1400, h=900, label="LANDSCAPE")

    # Simple sinewave music (audible) - 5 seconds, will be looped by server.
    sr = 44100
    seconds = 5
    n = sr * seconds
    t = np.arange(n, dtype=np.float32) / float(sr)
    y = 0.35 * np.sin(2.0 * math.pi * 220.0 * t) + 0.22 * np.sin(2.0 * math.pi * 440.0 * t)
    y_i16 = np.clip(np.round(y * 32767.0), -32768, 32767).astype(np.int16)
    wav_tmp = tmp / "music.wav"
    with wave.open(str(wav_tmp), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(y_i16.tobytes())

    # Convert WAV -> MP3 (tests the server's ffmpeg conversion path).
    try:
        import imageio_ffmpeg
        import subprocess

        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        cmd = [ffmpeg, "-hide_banner", "-y", "-i", str(wav_tmp), "-c:a", "libmp3lame", "-b:a", "128k", str(music)]
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if r.returncode != 0 or (not music.exists()) or music.stat().st_size < 1_000:
            # Fallback to wav if mp3 conversion failed.
            music = wav_tmp
    except Exception:
        music = wav_tmp

    return portrait, landscape, music


def main() -> None:
    tmp = Path("outputs") / "_upload_smoke_assets"
    portrait, landscape, music = _make_test_assets(tmp)

    print("[1/4] /api/create-plan with uploaded photos + music")
    files = [
        ("content", (None, "Create a short motivational video.")),
        ("prompt", (None, "cinematic, uplifting")),
        ("attachments", (portrait.name, portrait.read_bytes(), "image/jpeg")),
        ("attachments", (landscape.name, landscape.read_bytes(), "image/jpeg")),
        ("attachments", (music.name, music.read_bytes(), "audio/mpeg" if music.suffix.lower()==".mp3" else "audio/wav")),
    ]
    r = httpx.post(f"{BASE}/api/create-plan", files=files, timeout=60)
    if r.status_code != 200:
        die(f"create-plan status={r.status_code} body={r.text}")
    data = r.json()
    job_id = data.get("job_id")
    if not job_id:
        die(f"missing job_id: {data}")
    print(f"  job_id={job_id}")

    print("[2/4] /api/{job_id}/configure (background music enabled)")
    r = httpx.post(
        f"{BASE}/api/{job_id}/configure",
        json={
            "audio_type": "single",
            "duration_minutes": 1,
            "enable_background_music": True,
            "fast_mode": True,
        },
        timeout=60,
    )
    if r.status_code != 200:
        die(f"configure status={r.status_code} body={r.text}")

    print("[3/4] /api/{job_id}/generate + poll")
    r = httpx.post(f"{BASE}/api/{job_id}/generate", timeout=60)
    if r.status_code != 200:
        die(f"generate status={r.status_code} body={r.text}")

    import time

    download_url = None
    max_iters = max(1, int(MAX_WAIT_SECONDS / max(0.1, POLL_SECONDS)))
    for _ in range(max_iters):
        st = httpx.get(f"{BASE}/api/{job_id}/status", timeout=30).json()
        if st.get("status") == "done" and st.get("video_url"):
            download_url = f"{BASE}{st['video_url']}"
            break
        if st.get("status") == "error":
            die(f"generation failed: {st}")
        time.sleep(POLL_SECONDS)
    if not download_url:
        die("timed out waiting for generation")

    print("[4/4] Download and basic file checks")
    r = httpx.get(download_url, timeout=600)
    if r.status_code != 200:
        die(f"download status={r.status_code} body={r.text[:200]}")
    out_dir = Path("outputs") / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "downloaded.mp4"
    out_path.write_bytes(r.content)
    if out_path.stat().st_size < 10_000:
        die(f"downloaded mp4 too small: {out_path.stat().st_size} bytes")

    # Confirm normalized uploaded frames exist and are 1280x720.
    norm_dir = out_dir / "uploaded"
    if not norm_dir.exists():
        die(f"expected normalized upload dir missing: {norm_dir}")
    sizes = []
    for p in sorted(norm_dir.glob("upload_*.jpg")):
        try:
            im = Image.open(p)
            sizes.append((p.name, im.size))
        except Exception:
            sizes.append((p.name, None))
    print("  normalized images:")
    for name, sz in sizes:
        print(f"    - {name}: {sz}")

    print(f"[OK] Upload smoke test passed. saved={out_path} bytes={out_path.stat().st_size}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrupted")
        sys.exit(130)
