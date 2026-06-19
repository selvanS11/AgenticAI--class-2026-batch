from __future__ import annotations

import base64
import math
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from openai import OpenAI

from ..schemas import VideoPlan
from ..config import get_settings


class ImageAgent:
    """Uses uploaded images if provided; otherwise generates placeholder images per scene."""

    def _build_image_prompt(self, *, plan: VideoPlan, scene) -> str:
        """Build a context-rich prompt for image generation.

        We keep it short, visual, and consistent with DALL·E best practices.
        """

        title = (getattr(scene, "title", "") or "").strip()
        narration = (getattr(scene, "narration", "") or "").strip()
        base = (getattr(scene, "image_prompt", "") or "").strip()

        # Avoid very long narration in the image prompt; keep just a hint.
        narr_hint = " ".join(narration.split())
        if len(narr_hint) > 260:
            narr_hint = narr_hint[:260].rsplit(" ", 1)[0].rstrip(",;:") + "…"

        style = " ".join((getattr(plan, "style", "") or "").strip().split())
        vid_title = " ".join((getattr(plan, "title", "") or "").strip().split())

        # Always include negative constraints to reduce unwanted text/watermarks.
        negatives = "No text, no letters, no captions, no subtitles, no watermark, no logo."

        # If the planner already provided a strong prompt, keep it, but add global context.
        if not base:
            base = f"Cinematic still frame (16:9). Scene: {title}.".strip()

        prompt = (
            f"{base}\n\n"
            f"Video title: {vid_title}. Overall style: {style}.\n"
            f"Scene context: {narr_hint}\n\n"
            "Cinematography: realistic lighting, strong composition, shallow depth of field, film color grading. "
            "Camera: 35mm lens. "
            f"{negatives}"
        ).strip()

        # Keep prompts bounded.
        if len(prompt) > 950:
            prompt = prompt[:950].rsplit(" ", 1)[0].strip()
        return prompt

    def generate_images(
        self,
        *,
        plan: VideoPlan,
        out_dir: Path,
        uploaded_images: list[Path],
        force_placeholders: bool = False,
    ) -> list[Path]:
        out_dir.mkdir(parents=True, exist_ok=True)

        if uploaded_images:
            # Normalize uploaded photos so they render correctly in MoviePy:
            # - Apply EXIF orientation (common issue with mobile photos)
            # - Convert to RGB
            # - Downscale very large images (performance + memory)
            norm_dir = out_dir / "uploaded"
            norm_dir.mkdir(parents=True, exist_ok=True)

            normalized: list[Path] = []
            for i, p in enumerate(uploaded_images):
                out_path = norm_dir / f"upload_{i:02d}.jpg"
                try:
                    if out_path.exists() and out_path.stat().st_size > 5_000:
                        normalized.append(out_path)
                        continue
                except Exception:
                    pass

                try:
                    img = self._open_image_best_effort(p)
                    img = ImageOps.exif_transpose(img)
                    img = img.convert("RGB")

                    # Convert to a clean 16:9 frame without chopping off portrait photos.
                    # We use: blurred background (cover) + foreground (contain).
                    img = self._to_16x9_frame(img, out_w=1280, out_h=720)

                    # Downscale huge images (keep aspect ratio).
                    max_dim = 1920
                    w, h = img.size
                    if w > 0 and h > 0:
                        scale = min(1.0, float(max_dim) / float(max(w, h)))
                        if scale < 1.0:
                            img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)

                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    img.save(out_path, quality=92, optimize=True)
                    normalized.append(out_path)
                except Exception:
                    # If anything goes wrong, fall back to the original file.
                    normalized.append(p)

            if not normalized:
                normalized = uploaded_images

            images: list[Path] = []
            for i, _scene in enumerate(plan.scenes):
                images.append(normalized[i % len(normalized)])
            return images

        # (No uploads) Continue with OpenAI/placeholder generation.

        settings = get_settings()

        # Prefer OpenAI images (cinematic) when enabled.
        if (not force_placeholders) and settings.use_openai_images and settings.openai_api_key:
            try:
                client = OpenAI(api_key=settings.openai_api_key, timeout=60.0)
                return self._generate_openai_images(
                    client=client,
                    plan=plan,
                    out_dir=out_dir,
                    model=settings.openai_image_model,
                )
            except Exception:
                # Reliability first - fall back to placeholders.
                pass

        results: list[Path] = []
        for scene in plan.scenes:
            img = Image.new("RGB", (1280, 720), color=(20, 20, 30))
            draw = ImageDraw.Draw(img)
            title = f"{scene.title}"
            body = (scene.image_prompt or "").strip()[:220]
            # Make placeholders feel less like debug output.
            text = title
            if body:
                text = title + "\n\n" + body
            try:
                font = ImageFont.truetype("arial.ttf", 32)
            except Exception:
                font = ImageFont.load_default()
            draw.multiline_text((60, 60), text, fill=(240, 240, 240), font=font, spacing=8)
            out_path = out_dir / f"scene_{scene.index:02d}.png"
            img.save(out_path)
            results.append(out_path)
        return results

    def _open_image_best_effort(self, p: Path) -> Image.Image:
        """Open an image from disk.

        Pillow can't open some common phone formats (e.g., HEIC) in many setups.
        We first try Pillow directly, then fall back to ffmpeg converting to PNG.
        """

        try:
            return Image.open(p)
        except Exception:
            pass

        # ffmpeg fallback
        try:
            import imageio_ffmpeg

            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception as e:
            raise RuntimeError(f"Failed to open image {p.name} and ffmpeg not available: {e}")

        tmp_png = p.with_suffix(p.suffix + ".ffmpeg.png")
        cmd = [ffmpeg, "-hide_banner", "-y", "-i", str(p), str(tmp_png)]
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if r.returncode != 0 or (not tmp_png.exists()) or tmp_png.stat().st_size < 2_000:
            raise RuntimeError(f"ffmpeg could not decode image {p.name}: {r.stdout[-800:]}")
        return Image.open(tmp_png)

    def _to_16x9_frame(self, img: Image.Image, *, out_w: int, out_h: int) -> Image.Image:
        """Convert any aspect ratio to a cinematic 16:9 frame.

        - Background: blurred, center-cropped cover
        - Foreground: contained full image (no cropping) with subtle shadow
        """

        # 1) Background cover (crop to fill, no distortion)
        bg = img.copy()
        try:
            bg = ImageOps.fit(bg, (out_w, out_h), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
        except Exception:
            try:
                bg = ImageOps.fit(bg, (out_w, out_h))
            except Exception:
                bg = bg.resize((out_w, out_h))
        try:
            from PIL import ImageFilter

            bg = bg.filter(ImageFilter.GaussianBlur(radius=18))
        except Exception:
            pass

        # Darken background slightly to improve contrast.
        try:
            overlay = Image.new("RGB", (out_w, out_h), (0, 0, 0))
            bg = Image.blend(bg, overlay, alpha=0.22)
        except Exception:
            pass

        canvas = bg

        # 2) Foreground contain (keep full photo visible)
        fg = img.copy()
        iw, ih = fg.size
        if iw <= 0 or ih <= 0:
            return canvas

        scale = min(out_w / float(iw), out_h / float(ih))
        nw = max(1, int(math.floor(iw * scale)))
        nh = max(1, int(math.floor(ih * scale)))
        try:
            fg = fg.resize((nw, nh), Image.Resampling.LANCZOS)
        except Exception:
            fg = fg.resize((nw, nh))

        x = int((out_w - nw) / 2)
        y = int((out_h - nh) / 2)

        # Soft shadow behind the foreground.
        try:
            from PIL import ImageFilter

            shadow = Image.new("RGBA", (nw + 40, nh + 40), (0, 0, 0, 0))
            sd = ImageDraw.Draw(shadow)
            sd.rounded_rectangle((20, 20, 20 + nw, 20 + nh), radius=28, fill=(0, 0, 0, 150))
            shadow = shadow.filter(ImageFilter.GaussianBlur(radius=10))
            canvas_rgba = canvas.convert("RGBA")
            canvas_rgba.alpha_composite(shadow, dest=(x - 20, y - 20))
            canvas = canvas_rgba.convert("RGB")
        except Exception:
            pass

        # Paste foreground.
        try:
            canvas.paste(fg, (x, y))
        except Exception:
            canvas = canvas.convert("RGB")
            canvas.paste(fg, (x, y))

        return canvas

    def _generate_openai_images(
        self,
        *,
        client: OpenAI,
        plan: VideoPlan,
        out_dir: Path,
        model: str,
    ) -> list[Path]:
        results: list[Path] = []
        for scene in plan.scenes:
            out_path = out_dir / f"scene_{scene.index:02d}.png"

            # Cache: if an image already exists for this scene, reuse it.
            try:
                if out_path.exists() and out_path.stat().st_size > 10_000:
                    results.append(out_path)
                    continue
            except Exception:
                pass

            prompt = self._build_image_prompt(plan=plan, scene=scene)
            resp = client.images.generate(
                model=model,
                prompt=prompt,
                size="1792x1024",  # close to 16:9
                response_format="b64_json",
            )
            b64 = resp.data[0].b64_json
            if not b64:
                raise RuntimeError("OpenAI image response missing b64_json")
            png = base64.b64decode(b64)
            out_path.write_bytes(png)

            # Ensure final size is 1280x720 for the compositor.
            try:
                img = Image.open(out_path).convert("RGB")
                img = img.resize((1280, 720), Image.Resampling.LANCZOS)
                img.save(out_path)
            except Exception:
                pass

            results.append(out_path)
        return results
