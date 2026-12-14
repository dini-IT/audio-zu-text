# SPDX-License-Identifier: AGPL-3.0-only
FROM python:3.14.10-slim-trixie AS media-reader
COPY scripts/build_media_reader.sh /build_media_reader.sh
RUN sh /build_media_reader.sh

FROM python:3.14.10-slim-trixie AS source
WORKDIR /source
COPY . .
RUN python scripts/build_source_archive.py --output /source.tar.gz

FROM python:3.14.10-slim-trixie AS base
LABEL org.opencontainers.image.source="https://github.com/dini-IT/audio-zu-text" \
    org.opencontainers.image.licenses="AGPL-3.0-only"
COPY LICENSE LICENSING.md THIRD_PARTY_NOTICES.md /usr/share/doc/audio-zu-text/
COPY scripts/dependency_inventory.py /usr/share/doc/audio-zu-text/dependency_inventory.py
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
# Security floors for packages inherited from the Python base image.
RUN apt-get update && apt-get satisfy -y --no-install-recommends ffmpeg libgomp1 \
        'openssl (>= 3.5.10-1~deb13u1)' 'libssl3t64 (>= 3.5.10-1~deb13u1)' \
        'openssl-provider-legacy (>= 3.5.10-1~deb13u1)' 'libzstd1 (>= 1.5.7+dfsg-1+deb13u1)' \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 app
COPY --from=media-reader /reader /opt/media-reader
COPY requirements.txt .
RUN pip install --upgrade pip==26.2 && pip install -r requirements.txt
FROM base AS web
COPY --from=source /source.tar.gz /usr/share/doc/audio-zu-text/source.tar.gz
COPY app ./app
COPY migrations ./migrations
COPY alembic.ini .
USER app
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "2", "--threads", "4", "--timeout", "180", "app:create_app()"]

FROM web AS mcp
USER root
COPY requirements-mcp.txt .
RUN pip install -r requirements-mcp.txt
USER app
CMD ["python", "-m", "app.mcp_server"]

FROM mcp AS test
USER root
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*
COPY requirements-worker.txt /tmp/worker-constraints.txt
RUN pip install pytest==9.0.3 m3u8 -c /tmp/worker-constraints.txt
COPY tests ./tests
COPY scripts ./scripts
CMD ["python", "-m", "pytest", "-q"]

FROM base AS worker
USER root
ARG NOSCRIBE_COMMIT=03d4d181b00bb1a6e1a1c3a1cf9e6ee082c32836
ENV PYTHONPATH=/opt/noscribe XDG_CONFIG_HOME=/models/config XDG_CACHE_HOME=/models/cache \
    HF_HOME=/models/huggingface HF_HUB_DISABLE_TELEMETRY=1 ORT_DISABLE_TELEMETRY=1 PYANNOTE_METRICS_ENABLED=0 \
    MPLBACKEND=Agg OMP_NUM_THREADS=4
RUN apt-get update && apt-get install -y --no-install-recommends tk libsndfile1 curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN mkdir -p /opt/noscribe \
    && curl -fL --retry 3 "https://codeload.github.com/kaixxx/noScribe/tar.gz/${NOSCRIBE_COMMIT}" \
       | tar -xz --strip-components=1 -C /opt/noscribe
COPY requirements-cpu.txt .
RUN pip install -r requirements-cpu.txt --index-url https://download.pytorch.org/whl/cpu
COPY requirements-worker.txt .
RUN pip install -c requirements-cpu.txt -r requirements-worker.txt && pip check
COPY scripts/check_worker_runtime.py ./scripts/check_worker_runtime.py
RUN python scripts/check_worker_runtime.py
COPY scripts/secure_speaker_models.py /opt/noscribe/noScribe/secure_speaker_models.py
RUN python /opt/noscribe/noScribe/secure_speaker_models.py
ENV TORCH_FORCE_WEIGHTS_ONLY_LOAD=1
RUN mkdir -p /models /data && python -m noScribe --help \
    && chown -R app:app /models /data
COPY --from=source /source.tar.gz /usr/share/doc/audio-zu-text/source.tar.gz
COPY app ./app
COPY scripts/check_transcription.py ./scripts/
USER app
CMD ["python", "-m", "app.worker"]
