FROM python:3.11-slim

# Faster logs + predictable runtime.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=9000 \
    # Ensure the app uses the system ffmpeg we install below.
    IMAGEIO_FFMPEG_EXE=/usr/bin/ffmpeg

WORKDIR /app

# System dependencies:
# - ffmpeg: required for image decode fallback and final MP4 rendering
# - espeak: enables pyttsx3 offline TTS on Linux (best-effort)
# - fonts-dejavu-core: decent default fonts for subtitle rendering
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ffmpeg \
        espeak \
        fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

EXPOSE 9000

CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "9000"]
