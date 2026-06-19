from __future__ import annotations

import math
import wave
from pathlib import Path

import numpy as np

from openai import OpenAI

from ..schemas import AudioType, VideoPlan
from ..config import get_settings


def _clamp(v: float, lo: float, hi: float) -> float:
    return float(max(lo, min(hi, v)))


def _hash_unit(text: str) -> float:
    """Deterministic pseudo-random [0,1) from text."""

    import hashlib

    h = hashlib.sha256((text or "").encode("utf-8", errors="ignore")).digest()
    # 8 bytes → int
    n = int.from_bytes(h[:8], "little", signed=False)
    return (n % 10_000_000) / 10_000_000.0


def _clean_json(text: str) -> str:
    """Best-effort extraction of a JSON object from an LLM response."""

    import re

    txt = (text or "").strip()
    txt = re.sub(r"^```(json)?\s*", "", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\s*```$", "", txt)
    start = txt.find("{")
    end = txt.rfind("}")
    if start != -1 and end != -1 and end > start:
        return txt[start : end + 1]
    return txt


_NOTE_TO_SEMI = {
    "C": 0,
    "C#": 1,
    "DB": 1,
    "D": 2,
    "D#": 3,
    "EB": 3,
    "E": 4,
    "F": 5,
    "F#": 6,
    "GB": 6,
    "G": 7,
    "G#": 8,
    "AB": 8,
    "A": 9,
    "A#": 10,
    "BB": 10,
    "B": 11,
}


def _midi_to_freq(m: int) -> float:
    return 440.0 * (2.0 ** ((float(m) - 69.0) / 12.0))


def _parse_chord_token(tok: str, *, base_octave: int = 3) -> np.ndarray | None:
    """Parse simple chord tokens like Am, F, Bb, C#m, Ddim.

    Returns triad frequencies (root, third, fifth) or None.
    """

    import re

    t = (tok or "").strip()
    if not t:
        return None

    # Remove common separators.
    t = t.replace("|", " ").replace("/", " ").split()[0]

    m = re.match(r"^([A-Ga-g])([#b]?)(.*)$", t)
    if not m:
        return None
    root = (m.group(1) or "").upper() + (m.group(2) or "")
    tail = (m.group(3) or "").strip().lower()

    root_key = root.upper().replace("B", "B").replace("#", "#")
    root_key = root_key.replace("b", "B")  # normalize flats to 'B' marker in dict keys
    semi = _NOTE_TO_SEMI.get(root_key)
    if semi is None:
        # Try alternate flat encoding.
        root_key2 = root_key.replace("B", "b").upper()
        semi = _NOTE_TO_SEMI.get(root_key2)
    if semi is None:
        return None

    qual = "major"
    if tail.startswith("m") and not tail.startswith("maj"):
        qual = "minor"
    if "min" in tail and "maj" not in tail:
        qual = "minor"
    if "dim" in tail:
        qual = "dim"

    root_midi = 12 * (int(base_octave) + 1) + int(semi)  # C4=60
    if qual == "minor":
        ints = [0, 3, 7]
    elif qual == "dim":
        ints = [0, 3, 6]
    else:
        ints = [0, 4, 7]
    freqs = np.array([_midi_to_freq(root_midi + i) for i in ints], dtype=np.float32)
    return freqs


def _parse_progression(prog: str) -> list[np.ndarray] | None:
    """Parse a chord progression string to triads."""

    import re

    if not prog:
        return None
    tokens = [t for t in re.split(r"\s+", prog.replace("-", " ").strip()) if t]
    chords: list[np.ndarray] = []
    for tok in tokens:
        ch = _parse_chord_token(tok)
        if ch is not None:
            chords.append(ch)
    if len(chords) < 2:
        return None
    # Keep it bounded.
    return chords[:12]


def _infer_music_style(plan: VideoPlan) -> str:
    style_txt = f"{plan.title} {plan.style} " + " ".join([(s.title or "") + " " + (s.narration or "") for s in plan.scenes])
    s = style_txt.lower()
    if any(k in s for k in ["horror", "scary", "terror", "suspense", "thriller"]):
        return "suspense"
    if any(k in s for k in ["mystery", "crime", "detective", "noir"]):
        return "suspense"
    if any(k in s for k in ["romantic", "love", "wedding", "date"]):
        return "romantic"
    if any(k in s for k in ["sad", "grief", "loss", "melancholy"]):
        return "ambient"
    if any(k in s for k in ["happy", "joy", "celebration", "party", "fun"]):
        return "uplifting"
    if any(k in s for k in ["nature", "forest", "rain", "ocean", "calm", "meditation", "relax"]):
        return "ambient"
    if any(k in s for k in ["news", "explainer", "tutorial", "education", "documentary"]):
        return "documentary"
    return "cinematic"


def _try_openai_music_plan(*, client: OpenAI, plan: VideoPlan) -> dict | None:
    """Ask GPT for a small JSON 'music plan' to vary the synthesis per video.

    This does NOT generate audio via OpenAI (no such endpoint in this project),
    but it gives us musically meaningful parameters so each video's music differs.
    """

    system = (
        "You are a film composer. Given a short video plan, output a compact JSON music plan "
        "used for procedural music generation. Return ONLY JSON."
    )
    user = (
        "Create a music plan based on the video's situation/mood. "
        "Return ONLY JSON with keys: style, tempo_bpm, key, chord_progression, melody, instrumentation, sfx.\n\n"
        "Constraints:\n"
        "- style: one of cinematic, ambient, uplifting, romantic, suspense, documentary\n"
        "- tempo_bpm: 60..160\n"
        "- key: e.g. 'A minor', 'C major'\n"
        "- chord_progression: 4..8 chords like 'Am F C G'\n"
        "- melody: 16..64 steps (loopable), each step is either a note name like 'E4' or an object {note: 'E4', beats: 0.25..2}. "
        "  Use ONLY notes that fit the key; prefer chord tones; keep the range C3..C6. You may use {note:'rest', beats:...} for pauses.\n"
        "- instrumentation: short array of strings\n"
        "- sfx: short array of natural sound suggestions (e.g. 'rain', 'birds')\n\n"
        f"VIDEO PLAN:\n{plan.model_dump_json(indent=2)}"
    )

    try:
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            response_format={"type": "json_object"},
            temperature=0.5,
        )
        txt = resp.choices[0].message.content or ""
        import json
        return json.loads(_clean_json(txt))
    except Exception:
        return None


def _persist_music_plan(out_dir: Path, music_plan: dict | None) -> None:
    """Write the OpenAI-derived music plan to disk for debugging."""

    try:
        import json

        out_dir.mkdir(parents=True, exist_ok=True)
        p = out_dir / "music_plan.json"
        payload = music_plan if isinstance(music_plan, dict) else {"music_plan": None}
        p.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    except Exception:
        # Best effort only.
        return


def _persist_music_plan_error(out_dir: Path, err: Exception) -> None:
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "music_plan_error.txt").write_text(str(err), encoding="utf-8")
    except Exception:
        return


def _moving_rms_envelope(x: np.ndarray, *, win: int) -> np.ndarray:
    """Return per-sample RMS envelope using a moving average of x^2.

    Implemented with cumsum (O(n)), so it stays fast without SciPy.
    """

    n = int(x.size)
    w = int(max(1, win))
    if n == 0:
        return np.zeros(0, dtype=np.float32)
    if w >= n:
        rms = float(np.sqrt(np.mean(x.astype(np.float32) ** 2) + 1e-12))
        return np.full(n, rms, dtype=np.float32)

    xx = (x.astype(np.float32, copy=False) ** 2)
    c = np.cumsum(np.concatenate([np.zeros(1, dtype=np.float32), xx]), dtype=np.float32)
    # windowed mean for positions w..n
    m = (c[w:] - c[:-w]) / float(w)
    # pad to original length
    pad_left = w // 2
    pad_right = n - (m.shape[0] + pad_left)
    m = np.pad(m, (pad_left, max(0, pad_right)), mode="edge")
    m = m[:n]
    return np.sqrt(m + 1e-12).astype(np.float32, copy=False)


def _pick_progression(seed: float, *, style: str) -> list[np.ndarray]:
    """Pick a chord progression variant so music differs between videos.

    Returns a list of triads (freqs) used by the cinematic renderer.
    """

    # A few simple diatonic-ish triad progressions.
    progs: dict[str, list[list[list[float]]]] = {
        # Am/F/C/G (classic cinematic)
        "cinematic": [
            [[220.00, 261.63, 329.63], [174.61, 220.00, 261.63], [261.63, 329.63, 392.00], [196.00, 246.94, 293.66]],
            # Em/C/G/D
            [[164.81, 196.00, 246.94], [261.63, 329.63, 392.00], [196.00, 246.94, 293.66], [146.83, 174.61, 220.00]],
            # Dm/Bb/F/C
            [[146.83, 174.61, 220.00], [116.54, 146.83, 174.61], [174.61, 220.00, 261.63], [261.63, 329.63, 392.00]],
        ],
        "romantic": [
            # C/G/Am/F
            [[261.63, 329.63, 392.00], [196.00, 246.94, 293.66], [220.00, 261.63, 329.63], [174.61, 220.00, 261.63]],
            # G/D/Em/C
            [[196.00, 246.94, 293.66], [146.83, 174.61, 220.00], [164.81, 196.00, 246.94], [261.63, 329.63, 392.00]],
        ],
        "uplifting": [
            # G/Em/C/D
            [[196.00, 246.94, 293.66], [164.81, 196.00, 246.94], [261.63, 329.63, 392.00], [146.83, 174.61, 220.00]],
            # C/Am/F/G
            [[261.63, 329.63, 392.00], [220.00, 261.63, 329.63], [174.61, 220.00, 261.63], [196.00, 246.94, 293.66]],
        ],
        "suspense": [
            # Simple minor-ish movement
            [[110.00, 130.81, 164.81], [116.54, 138.59, 174.61], [98.00, 123.47, 146.83], [103.83, 130.81, 155.56]],
        ],
    }

    key = style if style in progs else "cinematic"
    variants = progs[key]
    idx = int(abs(seed) * 1000) % len(variants)
    picked = variants[idx]
    return [np.array(ch, dtype=np.float32) for ch in picked]


def _tri_wave(phase: np.ndarray) -> np.ndarray:
    """Triangle wave from phase in [0,1)."""

    return 2.0 * np.abs(2.0 * (phase - np.floor(phase + 0.5))) - 1.0


def _synth_kick(t: np.ndarray, *, beat_hz: float) -> np.ndarray:
    # Kick: short decaying sine with slight pitch drop.
    phase = (t * beat_hz) % 1.0
    env = np.exp(-11.0 * phase)
    f = 58.0 - 18.0 * phase
    return np.sin(2.0 * math.pi * f * t) * env


def _synth_hat(t: np.ndarray, *, beat_hz: float, seed: float) -> np.ndarray:
    # Hat: bright noise bursts on 8th notes.
    # Deterministic noise (seeded) to avoid non-reproducible renders.
    rnd = np.sin(2.0 * math.pi * (997.0 + 211.0 * seed) * t) * 0.5 + np.sin(2.0 * math.pi * (1379.0 + 97.0 * seed) * t) * 0.5
    phase = (t * beat_hz * 2.0) % 1.0
    env = np.exp(-22.0 * phase)
    gate = (phase < 0.08).astype(np.float32)
    return rnd * env * gate


def _synth_snare(t: np.ndarray, *, beat_hz: float, seed: float) -> np.ndarray:
    # Snare-ish: noise + tone on beats 2 and 4.
    phase = (t * beat_hz) % 1.0
    beat = np.floor(t * beat_hz).astype(np.int32)
    # beats 1 and 3 (0-based) in a 4-beat bar
    hit = ((beat % 4) == 1) | ((beat % 4) == 3)
    env = np.exp(-18.0 * phase)
    rnd = np.sin(2.0 * math.pi * (431.0 + 101.0 * seed) * t) + np.sin(2.0 * math.pi * (733.0 + 81.0 * seed) * t)
    tone = np.sin(2.0 * math.pi * 190.0 * t)
    gate = (phase < 0.10).astype(np.float32) * hit.astype(np.float32)
    return (0.65 * rnd + 0.35 * tone) * env * gate


def _lowpass_moving_average(x: np.ndarray, *, k: int = 5) -> np.ndarray:
    """Very lightweight low-pass filter to reduce harshness.

    The procedural synth can produce sharp edges (especially with rhythmic gating),
    which many users perceive as "noise". A short moving average smooths this.
    """

    kk = int(k)
    if kk <= 1 or x.size == 0:
        return x
    # Pad so output length matches input.
    pad_left = kk // 2
    pad_right = kk - 1 - pad_left
    xp = np.pad(x.astype(np.float32, copy=False), (pad_left, pad_right), mode="edge")
    # Prepend 0 so the windowed sum keeps the original length.
    c = np.cumsum(np.concatenate([np.zeros(1, dtype=np.float32), xp]), dtype=np.float32)
    y = (c[kk:] - c[:-kk]) / float(kk)
    # y should match original length
    if y.shape[0] != x.shape[0]:
        y = y[: x.shape[0]]
    # Remove any tiny DC offset.
    y = y - float(np.mean(y))
    return y.astype(np.float32, copy=False)


def _normalize_tts_text(text: str) -> str:
    """Normalize narration text to reduce unintended TTS pauses."""

    t = (text or "").strip()
    # Collapse newlines / extra spaces (newlines often create long pauses in TTS).
    t = " ".join(t.split())
    if not t:
        return " "
    if t[-1] not in ".?!":
        t += "."
    return t


def _write_wav_mono_int16(path: Path, pcm_i16: np.ndarray, *, sample_rate: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_i16.astype(np.int16, copy=False).tobytes())


def _fix_wav_header_sizes(path: Path) -> bool:
    """Fix WAV headers that use placeholder chunk sizes (common with streamed WAV).

    Some OpenAI TTS WAVs can be written with a RIFF/data chunk size of 0xFFFFFFFF,
    which makes Python's `wave` module report absurd frame counts (e.g. 2^31-1)
    and can cause downstream reads to return silence or hang.

    This function patches:
    - RIFF chunk size (offset 4)
    - `data` chunk size

    Returns True if a patch was applied.
    """

    try:
        b = bytearray(path.read_bytes())
    except Exception:
        return False

    if len(b) < 44:
        return False
    if b[0:4] != b"RIFF" or b[8:12] != b"WAVE":
        return False

    def u32le(off: int) -> int:
        return int.from_bytes(b[off : off + 4], "little", signed=False)

    def w32le(off: int, val: int) -> None:
        b[off : off + 4] = int(val).to_bytes(4, "little", signed=False)

    patched = False

    # Fix RIFF chunk size.
    riff_size = u32le(4)
    actual_riff_size = max(0, len(b) - 8)
    if riff_size in {0, 0xFFFFFFFF} or riff_size > actual_riff_size + 16:
        w32le(4, actual_riff_size)
        patched = True

    # Walk chunks to find `data`.
    off = 12
    data_size_off = None
    data_payload_off = None
    while off + 8 <= len(b):
        chunk_id = bytes(b[off : off + 4])
        chunk_sz = u32le(off + 4)
        payload_off = off + 8
        next_off = payload_off + chunk_sz
        # Chunks are padded to 2-byte alignment.
        if next_off % 2 == 1:
            next_off += 1

        if chunk_id == b"data":
            data_size_off = off + 4
            data_payload_off = payload_off
            break

        # Prevent infinite loops on corrupt sizes.
        if next_off <= off:
            break
        off = next_off

    if data_size_off is not None and data_payload_off is not None and data_payload_off <= len(b):
        declared = u32le(data_size_off)
        actual = max(0, len(b) - data_payload_off)
        if declared in {0, 0xFFFFFFFF} or declared > actual + 16:
            w32le(data_size_off, actual)
            patched = True

    if patched:
        try:
            path.write_bytes(b)
        except Exception:
            return False

    return patched


def _is_pcm_track_non_silent(pcm_i16: np.ndarray) -> bool:
    if pcm_i16.size == 0:
        return False
    try:
        peak = int(np.max(np.abs(pcm_i16)))
    except Exception:
        return False
    # ~250/32768 ~= -42dBFS peak. Below this is usually effectively silent.
    return peak > 250


def _simple_reverb(x: np.ndarray, *, sample_rate: int, seed: float) -> np.ndarray:
    """Very small CPU reverb to make the procedural synth sound less "dry".

    This is intentionally lightweight (few delay taps) so it stays fast even for
    minute-long audio.
    """

    if x.size == 0:
        return x

    y = x.astype(np.float32, copy=True)
    # Deterministic slight variation.
    base = 0.030 + 0.010 * float(seed)
    delays_s = [base, base * 1.37, base * 1.77]
    gains = [0.22, 0.16, 0.12]
    for ds, g in zip(delays_s, gains):
        d = int(sample_rate * ds)
        if d <= 8 or d >= y.size:
            continue
        # Simple feedback-ish comb.
        y[d:] += g * y[:-d]
    return y


def _soft_tone(freq: np.ndarray, t: np.ndarray) -> np.ndarray:
    """A smoother, more musical tone than a pure sine (adds gentle harmonics)."""

    # Additive harmonics with fast rolloff to avoid harshness.
    y = np.sin(2.0 * math.pi * freq * t)
    y += 0.35 * np.sin(2.0 * math.pi * (2.0 * freq) * t)
    y += 0.18 * np.sin(2.0 * math.pi * (3.0 * freq) * t)
    y += 0.10 * np.sin(2.0 * math.pi * (4.0 * freq) * t)
    return y / 1.63


def _freq_to_midi(freq_hz: float) -> int:
    # Guard against invalid input.
    f = float(max(1e-6, float(freq_hz)))
    m = 69.0 + 12.0 * math.log2(f / 440.0)
    return int(round(m))


def _note_name_to_midi(note: str) -> int | None:
    """Parse note names like C4, F#3, Bb5 → MIDI number."""

    import re

    s = (note or "").strip()
    if not s:
        return None
    s = s.replace("♭", "b").replace("♯", "#")
    m = re.match(r"^([A-Ga-g])([#b]?)(-?\d+)\s*$", s)
    if not m:
        return None
    name = (m.group(1) or "").upper() + (m.group(2) or "")
    octv = int(m.group(3))

    key = name.upper().replace("B", "B").replace("#", "#")
    key = key.replace("b", "B")
    semi = _NOTE_TO_SEMI.get(key)
    if semi is None:
        return None
    # MIDI: C4 = 60. Our semi table is C=0.
    return int(12 * (octv + 1) + semi)


def _parse_melody_sequence(music_plan: dict | None) -> list[tuple[int | None, float]] | None:
    """Extract a loopable melody from an OpenAI music plan.

    Returns a list of (midi_note_or_None_for_rest, beats).
    """

    if not isinstance(music_plan, dict):
        return None

    raw = (
        music_plan.get("melody")
        or music_plan.get("melody_notes")
        or music_plan.get("melody_midi")
        or music_plan.get("lead")
    )
    if raw is None:
        return None

    seq: list[tuple[int | None, float]] = []

    def add(midi: int | None, beats: float) -> None:
        b = float(beats)
        if not math.isfinite(b):
            return
        b = _clamp(b, 0.10, 4.0)
        if midi is not None:
            midi = int(_clamp(float(midi), 24.0, 96.0))
        seq.append((midi, b))

    try:
        if isinstance(raw, list):
            # 1) List[int] or List[str] (fixed duration)
            if raw and all(isinstance(x, (int, float)) for x in raw):
                for x in raw[:128]:
                    add(int(x), 0.5)
            elif raw and all(isinstance(x, str) for x in raw):
                for x in raw[:128]:
                    s = (x or "").strip().lower()
                    if s in {"rest", "r", "pause", "_", "-"}:
                        add(None, 0.5)
                        continue
                    midi = _note_name_to_midi(str(x))
                    add(midi, 0.5)
            else:
                # 2) List[dict] (variable duration)
                for x in raw[:128]:
                    if not isinstance(x, dict):
                        continue
                    beats = x.get("beats")
                    if beats is None:
                        beats = x.get("duration")
                    if beats is None:
                        beats = 0.5

                    note = x.get("note")
                    midi = x.get("midi")
                    if isinstance(note, str) and note.strip().lower() in {"rest", "r", "pause", "_", "-"}:
                        add(None, float(beats))
                        continue
                    if midi is None and isinstance(note, str):
                        midi = _note_name_to_midi(note)
                    midi_int = int(midi) if isinstance(midi, (int, float)) else None
                    add(midi_int, float(beats))
        elif isinstance(raw, str):
            # Space-separated notes like: "E4 F4 G4 rest A4"
            toks = [t for t in raw.replace("|", " ").split() if t]
            for t in toks[:128]:
                s = t.strip().lower()
                if s in {"rest", "r", "pause", "_", "-"}:
                    add(None, 0.5)
                else:
                    add(_note_name_to_midi(t), 0.5)
    except Exception:
        return None

    # Require at least a few notes.
    if len(seq) < 8:
        return None
    # Avoid degenerate melodies consisting of only rests.
    if not any(m is not None for (m, _b) in seq):
        return None
    return seq


def _render_plucked_melody(
    *,
    out_len: int,
    sample_rate: int,
    tempo_bpm: float,
    seq: list[tuple[int | None, float]],
    gain: float,
) -> np.ndarray:
    """Render a simple plucked/sine melody (tonal, low-noise)."""

    n = int(max(1, out_len))
    sr = int(max(8_000, sample_rate))
    tempo = _clamp(float(tempo_bpm), 40.0, 220.0)
    sec_per_beat = 60.0 / tempo

    y = np.zeros(n, dtype=np.float32)
    if not seq:
        return y

    # Loop the melody to fill the whole track.
    i = 0
    beat_pos = 0.0
    max_notes = 4096

    def pluck_env(nn: int) -> np.ndarray:
        # Quick attack, exponential decay, short release to avoid clicks.
        if nn <= 1:
            return np.ones(nn, dtype=np.float32)
        t = np.arange(nn, dtype=np.float32) / float(sr)
        attack = 0.012
        # env rises fast then decays.
        a = 1.0 - np.exp(-t / max(1e-4, attack))
        d = np.exp(-t / 0.25)
        env = (a * d).astype(np.float32)
        # Tiny release at end.
        rel = min(nn, int(sr * 0.018))
        if rel > 1:
            env[-rel:] *= np.linspace(1.0, 0.0, rel, dtype=np.float32)
        return env

    notes_done = 0
    while notes_done < max_notes:
        midi, beats = seq[i % len(seq)]
        i += 1
        notes_done += 1

        dur_s = float(beats) * sec_per_beat
        if dur_s <= 0.0:
            continue
        start_s = beat_pos * sec_per_beat
        beat_pos += float(beats)

        start = int(start_s * sr)
        end = int((start_s + dur_s) * sr)
        if start >= n:
            break
        end = min(n, max(start + 1, end))

        if midi is None:
            continue
        freq = float(_midi_to_freq(int(midi)))
        ts = (np.arange(end - start, dtype=np.float32) + 0.0) / float(sr)
        env = pluck_env(end - start)

        # Sine + tiny 2nd harmonic makes it more musical without harshness.
        sig = np.sin(2.0 * math.pi * freq * ts) + 0.22 * np.sin(2.0 * math.pi * (2.0 * freq) * ts)
        sig = (sig * env).astype(np.float32)
        y[start:end] += float(gain) * sig

    return y


class AudioAgent:
    """Offline-safe audio generator.

    Tries to generate a *real* voiceover WAV using offline TTS (Windows SAPI via
    `pyttsx3`). If TTS isn't available, falls back to a silent track (so the
    resulting MP4 doesn't contain an annoying beep).
    """

    def generate_audio(
        self,
        *,
        plan: VideoPlan,
        audio_type: AudioType,
        out_dir: Path,
        enable_background_music: bool | None = None,
        fast_mode: bool = False,
        user_music_path: Path | None = None,
    ) -> Path:
        out_dir.mkdir(parents=True, exist_ok=True)
        wav_path = out_dir / "audio.wav"  # final mixed audio

        settings = get_settings()

        total_seconds = int(sum(int(s.seconds) for s in plan.scenes))
        total_seconds = max(1, total_seconds)

        # 1) Voice track
        voice_path = out_dir / "voice.wav"
        # Prefer OpenAI TTS (higher quality, consistent voices).
        # Note: fast_mode is meant to skip *image* generation; we still allow TTS.
        if settings.use_openai_tts and settings.openai_api_key:
            try:
                # Use bounded timeout so TTS can't hang the whole generation.
                client = OpenAI(api_key=settings.openai_api_key, timeout=60.0)
                voice_path = self._generate_openai_tts_audio(
                    client=client,
                    plan=plan,
                    audio_type=audio_type,
                    out_dir=out_dir,
                    wav_path=voice_path,
                    model=settings.openai_tts_model,
                    voice_female=settings.openai_tts_voice_female,
                    voice_male=settings.openai_tts_voice_male,
                    speed=settings.openai_tts_speed,
                )
            except Exception:
                # Fall through to offline options.
                pass

        # Offline fallback (optional): Windows SAPI via pyttsx3.
        # Only use this if OpenAI TTS didn't produce usable audio.
        voice_ok = False
        try:
            voice_ok = voice_path.exists() and voice_path.stat().st_size > 5_000
            if voice_ok:
                v_pcm, _vr = self._read_wav_mono_int16(voice_path)
                voice_ok = _is_pcm_track_non_silent(v_pcm)
        except Exception:
            voice_ok = False

        if (not voice_ok) and settings.allow_pyttsx3_fallback:
            try:
                import pyttsx3  # type: ignore

                voice_path = self._generate_tts_audio(
                    plan=plan,
                    audio_type=audio_type,
                    out_dir=out_dir,
                    wav_path=voice_path,
                    pyttsx3=pyttsx3,
                )
            except Exception:
                pass

        if not voice_path.exists():
            voice_path = self._generate_silence(plan=plan, out_path=voice_path)

        # 2) Background music then mix voice + music
        music_enabled = settings.enable_background_music if enable_background_music is None else bool(enable_background_music)
        if music_enabled:
            music_path = out_dir / "music.wav"
            try:
                if user_music_path is not None and user_music_path.exists():
                    # Convert any user music format to a normalized WAV we can mix.
                    music_path = self._convert_user_music_to_wav(
                        src_path=user_music_path,
                        out_path=music_path,
                        seconds=total_seconds,
                        sample_rate=44100,
                    )
                else:
                    # Derive music parameters from the plan so each video differs.
                    # This keeps the app offline-safe: if OpenAI fails, we still infer locally.
                    style = (settings.music_style or "").strip().lower()
                    if style in {"auto", ""}:
                        style = _infer_music_style(plan)

                    music_plan = None
                    if settings.openai_api_key:
                        try:
                            client = OpenAI(api_key=settings.openai_api_key, timeout=30.0)
                            music_plan = _try_openai_music_plan(client=client, plan=plan)
                        except Exception as e:
                            _persist_music_plan_error(out_dir, e)
                            music_plan = None

                    # Use a deterministic seed so regeneration is stable per job content.
                    seed = _hash_unit(plan.title + "|" + plan.style)
                    # Persist the OpenAI (or inferred) music plan for debugging.
                    # This lets us confirm OpenAI is generating a meaningful plan
                    # "based on content" even though the audio is synthesized locally.
                    _persist_music_plan(out_dir, music_plan)

                    music_path = self._generate_background_music(
                        out_path=music_path,
                        seconds=total_seconds,
                        sample_rate=44100,
                        style=style,
                        music_plan=music_plan,
                        seed=seed,
                    )

                # If narration is silent (common when TTS fails), boost music a bit
                # so users still hear something.
                mv = float(settings.music_volume)
                try:
                    voice_pcm, _vr = self._read_wav_mono_int16(voice_path)
                    if voice_pcm.size == 0 or int(np.max(np.abs(voice_pcm))) == 0:
                        mv = max(mv, 0.65)
                except Exception:
                    pass

                self._mix_voice_and_music(
                    voice_path=voice_path,
                    music_path=music_path,
                    out_path=wav_path,
                    music_volume=mv,
                    sample_rate=44100,
                )
                return wav_path
            except Exception:
                # Log the failure so it's diagnosable per job.
                try:
                    (out_dir / "music_error.txt").write_text("Failed to add background music.\n", encoding="utf-8")
                except Exception:
                    pass
                # If music fails, still return voice.
                return voice_path

        return voice_path

    def _convert_user_music_to_wav(
        self,
        *,
        src_path: Path,
        out_path: Path,
        seconds: int,
        sample_rate: int,
    ) -> Path:
        """Convert user-provided music to WAV, and loop/trim to target seconds."""

        import subprocess

        try:
            import imageio_ffmpeg

            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception as e:
            raise RuntimeError(f"ffmpeg not available for music conversion: {e}")

        out_path.parent.mkdir(parents=True, exist_ok=True)
        # -stream_loop -1 loops the input indefinitely; -t trims to length.
        # Force mono 16-bit PCM for our simple mixer.
        cmd = [
            ffmpeg,
            "-hide_banner",
            "-y",
            "-stream_loop",
            "-1",
            "-i",
            str(src_path),
            "-t",
            str(max(1, int(seconds))),
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(int(sample_rate)),
            "-c:a",
            "pcm_s16le",
            str(out_path),
        ]
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if r.returncode != 0 or (not out_path.exists()) or out_path.stat().st_size < 1_000:
            raise RuntimeError(f"ffmpeg failed to convert user music: {r.stdout[-600:]}")
        return out_path

    def _generate_background_music(
        self,
        *,
        out_path: Path,
        seconds: int,
        sample_rate: int,
        style: str,
        music_plan: dict | None = None,
        seed: float = 0.0,
    ) -> Path:
        """Generate simple royalty-free background music using synthesis.

        This is intentionally lightweight and offline, so it always works.
        """

        n = int(sample_rate * max(1, int(seconds)))
        t = np.arange(n, dtype=np.float32) / float(sample_rate)

        style = (style or "").strip().lower()

        # If OpenAI provided a music plan, prefer it.
        tempo = None
        if isinstance(music_plan, dict):
            try:
                ms = str(music_plan.get("style") or "").strip().lower()
                if ms:
                    style = ms
            except Exception:
                pass
            try:
                tempo = float(music_plan.get("tempo_bpm"))
            except Exception:
                tempo = None

        # Deterministic small variation per job.
        # Use tempo to modulate arpeggio / drum rate; fall back to seed.
        if tempo is None:
            tempo = 90.0 + 40.0 * seed
        tempo = _clamp(float(tempo), 60.0, 160.0)
        beat_hz = tempo / 60.0

        orig_style = style

        if style in {"cinematic", "film", "movie", "documentary"}:
            # "Cinematic" = chord progression + bass + arpeggio + subtle drums.
            # NOTE: we intentionally avoid strong global tremolo/slow LFO because
            # users perceive it as "raising/falling tone".

            # Treat "documentary" as a calmer cinematic bed.
            if orig_style == "documentary":
                # A bit slower/steadier.
                tempo = _clamp(float(tempo) * 0.88, 60.0, 140.0)
                beat_hz = tempo / 60.0

            # Allow OpenAI to specify a progression (best-effort).
            chords = None
            if isinstance(music_plan, dict):
                try:
                    prog = str(music_plan.get("chord_progression") or "").strip()
                    chords = _parse_progression(prog)
                except Exception:
                    chords = None
            if not chords:
                chords = _pick_progression(seed, style=style)

            block = int(sample_rate * 8)  # 8-second chord blocks
            music = np.zeros(n, dtype=np.float32)

            # If OpenAI provided a melody, render it once for the whole track and
            # slice it per block. This produces a much more "melodic" result and
            # avoids the "noisy" feel of purely procedural textures.
            lead_full = None
            try:
                seq = _parse_melody_sequence(music_plan)
                if seq:
                    lead_full = _render_plucked_melody(
                        out_len=n,
                        sample_rate=sample_rate,
                        tempo_bpm=float(tempo),
                        seq=seq,
                        gain=0.085 if orig_style == "documentary" else 0.10,
                    )
            except Exception:
                lead_full = None

            arp_rate = 2.0 + 2.5 * (beat_hz / 2.0)  # notes per second
            if orig_style == "documentary":
                arp_rate = 1.25 + 1.6 * (beat_hz / 2.0)
            pattern = np.array([0, 1, 2, 1, 0, 2, 1, 2], dtype=np.int32)
            pat_len = int(pattern.shape[0])

            num_blocks = (n + block - 1) // block
            for b in range(int(num_blocks)):
                start = b * block
                end = min(n, start + block)
                ts = t[start:end]
                chord = chords[b % len(chords)]

                # Smooth only the block *edges* (prevents clicks) but do NOT fade
                # to/from silence (that sounds like periodic volume pumping).
                bl = end - start
                env = np.ones(bl, dtype=np.float32)
                a = min(int(sample_rate * 0.030), max(1, bl // 60))
                lo = 0.90
                env[:a] = np.linspace(lo, 1.0, a, dtype=np.float32)
                env[-a:] = np.linspace(1.0, lo, a, dtype=np.float32)

                # Pad: smooth chord bed.
                # Avoid detune/beating (a common source of perceived "noise").
                pad = (
                    0.65 * _soft_tone(chord[0], ts)
                    + 0.58 * _soft_tone(chord[1], ts)
                    + 0.52 * _soft_tone(chord[2], ts)
                ) / 1.75
                pad += 0.10 * (
                    np.sin(2.0 * math.pi * (chord[0] * 2.0) * ts)
                    + np.sin(2.0 * math.pi * (chord[1] * 2.0) * ts)
                    + np.sin(2.0 * math.pi * (chord[2] * 2.0) * ts)
                ) / 3.0

                # Bass: root (one octave down), steady (avoid big high/low pumping)
                root = float(chord[0])
                bass = 0.78 * np.sin(2.0 * math.pi * (root * 0.5) * ts) + 0.22 * np.sin(2.0 * math.pi * (root * 0.25) * ts)
                # No extra wobble/LFO here (users perceive it as noise).

                # Theme ostinato: chord tone per step + soft per-note envelope.
                steps = np.floor(ts * arp_rate).astype(np.int32)
                note_idx = pattern[steps % pat_len] % 3
                note_freq = chord[note_idx]
                # Per-note envelope (removes constant "beep" feel).
                ph = (ts * arp_rate) % 1.0
                note_env = (1.0 - np.exp(-12.0 * ph)) * np.exp(-3.0 * ph)
                # Use a slightly richer tone than pure sine.
                arp = _soft_tone(note_freq, ts) * note_env

                # Lead melody:
                # - Prefer OpenAI-authored melody (lead_full)
                # - Otherwise, fall back to a deterministic chord-tone motif
                if lead_full is not None:
                    lead = lead_full[start:end]
                else:
                    # Deterministic chord-tone motif, pluck-like.
                    mel_rate = max(0.35, beat_hz * 0.60)
                    mel_steps = np.floor(ts * mel_rate).astype(np.int32)
                    mel_pat = np.array([0, 2, 1, 2, 0, 1, 2, 1], dtype=np.int32)
                    mel_idx = mel_pat[mel_steps % int(mel_pat.shape[0])] % 3
                    mel_freq = chord[mel_idx] * 2.0
                    mel_ph = (ts * mel_rate) % 1.0
                    mel_env = (1.0 - np.exp(-13.0 * mel_ph)) * np.exp(-2.25 * mel_ph)
                    lead = _soft_tone(mel_freq, ts) * mel_env

                # Optional soft kick only.
                # Keep cinematic music "theme"-like: no kick by default.
                kick = np.zeros_like(ts)

                # Mix coefficients (documentary is calmer / less percussive).
                if orig_style == "documentary":
                    pad_w, bass_w, arp_w, kick_w, lead_w = 0.50, 0.10, 0.05, 0.0, 0.08
                else:
                    pad_w, bass_w, arp_w, kick_w, lead_w = 0.48, 0.11, 0.06, 0.0, 0.10

                music[start:end] = (
                    (pad_w * pad) + (bass_w * bass) + (arp_w * arp) + (lead_w * lead) + (kick_w * kick)
                ) * env

            # Add an ultra-soft shimmer (very low level) for air.
            shimmer = 0.0012 * np.sin(2.0 * math.pi * 880.0 * t)
            music = music + shimmer

            # Tiny reverb for cinematic space.
            music = music + 0.18 * _simple_reverb(music, sample_rate=sample_rate, seed=seed)

            # Level the dynamics a bit to avoid perceived "high/low" pumping.
            # Use a slow RMS envelope and pull extreme deviations toward the median.
            env_rms = _moving_rms_envelope(music, win=int(sample_rate * 0.35))
            med = float(np.median(env_rms))
            if med > 1e-6:
                gain = (med / (env_rms + 1e-6)).astype(np.float32)
                gain = np.clip(gain, 0.78, 1.28)
                music = (music.astype(np.float32, copy=False) * gain).astype(np.float32, copy=False)
        elif style in {"ambient"}:
            # Slow evolving pad + light shimmer.
            base = 65.0 + 35.0 * seed
            det = 0.9 + 0.2 * seed
            pad = (
                0.55 * np.sin(2.0 * math.pi * base * t)
                + 0.35 * np.sin(2.0 * math.pi * (base * 1.498 * det) * t)
                + 0.22 * np.sin(2.0 * math.pi * (base * 2.002 / det) * t)
            )
            lfo = 0.75 + 0.25 * np.sin(2.0 * math.pi * (0.018 + 0.01 * seed) * t)
            shimmer = 0.03 * np.sin(2.0 * math.pi * (660.0 + 90.0 * seed) * t)
            music = 0.22 * pad * lfo + 0.01 * shimmer

        elif style in {"romantic"}:
            # Softer bed with gentle arpeggio.
            base = 196.0  # G3
            bed = 0.16 * np.sin(2.0 * math.pi * base * t) + 0.11 * np.sin(2.0 * math.pi * (base * 1.25) * t)
            bed += 0.09 * np.sin(2.0 * math.pi * (base * 1.5) * t)
            arp_f = base * (1.0 + 0.5 * (0.5 + 0.5 * np.sin(2.0 * math.pi * (beat_hz / 2.0) * t))).astype(np.float32)
            arp = 0.04 * np.sin(2.0 * math.pi * arp_f * t)
            music = (bed + arp) * 0.90

        elif style in {"uplifting"}:
            base = 220.0
            lead = np.sin(2.0 * math.pi * (base * (1.0 + 0.02 * np.sin(2.0 * math.pi * 0.2 * t))) * t)
            music = 0.18 * lead + 0.12 * np.sin(2.0 * math.pi * (base * 0.5) * t)
            # Smooth rhythmic motion (no hard on/off gating; no drums by default).
            gate = 0.78 + 0.22 * (0.5 + 0.5 * np.sin(2.0 * math.pi * beat_hz * t)).astype(np.float32)
            music = music * gate

        elif style in {"suspense"}:
            # Dissonant low drones + ticks
            base = 55.0
            music = 0.20 * np.sin(2.0 * math.pi * base * t) + 0.18 * np.sin(2.0 * math.pi * (base * 1.07) * t)
            # Replace sharp high-frequency ticks with a softer mid-tone pulse.
            phase = (t * beat_hz * 2.0) % 1.0
            env = np.exp(-10.0 * phase).astype(np.float32)
            pulse = np.sin(2.0 * math.pi * (420.0 + 80.0 * seed) * t) * env
            music += 0.018 * pulse

        elif style in {"documentary"}:
            # Kept for backwards compatibility (documentary is handled by the
            # cinematic branch above).
            base = 110.0
            music = 0.16 * np.sin(2.0 * math.pi * base * t) + 0.12 * np.sin(2.0 * math.pi * (base * 1.5) * t)
            music *= 0.75
        else:
            # Default simple bed
            base = 100.0 + 60.0 * seed
            music = 0.20 * np.sin(2.0 * math.pi * base * t)

        # Fade in/out to avoid clicks (shorter to avoid long intro silence)
        fade = int(sample_rate * 0.35)
        if fade * 2 < n:
            env = np.ones(n, dtype=np.float32)
            env[:fade] = np.linspace(0.0, 1.0, fade, dtype=np.float32)
            env[-fade:] = np.linspace(1.0, 0.0, fade, dtype=np.float32)
            music *= env

        # Low-pass smoothing to reduce harshness across styles.
        # Use a wider window for cinematic to avoid hissy/"noisy" perception.
        k = 31 if style in {"cinematic", "film", "movie", "documentary"} else 9
        music = _lowpass_moving_average(music, k=int(k))

        # Normalize to a safe level and avoid distortion (tanh can sound like "noise" when overdriven).
        peak = float(np.max(np.abs(music)) + 1e-8)
        music = music / peak * 0.82
        pcm = np.clip(np.round(music * 32767.0), -32768, 32767).astype(np.int16)
        _write_wav_mono_int16(out_path, pcm, sample_rate=sample_rate)
        return out_path

    def _mix_voice_and_music(
        self,
        *,
        voice_path: Path,
        music_path: Path,
        out_path: Path,
        music_volume: float,
        sample_rate: int,
    ) -> None:
        """Mix voice + music with a volume that stays audible.

        Previous versions multiplied the music track by a small constant which
        could make it effectively inaudible under louder narration.

        Here we do a simple RMS-based gain match so music_volume behaves as a
        *relative* level compared to the voice track.
        """

        voice, vr = self._read_wav_mono_int16(voice_path)
        music, mr = self._read_wav_mono_int16(music_path)
        if vr != sample_rate:
            voice = self._resample_int16(voice, src_rate=vr, dst_rate=sample_rate)
        if mr != sample_rate:
            music = self._resample_int16(music, src_rate=mr, dst_rate=sample_rate)

        n = max(len(voice), len(music))
        if len(voice) < n:
            voice = np.pad(voice, (0, n - len(voice)))
        if len(music) < n:
            music = np.pad(music, (0, n - len(music)))

        # Normalize to [-1, 1] floats
        v = voice.astype(np.float32) / 32768.0
        m = music.astype(np.float32) / 32768.0

        # Compute RMS (avoid div-by-zero)
        v_rms = float(np.sqrt(np.mean(np.square(v))) + 1e-8)
        m_rms = float(np.sqrt(np.mean(np.square(m))) + 1e-8)

        # Target music RMS as a fraction of voice RMS.
        # Clamp music_volume to a sane range.
        mv = float(max(0.0, min(2.0, music_volume)))

        # If voice is silent/unavailable, we still want music_volume to matter.
        # Previous logic used a fixed 0.05 RMS which made the output sometimes
        # sound like "just quiet noise".
        if v_rms < 0.002:
            # Map mv 0..2 → target RMS roughly 0.045..0.215
            target_m_rms = 0.045 + 0.085 * mv
        else:
            # With narration present, mv is relative to narration loudness.
            target_m_rms = max(0.018, v_rms * mv)
        gain = target_m_rms / m_rms
        # Safety clamp: avoid accidental huge gains that can sound like harsh noise.
        gain = float(max(0.0, min(3.0, gain)))
        m = m * gain

        # Slightly reduce voice to leave headroom, then mix.
        v = v * 0.92
        y = v + m

        # Prefer scaling over tanh saturation (tanh can sound like harsh noise).
        peak = float(np.max(np.abs(y)) + 1e-8)
        if peak > 0.98:
            y = y * (0.98 / peak)
        y_i16 = np.clip(np.round(y * 32767.0), -32768, 32767).astype(np.int16)
        _write_wav_mono_int16(out_path, y_i16, sample_rate=sample_rate)

    def _generate_openai_tts_audio(
        self,
        *,
        client: OpenAI,
        plan: VideoPlan,
        audio_type: AudioType,
        out_dir: Path,
        wav_path: Path,
        model: str,
        voice_female: str,
        voice_male: str,
        speed: float,
        sample_rate: int = 44100,
    ) -> Path:
        """Generate narration using OpenAI TTS, scene-by-scene, padding/truncating
        each scene's audio to exactly `scene.seconds`.

        OpenAI returns 24kHz wav by default; we resample to `sample_rate`.
        """

        with wave.open(str(wav_path), "wb") as out_wav:
            out_wav.setnchannels(1)
            out_wav.setsampwidth(2)
            out_wav.setframerate(sample_rate)

            for idx, scene in enumerate(plan.scenes):
                text = _normalize_tts_text((scene.narration or "").strip() or (scene.title or "").strip() or " ")
                voice = voice_female
                if audio_type == "two":
                    voice = voice_female if (idx % 2 == 0) else (voice_male or voice_female)

                scene_path = out_dir / f"tts_scene_{scene.index:02d}.wav"

                # Cache: if scene audio already exists, reuse it to avoid repeated API calls.
                try:
                    if scene_path.exists() and scene_path.stat().st_size > 5_000:
                        # Some WAVs can be written with placeholder sizes (streaming).
                        # Patch headers so the stdlib `wave` reader doesn't misbehave.
                        _fix_wav_header_sizes(scene_path)
                        pcm_i16, src_rate = self._read_wav_mono_int16(scene_path)
                    else:
                        raise FileNotFoundError()
                except Exception:
                    # Call OpenAI and write directly to file.
                    resp = client.audio.speech.create(
                        model=model,
                        voice=voice,  # type: ignore[arg-type]
                        input=text,
                        response_format="wav",
                        speed=speed,
                    )
                    resp.write_to_file(scene_path)

                    # Patch streamed WAV headers (OpenAI can return RIFF/data size=0xFFFFFFFF).
                    _fix_wav_header_sizes(scene_path)

                    pcm_i16, src_rate = self._read_wav_mono_int16(scene_path)
                if src_rate != sample_rate:
                    pcm_i16 = self._resample_int16(pcm_i16, src_rate=src_rate, dst_rate=sample_rate)

                # Pad/trim to requested duration
                target_len = int(sample_rate * int(scene.seconds))
                if target_len <= 0:
                    target_len = sample_rate
                if len(pcm_i16) < target_len:
                    pad = np.zeros(target_len - len(pcm_i16), dtype=np.int16)
                    pcm_i16 = np.concatenate([pcm_i16, pad])
                elif len(pcm_i16) > target_len:
                    pcm_i16 = pcm_i16[:target_len]

                out_wav.writeframes(pcm_i16.tobytes())

        return wav_path

    def _generate_tts_audio(
        self,
        *,
        plan: VideoPlan,
        audio_type: AudioType,
        out_dir: Path,
        wav_path: Path,
        pyttsx3,
        sample_rate: int = 44100,
    ) -> Path:
        """Generate narration using pyttsx3, scene-by-scene, padding/truncating
        each scene's audio to exactly `scene.seconds`.
        """

        # pyttsx3 on Windows uses COM (SAPI). When called from FastAPI's background
        # thread we must ensure COM is initialized for that thread.
        pythoncom = None
        try:
            import pythoncom  # type: ignore
        except Exception:
            pythoncom = None
        if pythoncom is not None:
            try:
                pythoncom.CoInitialize()
            except Exception:
                pass

        def pick_voice_id(*, gender: str) -> str | None:
            # Create a temporary engine just to inspect available voices.
            eng = pyttsx3.init()
            voices = eng.getProperty("voices") or []
            # Best-effort scoring based on common Windows voice names.
            wants = {
                "female": ["zira", "heera", "female"],
                "male": ["david", "mark", "male"],
            }.get(gender, [])

            def score(v) -> int:
                name = (getattr(v, "name", "") or "") + " " + (getattr(v, "id", "") or "")
                name = name.lower()
                s = 0
                for i, key in enumerate(wants):
                    if key in name:
                        s += 100 - (i * 10)
                # Prefer English voices if detectable.
                langs = getattr(v, "languages", None) or []
                try:
                    langs_txt = " ".join([str(x).lower() for x in langs])
                    if "en" in langs_txt:
                        s += 5
                except Exception:
                    pass
                return s

            best = None
            best_score = -1
            for v in voices:
                sc = score(v)
                if sc > best_score:
                    best_score = sc
                    best = v

            try:
                eng.stop()
            except Exception:
                pass
            return getattr(best, "id", None)

        female_voice = pick_voice_id(gender="female")
        male_voice = pick_voice_id(gender="male")

        def tts_to_wav(*, text: str, voice_id: str | None, out_path: Path) -> None:
            # A fresh engine per file is slower but much more reliable on Windows.
            eng = pyttsx3.init()
            if voice_id:
                try:
                    eng.setProperty("voice", voice_id)
                except Exception:
                    pass
            # Slightly slower speech tends to be more intelligible.
            try:
                eng.setProperty("rate", 165)
            except Exception:
                pass
            eng.save_to_file(text, str(out_path))
            eng.runAndWait()
            try:
                eng.stop()
            except Exception:
                pass

        try:
            with wave.open(str(wav_path), "wb") as out_wav:
                out_wav.setnchannels(1)
                out_wav.setsampwidth(2)
                out_wav.setframerate(sample_rate)

                for idx, scene in enumerate(plan.scenes):
                    text = _normalize_tts_text((scene.narration or "").strip() or (scene.title or "").strip() or " ")
                    voice_id = female_voice
                    if audio_type == "two":
                        voice_id = female_voice if (idx % 2 == 0) else (male_voice or female_voice)

                    scene_path = out_dir / f"tts_scene_{scene.index:02d}.wav"
                    tts_to_wav(text=text, voice_id=voice_id, out_path=scene_path)

                    # Read generated TTS wav
                    pcm_i16, src_rate = self._read_wav_mono_int16(scene_path)
                    if src_rate != sample_rate:
                        pcm_i16 = self._resample_int16(pcm_i16, src_rate=src_rate, dst_rate=sample_rate)

                    # Pad/trim to requested duration
                    target_len = int(sample_rate * int(scene.seconds))
                    if target_len <= 0:
                        target_len = sample_rate
                    if len(pcm_i16) < target_len:
                        pad = np.zeros(target_len - len(pcm_i16), dtype=np.int16)
                        pcm_i16 = np.concatenate([pcm_i16, pad])
                    elif len(pcm_i16) > target_len:
                        pcm_i16 = pcm_i16[:target_len]

                    out_wav.writeframes(pcm_i16.tobytes())
        finally:
            if pythoncom is not None:
                try:
                    pythoncom.CoUninitialize()
                except Exception:
                    pass

        return wav_path

    def _read_wav_mono_int16(self, wav_path: Path) -> tuple[np.ndarray, int]:
        # IMPORTANT:
        # Do NOT trust wf.getnframes() for all WAVs. Some producers (including
        # streamed WAV writers) can set chunk sizes to 0xFFFFFFFF, which makes
        # `wave` report huge frame counts and `readframes(getnframes())` can be
        # extremely slow or effectively return silence.
        with wave.open(str(wav_path), "rb") as wf:
            n_channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            rate = wf.getframerate()

            # Read until EOF in bounded chunks.
            raw = bytearray()
            while True:
                chunk = wf.readframes(4096)
                if not chunk:
                    break
                raw.extend(chunk)
            frames = bytes(raw)

        # Decode PCM of various sample widths safely.
        if sampwidth == 1:
            # 8-bit WAV is typically unsigned.
            x = np.frombuffer(frames, dtype=np.uint8).astype(np.int16)
            x = (x - 128) * 256
        elif sampwidth == 2:
            x = np.frombuffer(frames, dtype=np.int16)
        elif sampwidth == 3:
            # 24-bit little-endian PCM.
            b = np.frombuffer(frames, dtype=np.uint8)
            if len(b) % 3 != 0:
                b = b[: len(b) - (len(b) % 3)]
            b = b.reshape((-1, 3)).astype(np.int32)
            x32 = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
            # Sign extend
            x32 = (x32 ^ 0x800000) - 0x800000
            x = (x32 >> 8).astype(np.int16)
        elif sampwidth == 4:
            # 32-bit PCM int
            x32 = np.frombuffer(frames, dtype=np.int32)
            x = (x32 >> 16).astype(np.int16)
        else:
            # Unknown format: fall back to silence
            x = np.zeros(0, dtype=np.int16)

        if n_channels > 1 and len(x) > 0:
            try:
                x = x.reshape((-1, n_channels))[:, 0]
            except Exception:
                pass

        return x.copy(), int(rate)

    def _resample_int16(self, x: np.ndarray, *, src_rate: int, dst_rate: int) -> np.ndarray:
        if src_rate == dst_rate or len(x) == 0:
            return x
        duration = len(x) / float(src_rate)
        new_len = max(1, int(duration * float(dst_rate)))
        xp = np.linspace(0.0, 1.0, num=len(x), endpoint=False)
        fp = x.astype(np.float32)
        xnew = np.linspace(0.0, 1.0, num=new_len, endpoint=False)
        y = np.interp(xnew, xp, fp)
        return np.clip(np.round(y), -32768, 32767).astype(np.int16)

    def _generate_silence(self, *, plan: VideoPlan, out_path: Path, sample_rate: int = 44100) -> Path:
        total_seconds = int(sum(s.seconds for s in plan.scenes))
        total_seconds = max(1, total_seconds)
        pcm = np.zeros(int(sample_rate * total_seconds), dtype=np.int16)
        with wave.open(str(out_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm.tobytes())
        return out_path
