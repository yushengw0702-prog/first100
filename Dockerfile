FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PLAYWRIGHT_BROWSER_EXECUTABLE=/usr/bin/chromium
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends chromium ffmpeg nodejs npm fonts-noto-cjk && rm -rf /var/lib/apt/lists/*
COPY requirements.txt ./
RUN pip install -r requirements.txt
RUN python -c "from huggingface_hub import snapshot_download; snapshot_download('Systran/faster-whisper-tiny')"
COPY remotion/package*.json remotion/
RUN cd remotion && npm ci
COPY . .
ENV FIRST100_CLOUD=1 STUDY_WHISPER=tiny
CMD ["sh", "-c", "uvicorn opc_agent.study:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1"]
