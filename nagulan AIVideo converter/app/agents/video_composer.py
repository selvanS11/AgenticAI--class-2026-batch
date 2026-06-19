from __future__ import annotations

import math
import uuid
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import subprocess

from typing import Final

from ..schemas import VideoPlan


class VideoComposerAgent:
    def compose(
        self,
        *,
        plan: VideoPlan,
        images: list[Path],
        audio_path: Path,
        out_dir: Path,
        fast_mode: bool = False,
        enable_parallax_3d: bool = True,
    ) -> Path:
        out_dir.mkdir(parents=True, exist_ok=True)
        video_path = out_dir / "video.mp4"

        # MoviePy can be extremely slow for minute-long 720p videos because it
        # renders frames in Python. That led to users hitting the UI timeout and
        # jobs getting stuck in "generating" for a long time.
        #
        # To fix this we render the slideshow using ffmpeg directly (C-native),
        # which is *much* faster and far more reliable on Windows.
        _ = enable_parallax_3d  # (kept for backwards compatibility; not used by ffmpeg path)

        # Fast mode should render much quicker (lower resolution + fps).
        w, h = (854, 480) if fast_mode else (1280, 720)
        fps = 15 if fast_mode else 24

        # Ensure we have one image per scene.
        if not images:
            raise ValueError("No images provided to composer")
        scene_images: list[Path] = []
        for i, _scene in enumerate(plan.scenes):
            scene_images.append(images[i % len(images)])

        # Resolve ffmpeg.
        try:
            import imageio_ffmpeg

            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception as e:
            raise RuntimeError(f"ffmpeg not available for video rendering: {e}")

        # Pre-render subtitles as PNGs (no ImageMagick dependency).
        subs_dir = out_dir / "subtitles"
        subs_dir.mkdir(parents=True, exist_ok=True)

        subtitle_paths: list[Path] = []
        for scene in plan.scenes:
            subtitle_text = (getattr(scene, "subtitle", "") or "").strip() or (getattr(scene, "title", "") or "").strip()
            out_png = subs_dir / f"subtitle_{int(scene.index):02d}.png"
            self._render_subtitle_png(text=subtitle_text, out_path=out_png, width=w, height=h)
            subtitle_paths.append(out_png)

        # Build ffmpeg command.
        # We feed ffmpeg one looped image + one looped subtitle png per scene,
        # then concat scenes (no overlap) so duration matches the narration WAV.
        cmd: list[str] = [ffmpeg, "-hide_banner", "-y"]

        seconds_list: list[int] = []
        for scene, img_path, sub_path in zip(plan.scenes, scene_images, subtitle_paths):
            sec = max(1, int(getattr(scene, "seconds", 6) or 6))
            seconds_list.append(sec)
            cmd += ["-loop", "1", "-t", str(sec), "-i", str(img_path)]
            cmd += ["-loop", "1", "-t", str(sec), "-i", str(sub_path)]

        # Audio is the last input.
        cmd += ["-i", str(audio_path)]

        pad_y: Final[int] = 26
        box_h: Final[int] = 170
        sub_y = max(0, int(h - box_h - pad_y))

        filter_parts: list[str] = []
        for i, (scene, sec) in enumerate(zip(plan.scenes, seconds_list)):
            img_in = f"[{2 * i}:v]"
            sub_in = f"[{2 * i + 1}:v]"

            motion = (getattr(scene, "motion", "kenburns") or "kenburns")
            frames = max(1, int(sec * fps))

            img_chain = self._ffmpeg_image_chain(motion=motion, w=w, h=h, fps=fps, frames=frames)
            # Background image stream
            filter_parts.append(f"{img_in}{img_chain},format=rgba[bg{i}]")
            # Subtitle stream (already transparent PNG)
            filter_parts.append(f"{sub_in}scale={w}:{box_h}:flags=lanczos,format=rgba[sub{i}]")

            # Per-scene gentle fades (do not change duration).
            fade = min(0.6, max(0.2, float(sec) * 0.08))
            st_out = max(0.0, float(sec) - fade)

            # Note: overlay filter's `format` option does NOT accept yuv420p
            # (it expects values like yuv420/rgb/auto). We convert to yuv420p
            # after fades instead.
            filter_parts.append(
                f"[bg{i}][sub{i}]overlay=0:{sub_y}:format=auto,"
                f"fade=t=in:st=0:d={fade:.3f},"
                f"fade=t=out:st={st_out:.3f}:d={fade:.3f},"
                f"format=yuv420p[v{i}]"
            )

        concat_inputs = "".join([f"[v{i}]" for i in range(len(seconds_list))])
        filter_parts.append(f"{concat_inputs}concat=n={len(seconds_list)}:v=1:a=0[vout]")

        filter_complex = ";".join(filter_parts)

        tmp_out = out_dir / f"video_tmp_{uuid.uuid4().hex}.mp4"

        # Encoding preset: prioritize speed to avoid users hitting UI timeouts.
        preset = "veryfast" if fast_mode else "faster"

        # Bound render time: prevent jobs from hanging forever.
        total_seconds = int(sum(seconds_list) or 1)
        timeout_s = max(180, int(total_seconds * (10 if fast_mode else 14)))

        cmd += [
            "-filter_complex",
            filter_complex,
            "-map",
            "[vout]",
            "-map",
            f"{2 * len(seconds_list)}:a",
            "-r",
            str(int(fps)),
            "-c:v",
            "libx264",
            "-preset",
            preset,
            "-crf",
            "23",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ac",
            "2",
            "-shortest",
            "-movflags",
            "+faststart",
            str(tmp_out),
        ]

        try:
            r = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=timeout_s,
            )
        except subprocess.TimeoutExpired as e:
            # Persist ffmpeg output so the job is diagnosable.
            try:
                (out_dir / "ffmpeg_timeout.txt").write_text(
                    f"ffmpeg render timed out after {timeout_s}s\n\nCommand:\n{cmd}\n\nOutput:\n{getattr(e, 'stdout', '')}",
                    encoding="utf-8",
                )
            except Exception:
                pass
            raise RuntimeError(f"ffmpeg render timed out after {timeout_s}s")

        if r.returncode != 0 or (not tmp_out.exists()) or tmp_out.stat().st_size < 10_000:
            try:
                (out_dir / "ffmpeg_error.txt").write_text(
                    f"ffmpeg render failed (code={r.returncode})\n\nCommand:\n{cmd}\n\nOutput:\n{r.stdout}",
                    encoding="utf-8",
                )
            except Exception:
                pass
            raise RuntimeError(f"ffmpeg render failed: {r.stdout[-1200:]}")

        # Atomic-ish replace.
        try:
            if video_path.exists():
                video_path.unlink(missing_ok=True)
        except Exception:
            pass
        tmp_out.replace(video_path)
        return video_path

    def _ffmpeg_image_chain(self, *, motion: str, w: int, h: int, fps: int, frames: int) -> str:
        """Return an ffmpeg filter chain to turn a single still image into a scene clip.

        This intentionally stays simple for performance.
        """

        m = (motion or "").strip().lower()
        base = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"

        # NOTE: zoompan is fast in ffmpeg (native). We use it to avoid static slides.
        if m in {"kenburns", "zoom_in"}:
            z = f"1.00+0.06*on/{max(1, frames)}"
            x = "iw/2-(iw/zoom/2)"
            y = "ih/2-(ih/zoom/2)"
            return f"{base},zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={w}x{h}:fps={fps}"

        if m in {"zoom_out"}:
            z = f"1.06-0.06*on/{max(1, frames)}"
            x = "iw/2-(iw/zoom/2)"
            y = "ih/2-(ih/zoom/2)"
            return f"{base},zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={w}x{h}:fps={fps}"

        if m in {"pan_left", "pan_right"}:
            # Use a tiny zoom so we have room to pan.
            z = "1.04"
            if m == "pan_left":
                x = f"(iw-iw/zoom)*(1-on/{max(1, frames)})"
            else:
                x = f"(iw-iw/zoom)*(on/{max(1, frames)})"
            y = "ih/2-(ih/zoom/2)"
            return f"{base},zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={w}x{h}:fps={fps}"

        # static/unknown motion
        return f"{base},fps={fps}"

    def _render_subtitle_png(self, *, text: str, out_path: Path, width: int, height: int) -> Path:
        """Render the subtitle overlay to a transparent PNG.

        ffmpeg overlays this PNG over the scene.
        """

        _ = height  # (reserved for future layout adjustments)

        pad_x = 64
        box_h = 170

        # Always write something (even if empty) so the ffmpeg graph stays simple.
        txt = (text or "").strip()

        img = Image.new("RGBA", (width, box_h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        # Background box
        box = (pad_x, 0, width - pad_x, box_h)
        try:
            draw.rounded_rectangle(box, radius=26, fill=(0, 0, 0, 140))
        except Exception:
            draw.rectangle(box, fill=(0, 0, 0, 140))

        # Font
        font = None
        for f in ["arial.ttf", "C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/segoeui.ttf"]:
            try:
                font = ImageFont.truetype(f, 44)
                break
            except Exception:
                font = None
        if font is None:
            font = ImageFont.load_default()

        if txt:
            # Wrap text
            max_w = (width - 2 * pad_x) - 50
            lines = self._wrap_text(txt, draw=draw, font=font, max_width=max_w)
            lines = lines[:2]  # keep it cinematic
            text_draw = "\n".join(lines)

            # Center text
            bbox = draw.multiline_textbbox((0, 0), text_draw, font=font, spacing=10, align="center")
            tw = bbox[2] - bbox[0]
            th = bbox[3] - bbox[1]
            x = int((width - tw) / 2)
            y = int((box_h - th) / 2)

            # Shadow + main
            shadow = (0, 0, 0, 220)
            draw.multiline_text((x + 2, y + 2), text_draw, font=font, fill=shadow, spacing=10, align="center")
            draw.multiline_text((x, y), text_draw, font=font, fill=(255, 255, 255, 255), spacing=10, align="center")

        out_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(out_path)
        return out_path

    def _wrap_text(self, text: str, *, draw: ImageDraw.ImageDraw, font: ImageFont.ImageFont, max_width: int) -> list[str]:
        words = (text or "").strip().split()
        if not words:
            return [""]

        lines: list[str] = []
        cur: list[str] = []
        for w in words:
            test = " ".join(cur + [w])
            bbox = draw.textbbox((0, 0), test, font=font)
            width_px = bbox[2] - bbox[0]
            if width_px <= max_width or not cur:
                cur.append(w)
            else:
                lines.append(" ".join(cur))
                cur = [w]
        if cur:
            lines.append(" ".join(cur))
        return lines
