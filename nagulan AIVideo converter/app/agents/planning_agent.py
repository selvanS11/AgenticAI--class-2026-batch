from __future__ import annotations

import json
import re
import concurrent.futures
from typing import Any

from openai import OpenAI

from ..schemas import PlanScene, VideoPlan


_ALLOWED_MOTIONS: set[str] = {
    "kenburns",
    "pan_left",
    "pan_right",
    "zoom_in",
    "zoom_out",
    "static",
}

_ALLOWED_TRANSITIONS: set[str] = {
    "cut",
    "crossfade",
    "fade_to_black",
}


def _trim_narration(narration: str, *, max_words: int = 55, max_chars: int = 650, max_sentences: int = 2) -> str:
    """Make narration concise and TTS-friendly.

    We enforce brevity even if an LLM returns overly verbose text.
    """

    txt = " ".join((narration or "").strip().split())
    if not txt:
        return " "

    # Prefer keeping whole sentences.
    # Split on sentence-ending punctuation. (Best-effort; works well enough for English.)
    parts = re.split(r"(?<=[.!?])\s+", txt)
    parts = [p.strip() for p in parts if p.strip()]
    if parts:
        txt = " ".join(parts[: max(1, int(max_sentences))]).strip()

    # Word cap.
    words = [w for w in re.split(r"\s+", txt) if w]
    if len(words) > int(max_words):
        txt = " ".join(words[: int(max_words)]).strip()
        # Avoid ending mid-thought if possible.
        txt = txt.rstrip(",;:")
        if txt and txt[-1] not in ".!?":
            txt += "."

    # Char cap.
    if len(txt) > int(max_chars):
        txt = txt[: int(max_chars)].rsplit(" ", 1)[0].rstrip(",;:")
        if txt and txt[-1] not in ".!?":
            txt += "."

    return txt or " "


def _infer_topic(content: str) -> str:
    """Infer a short topic/title from the user's content.

    Used for fallback planning when the input is short and doesn't contain headings.
    """

    first_line = (content or "").replace("\r", "").split("\n")[0].strip()
    # Remove common instruction prefixes.
    topic = re.sub(
        r"(?i)^(explain|describe|tell me about|what is|write about|make a video about|create a video about|generate a video about|summarize)\s+",
        "",
        first_line,
    ).strip(" .:-")
    if not topic:
        # Try a few words from the full content.
        words = [w for w in re.split(r"\s+", (content or "").strip()) if w]
        topic = " ".join(words[:6]).strip(" .:-")
    return topic or "Generated Video"


def _normalize_plan(*, plan: VideoPlan, duration_minutes: int) -> VideoPlan:
    """Normalize a plan so it is consistent and UI-friendly.

    Ensures:
    - duration_minutes matches requested value
    - 3..8 scenes
    - sequential indexes
    - valid motion/transition
    - scene.seconds sums to duration_minutes*60 (within rounding)
    """

    scenes = list(getattr(plan, "scenes", None) or [])
    # Guard: empty scenes => let caller fall back.
    if not scenes:
        return plan.model_copy(update={"duration_minutes": duration_minutes, "scenes": []})

    # Clamp scene count.
    if len(scenes) > 8:
        scenes = scenes[:8]

    target_total = max(30, int(duration_minutes) * 60)
    total = 0
    cleaned: list[PlanScene] = []
    for i, s in enumerate(scenes, start=1):
        title = (getattr(s, "title", "") or "").strip() or f"Scene {i}"
        narration = _trim_narration((getattr(s, "narration", "") or "").strip() or " ")
        subtitle = (getattr(s, "subtitle", "") or "").strip() or title
        if len(subtitle) > 90:
            subtitle = subtitle[:87].rstrip() + "…"
        image_prompt = (getattr(s, "image_prompt", "") or "").strip() or f"Cinematic image of {title}."
        # Enforce "no text" guardrails so images don't come back with captions/watermarks.
        # Users often report "planning not proper" when prompts produce text-heavy images.
        ip_lower = image_prompt.lower()
        must = "no text, no captions, no watermark"
        if "no watermark" not in ip_lower or "no text" not in ip_lower:
            # Keep it short and append the constraint.
            image_prompt = (image_prompt.rstrip(". ") + ". " + must + ".").strip()

        if len(image_prompt) > 900:
            image_prompt = image_prompt[:900]

        motion = (getattr(s, "motion", "") or "").strip().lower() or "kenburns"
        if motion not in _ALLOWED_MOTIONS:
            motion = "kenburns"
        transition = (getattr(s, "transition", "") or "").strip().lower() or "crossfade"
        if transition not in _ALLOWED_TRANSITIONS:
            transition = "crossfade"

        sec = int(getattr(s, "seconds", 0) or 0)
        if sec <= 0:
            sec = max(6, target_total // max(1, len(scenes)))
        sec = max(1, min(600, sec))
        total += sec

        cleaned.append(
            PlanScene(
                index=i,
                title=title[:80],
                narration=narration[:1600],
                subtitle=subtitle[:90],
                image_prompt=image_prompt,
                motion=motion,
                transition=transition,
                seconds=sec,
            )
        )

    # If too few scenes, let caller decide to fallback (we don't want to invent content here).
    if len(cleaned) < 3:
        return plan.model_copy(update={"duration_minutes": duration_minutes, "scenes": cleaned})

    if total <= 0:
        # Shouldn't happen, but keep safe.
        base = max(6, target_total // len(cleaned))
        cleaned = [s.model_copy(update={"seconds": base}) for s in cleaned]
        total = base * len(cleaned)

    # Rescale seconds to match target duration.
    if abs(total - target_total) > 2:
        scale = float(target_total) / float(total)
        new_secs: list[int] = []
        for s in cleaned:
            new_secs.append(max(1, min(600, int(round(int(s.seconds) * scale)))))
        # Fix rounding drift in last scene.
        drift = target_total - sum(new_secs)
        new_secs[-1] = max(1, min(600, new_secs[-1] + int(drift)))
        cleaned = [s.model_copy(update={"seconds": new_secs[i]}) for i, s in enumerate(cleaned)]

    return plan.model_copy(update={"duration_minutes": duration_minutes, "scenes": cleaned})


def _estimate_speech_wpm(style: str) -> float:
    """Return a conservative words-per-minute estimate.

    This is used to size narration so we don't create long silent pads when
    scenes are re-timed to longer durations.
    """

    s = (style or "").lower()
    # Slower for cinematic/relaxed, faster for educational/energetic.
    if any(k in s for k in ["calm", "cinematic", "narration", "story", "relaxed"]):
        return 135.0
    if any(k in s for k in ["fast", "quick", "energetic"]):
        return 165.0
    return 150.0


def _target_words_for_seconds(seconds: int, *, wpm: float) -> int:
    seconds = max(1, int(seconds))
    # IMPORTANT: In cinematic videos it's fine (often desirable) to leave space for
    # visuals + music. If we try to fully fill long scenes with speech, fallback
    # logic adds repetitive filler and the result sounds like it's "reading the plan".
    #
    # So we cap the effective seconds for narration sizing.
    # Keep narration concise even for long scenes.
    effective_seconds = min(seconds, 14)
    # Aim slightly under "full" so we don't have to truncate TTS audio.
    return max(4, int(round((wpm / 60.0) * effective_seconds * 0.85)))


def _pad_narration_to_time(narration: str, *, seconds: int, style: str) -> str:
    """Ensure narration has enough words to roughly fill the scene duration.

    When duration is increased (e.g., 4 minutes) we rescale scene seconds.
    Without this, TTS produces a short clip and we pad the rest with silence,
    causing a long gap between words.
    """

    base = _trim_narration(narration)
    if not base:
        base = " "
    # Normalize whitespace to reduce long pauses caused by newlines.
    base = " ".join(base.split())

    # Count words (simple split)
    words = [w for w in re.split(r"\s+", base) if w]
    wpm = _estimate_speech_wpm(style)
    target = _target_words_for_seconds(seconds, wpm=wpm)
    if len(words) >= target:
        return base

    # Add gentle filler that sounds natural and avoids awkward long silences.
    # Keep filler short sentences.
    filler_bank = [
        "Let’s break it down step by step.",
        "Here’s the key idea to remember.",
        "Notice how this connects to the previous point.",
        "Now, a quick example to make it clear.",
        "In simple terms, this is what’s happening.",
        "And that’s why it matters.",
    ]

    out = base
    i = 0
    # Add filler until we reach roughly target words, with a hard cap to avoid huge text.
    while len(words) < target and len(out) < 1800:
        out += " " + filler_bank[i % len(filler_bank)]
        i += 1
        words = [w for w in re.split(r"\s+", out) if w]
    return out.strip()


def _infer_duration_minutes(text: str) -> int | None:
    """Best-effort duration inference.

    If the user writes things like "2 minutes" or "3 min" in the content/prompt,
    we use it to seed the plan duration. The UI duration selector still overrides
    this later via /configure.
    """

    m = re.search(r"\b(\d{1,2})\s*(minutes|minute|min)\b", text.lower())
    if not m:
        return None
    try:
        v = int(m.group(1))
        if 1 <= v <= 30:
            return v
    except Exception:
        return None
    return None


def _clean_json(text: str) -> str:
    """Best-effort extraction of a JSON object from an LLM response."""

    # Remove markdown code fences if present.
    text = re.sub(r"^```(json)?\s*", "", text.strip(), flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text.strip())
    # Try to extract the first JSON object.
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text


def _fallback_plan(content: str, prompt: str, duration_minutes: int = 1) -> VideoPlan:
    """Deterministic fallback plan.

    Must be safe and reasonably cinematic without reading the full raw content.
    In earlier versions this echoed the entire content (e.g., resumes), causing
    the video to "read the plan".
    """

    def _clean_lines(txt: str) -> list[str]:
        return [ln.strip() for ln in (txt or "").replace("\r", "").split("\n") if ln.strip()]

    def _is_heading(line: str) -> bool:
        if not line:
            return False
        # All-caps headings are common in resumes.
        if len(line) <= 2:
            return False
        if line.isupper() and len(line) <= 60:
            return True
        # Also treat lines ending with ':' as headings.
        if line.endswith(":") and len(line) <= 60:
            return True
        return False

    def _extract_sections(txt: str) -> list[tuple[str, str]]:
        lines = _clean_lines(txt)
        if not lines:
            return []
        sections: list[tuple[str, list[str]]] = []
        cur_title = "Overview"
        cur_buf: list[str] = []
        for ln in lines:
            if _is_heading(ln):
                if cur_buf:
                    sections.append((cur_title, cur_buf))
                cur_title = ln.strip(":").title()
                cur_buf = []
            else:
                cur_buf.append(ln)
        if cur_buf:
            sections.append((cur_title, cur_buf))

        # Merge very small sections into the previous one.
        merged: list[tuple[str, str]] = []
        for title, buf in sections:
            body = " ".join(buf)
            body = re.sub(r"\s+", " ", body).strip()
            if merged and len(body) < 120:
                pt, pb = merged[-1]
                merged[-1] = (pt, (pb + " " + body).strip())
            else:
                merged.append((title, body))
        return merged

    def _summarize(title: str, body: str) -> str:
        # crude but avoids reading raw lists/tables. Keep it short and spoken.
        body = re.sub(r"\s+", " ", (body or "")).strip()
        if not body:
            return f"Here’s a quick look at {title.lower()}."
        # Take first ~28 words.
        words = body.split()
        snippet = " ".join(words[:28])
        if len(words) > 28:
            snippet += " …"
        if title.lower() in {"overview", "profile summary"}:
            return _trim_narration(f"Here’s a quick overview: {snippet}")
        return _trim_narration(f"{title}: {snippet}")

    total_seconds = max(60, duration_minutes * 60)
    # Keep plans consistently multi-scene for a better UX.
    scene_count = int(min(8, max(4, total_seconds // 30)))
    seconds_per_scene = int(max(8, total_seconds // scene_count))
    remainder_seconds = int(total_seconds - (seconds_per_scene * scene_count))
    remainder_seconds = max(0, remainder_seconds)

    sections = _extract_sections(content)
    if not sections:
        sections = [("Overview", re.sub(r"\s+", " ", (content or "").strip())[:800])]

    # If input is short/unstructured, generate a simple multi-scene outline so the plan
    # doesn't collapse to 1 scene.
    topic = _infer_topic(content)
    outline = ["Hook", "What It Is", "How It Works", "Everyday Examples", "Benefits", "Limits", "Safety & Ethics", "Takeaway"]
    if len(sections) == 1 and (sections[0][0] or "").strip().lower() in {"overview"}:
        sections = [(t, f"A short, beginner-friendly explanation of {topic}. Section: {t}.") for t in outline]
    if len(sections) < int(scene_count):
        existing = {str(t or "").strip().lower() for t, _ in sections}
        for t in outline:
            if len(sections) >= int(scene_count):
                break
            k = t.strip().lower()
            if k in existing:
                continue
            sections.append((t, f"A short, beginner-friendly explanation of {topic}. Section: {t}."))
            existing.add(k)
        while len(sections) < int(scene_count):
            n = len(sections) + 1
            sections.append((f"Scene {n}", f"A short, beginner-friendly explanation of {topic}."))

    # Choose up to scene_count sections, preferring meaningful resume headings.
    preferred = [
        "Profile Summary",
        "Academic Details",
        "Education",
        "Technical Skills",
        "Projects",
        "Other Python Projects",
        "Trainings Undertaken",
        "Experience",
        "Special Interests",
        "Future Aspirations",
    ]

    def _rank(t: str) -> int:
        t2 = (t or "").strip().title()
        try:
            return preferred.index(t2)
        except Exception:
            return 999

    ordered = sorted(sections, key=lambda x: (_rank(x[0]), sections.index(x)))
    picked = ordered[: int(scene_count)]

    scenes: list[PlanScene] = []
    for i, (title, body) in enumerate(picked):
        narration = _summarize(title, body)
        scenes.append(
            PlanScene(
                index=i + 1,
                title=title[:80] or f"Scene {i+1}",
                narration=narration[:800],
                subtitle=(title[:80] or "Key moment")[:90],
                image_prompt=(
                    f"Cinematic still frame (16:9), high detail, realistic lighting. "
                    f"Subject: {title}. Context: {narration[:220]}. Style: {prompt[:200]}. "
                    "Camera: 35mm, shallow depth of field, film color grading. "
                    "No text, no captions, no watermark."
                )[:900],
                seconds=int(seconds_per_scene + (remainder_seconds if i == len(picked) - 1 else 0)),
            )
        )

    title = topic.title() if topic else "Generated Video"
    # If the first line looks like a person's name (resume-like), use it.
    lines = _clean_lines(content)
    if lines and len(lines[0].split()) <= 6:
        first = lines[0].strip()
        if not re.match(r"(?i)^(explain|describe|write|tell|create|generate|make|summarize)\b", first):
            title = f"{first} — Highlights"

    return VideoPlan(
        title=title[:120],
        style=prompt.strip() or "Cinematic",
        duration_minutes=duration_minutes,
        scenes=scenes,
    )


class PlanningAgent:
    def __init__(
        self,
        openai_client: Any | None = None,
        *,
        model: str = "gpt-4o-mini",
    ) -> None:
        self._client = openai_client
        self._model = model

    def create_plan(self, *, content: str, prompt: str) -> VideoPlan:
        duration_minutes = _infer_duration_minutes(f"{content}\n{prompt}") or 1
        # If we have an OpenAI client, generate a cinematic scene plan.
        if self._client is not None:
            try:
                # Hard timeout to avoid the HTTP request hanging forever.
                plan = self._call_with_timeout(
                    lambda: self._create_plan_openai(content=content, prompt=prompt, duration_minutes=duration_minutes),
                    timeout_s=25.0,
                )
                plan = _normalize_plan(plan=plan, duration_minutes=duration_minutes)
                # If OpenAI produced too few scenes, fall back to deterministic outline.
                if not getattr(plan, "scenes", None) or len(plan.scenes) < 3:
                    return _fallback_plan(content, prompt, duration_minutes=duration_minutes)
                return plan
            except Exception:
                # Reliability first: fall back to a deterministic plan.
                return _fallback_plan(content, prompt, duration_minutes=duration_minutes)

        plan = _fallback_plan(content, prompt, duration_minutes=duration_minutes)
        return _normalize_plan(plan=plan, duration_minutes=duration_minutes)

    def _create_plan_openai(self, *, content: str, prompt: str, duration_minutes: int) -> VideoPlan:
        """Use OpenAI to analyze the content and output a structured VideoPlan.

        The goal is to create a *movie-like* plan: clear scenes, cinematic visuals,
        strong on-screen subtitles, and sensible durations.
        """

        client: OpenAI = self._client  # type: ignore[assignment]

        system = (
            "You are a senior video director and script supervisor. "
            "You transform raw user content into a short cinematic video plan. "
            "Be concise and specific. Return ONLY valid JSON matching the provided schema."
        )

        schema_hint = {
            "title": "string",
            "style": "string",
            "duration_minutes": 1,
            "scenes": [
                {
                    "index": 1,
                    "title": "string",
                    "narration": "string",
                    "subtitle": "string",
                    "image_prompt": "string",
                    "motion": "kenburns|pan_left|pan_right|zoom_in|zoom_out|static",
                    "transition": "cut|crossfade|fade_to_black",
                    "seconds": 10,
                }
            ],
        }

        user = (
            "Create a cinematic scene plan for the following content.\n\n"
            f"CONTENT:\n{content.strip()}\n\n"
            f"STYLE PROMPT:\n{prompt.strip()}\n\n"
            "Rules (strict):\n"
            "- 3 to 8 scenes total.\n"
            "- Narration MUST be concise: 1–2 short sentences, <= 55 words, no lists, no headings, no meta commentary.\n"
            "- Do NOT read raw resumes/long bullet lists; summarize key ideas instead.\n"
            "- Subtitle MUST be punchy, on-screen friendly (<= 90 chars), ideally 3–8 words.\n"
            "- image_prompt MUST be highly visual, grounded in the scene specifics, and include cinematography hints (lighting, camera, mood).\n"
            "- image_prompt MUST say: 'no text, no captions, no watermark'.\n"
            f"- Set duration_minutes={duration_minutes} and make scene seconds add up to ~{duration_minutes * 60}.\n"
            "- Output ONLY JSON (no markdown, no explanation).\n\n"
            f"JSON SCHEMA (example types):\n{json.dumps(schema_hint, indent=2)}"
        )

        resp = client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            response_format={"type": "json_object"},
            temperature=0.6,
        )

        txt = resp.choices[0].message.content or ""
        payload = json.loads(_clean_json(txt))
        return VideoPlan.model_validate(payload)

    def _revise_plan_openai(self, *, plan: VideoPlan, feedback: str) -> VideoPlan:
        client: OpenAI = self._client  # type: ignore[assignment]
        system = (
            "You are a senior video director/editor. "
            "Revise the given video plan based on feedback. "
            "Return ONLY valid JSON matching the plan schema."
        )
        user = (
            "Here is the current plan JSON:\n"
            f"{plan.model_dump_json(indent=2)}\n\n"
            "Feedback to apply:\n"
            f"{feedback.strip()}\n\n"
            "Rules:\n"
            "- Keep scene count reasonable.\n"
            "- Ensure each scene has title, narration, subtitle, image_prompt, seconds.\n"
            "- Keep subtitles short and cinematic.\n"
            "- Output ONLY JSON."
        )
        resp = client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            response_format={"type": "json_object"},
            temperature=0.4,
        )
        txt = resp.choices[0].message.content or ""
        payload = json.loads(_clean_json(txt))
        return VideoPlan.model_validate(payload)

    def _call_with_timeout(self, fn, *, timeout_s: float):
        """Run a function in a worker thread with a hard timeout.

        OpenAI client timeouts are helpful but we also enforce an upper bound
        so the API server never blocks forever.
        """

        # IMPORTANT:
        # Do NOT use a ThreadPoolExecutor context manager here.
        # If fut.result(...) times out, exiting the context manager will call
        # shutdown(wait=True) and block until the worker finishes — defeating
        # the timeout and making the API request hang.
        ex = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        fut = ex.submit(fn)
        try:
            return fut.result(timeout=timeout_s)
        finally:
            try:
                fut.cancel()
            except Exception:
                pass
            # Don't wait for the worker thread.
            try:
                ex.shutdown(wait=False, cancel_futures=True)
            except Exception:
                pass

    def _adjust_narrations_to_timing_openai(self, *, plan: VideoPlan) -> VideoPlan:
        """Use OpenAI to adjust ONLY narration text so it matches each scene's seconds.

        This is used after /configure, because scene seconds can be rescaled to match
        the user's chosen duration. If narration stays short, TTS gets padded with
        silence causing long gaps.
        """

        client: OpenAI = self._client  # type: ignore[assignment]

        system = (
            "You are a senior script supervisor. "
            "Given a video plan JSON, you ONLY rewrite each scene.narration so it "
            "naturally fits the scene.seconds duration when spoken. "
            "Do NOT change title/style/subtitle/image_prompt/motion/transition/seconds. "
            "Return ONLY valid JSON matching the plan schema."
        )

        user = (
            "Rewrite narration to improve pacing.\n\n"
            "Rules (strict):\n"
            "- Keep the meaning and order of scenes.\n"
            "- Keep narration concise: 1–2 short sentences, <= 55 words.\n"
            "- Do NOT try to fill very long scenes with speech; leave room for visuals/music.\n"
            "- Target spoken time is ~10–14 seconds even if scene.seconds is longer.\n"
            "- No long pauses; avoid extra newlines; no lists.\n"
            "- Output ONLY JSON.\n\n"
            f"PLAN JSON:\n{plan.model_dump_json(indent=2)}"
        )

        resp = client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            response_format={"type": "json_object"},
            temperature=0.4,
        )

        txt = resp.choices[0].message.content or ""
        payload = json.loads(_clean_json(txt))
        return VideoPlan.model_validate(payload)

    def revise_plan(self, *, plan: VideoPlan, feedback: str) -> VideoPlan:
        if self._client is not None:
            try:
                revised = self._call_with_timeout(lambda: self._revise_plan_openai(plan=plan, feedback=feedback), timeout_s=25.0)
                # Keep output consistent + concise.
                revised = _normalize_plan(plan=revised, duration_minutes=int(plan.duration_minutes))
                return revised
            except Exception:
                pass

        # Offline fallback: preserve narration brevity (do NOT append long edit notes into spoken audio).
        new_style = (plan.style + " | User edits: " + feedback).strip()[:400]
        scenes = []
        fb_short = " ".join((feedback or "").strip().split())[:220]
        for s in plan.scenes:
            # Best-effort: reflect feedback by lightly adjusting subtitles/image prompts,
            # while keeping narration short and clean.
            subtitle = (getattr(s, "subtitle", "") or "").strip() or (getattr(s, "title", "") or "").strip()
            imgp = (getattr(s, "image_prompt", "") or "").strip()
            if fb_short and fb_short.lower() not in imgp.lower():
                imgp = (imgp + f". User preference: {fb_short}.")[:900]
            scenes.append(
                s.model_copy(
                    update={
                        "narration": _trim_narration(getattr(s, "narration", "")),
                        "subtitle": subtitle[:90],
                        "image_prompt": imgp,
                    }
                )
            )
        revised = plan.model_copy(update={"style": new_style, "scenes": scenes})
        return _normalize_plan(plan=revised, duration_minutes=int(plan.duration_minutes))

    def adjust_narrations_to_timing(self, *, plan: VideoPlan) -> VideoPlan:
        """Adjust scene narration to match per-scene timing.

        Prefer OpenAI for natural narration; fall back to deterministic padding.
        """

        if self._client is not None:
            try:
                out = self._call_with_timeout(lambda: self._adjust_narrations_to_timing_openai(plan=plan), timeout_s=25.0)
                # Enforce brevity even if the model returned long narration.
                new_scenes = []
                for s in out.scenes:
                    new_scenes.append(s.model_copy(update={"narration": _trim_narration(getattr(s, "narration", ""))}))
                return out.model_copy(update={"scenes": new_scenes})
            except Exception:
                pass

        # Fallback: deterministic padding.
        new_scenes = []
        for s in plan.scenes:
            new_scenes.append(
                s.model_copy(
                    update={
                        "narration": _pad_narration_to_time(
                            s.narration,
                            seconds=int(s.seconds),
                            style=plan.style,
                        )
                    }
                )
            )
        return plan.model_copy(update={"scenes": new_scenes})
