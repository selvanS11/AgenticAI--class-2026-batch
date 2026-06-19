# Video Creation Agent (FastAPI)

This project is a simple **browser-based AI Video Creation Agent** running on **port 9000**.

## What it does

Workflow:

1. User submits content + prompt + optional attachments
2. Planning Agent creates a scene plan (editable, confirmable)
3. User selects audio type (single/two persons) + duration
4. Media generation:
   - Audio Agent (TTS placeholder)
   - Image Agent (use uploaded images, otherwise generate placeholders)
5. Video Composer stitches a downloadable MP4
6. User can provide edit feedback to regenerate

## Setup

1) Create `.env` from your key file:

```bat
a\Scripts\python.exe scripts\setup_env.py
```

2) Install deps:

```bat
a\Scripts\pip.exe install -r requirements.txt
```

3) Run server on port 9000:

```bat
a\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 9000
```

Open:

http://localhost:9000

## Notes

- `.env` is gitignored.

## New: OpenAI-powered cinematic output

This version can generate a **movie-like** result:

- Planning Agent uses OpenAI to analyze content and produce a structured scene plan (with subtitles + motion hints)
- Audio Agent uses **OpenAI TTS voices** (instead of Windows/pyttsx3)
- Image Agent can generate cinematic scene images using **DALL·E 3**
- Video Composer overlays subtitles and adds simple motion + fades

### Environment options (.env)

```env
OPENAI_API_KEY=sk-...

# Planner
USE_OPENAI_PLANNER=true
OPENAI_PLANNER_MODEL=gpt-4o-mini

# TTS
USE_OPENAI_TTS=true
OPENAI_TTS_MODEL=gpt-4o-mini-tts
OPENAI_TTS_VOICE_FEMALE=nova
OPENAI_TTS_VOICE_MALE=onyx
OPENAI_TTS_SPEED=1.0

# Images
USE_OPENAI_IMAGES=true
OPENAI_IMAGE_MODEL=dall-e-3

# Background music (local synth)
ENABLE_BACKGROUND_MUSIC=true
MUSIC_VOLUME=0.18
MUSIC_STYLE=cinematic

# Fallback (optional)
ALLOW_PYTTSX3_FALLBACK=false
```

### Smoke test (longer waits)

When OpenAI images+TTS are enabled, generation can take several minutes.

PowerShell:

```powershell
$env:SMOKE_MAX_WAIT_SECONDS='1200'
a\Scripts\python.exe scripts\smoke_test.py
```

CMD:

```bat
set SMOKE_MAX_WAIT_SECONDS=1200
a\Scripts\python.exe scripts\smoke_test.py
```
