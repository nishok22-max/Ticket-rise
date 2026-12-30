# One image, shared by trainer / api / evaluator (different commands per service).
# Pinned base (no :latest), slim, non-root -- Requirements 8 & 9.
FROM python:3.11-slim

WORKDIR /app

# Install deps first so the layer caches across code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Application code.
COPY src/ ./src/

# Non-root user (Requirement 9). uid 1000 matches the compose `user:`.
# Pre-create the volume mount points owned by appuser: a fresh named volume
# inherits the mount-point's ownership from the image, so this is what lets the
# non-root trainer/evaluator WRITE to /models.
RUN useradd --create-home --uid 1000 appuser \
    && mkdir -p /models /data \
    && chown -R appuser:appuser /models /data
USER appuser

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    MODEL_DIR=/models \
    DATA_DIR=/data

# Default command; overridden per-service in docker-compose.yml.
# Run from /app so `python src/serve.py` puts src/ on sys.path[0]
# (serve.py imports db + common, which sit beside it).
CMD ["python", "src/serve.py"]
