# Pavilion Backend — Dockerfile
# Builds a lean production image for Google Cloud Run
#
# Multi-stage build:
#   Stage 1 (builder) — installs dependencies into a virtual env
#   Stage 2 (runtime) — copies only the venv and app code, no build tools
#
# Cloud Run requirements:
#   - Must listen on $PORT (default 8080)
#   - Container must start within 4 minutes
#   - Use non-root user for security best practices

# ── Stage 1: Builder ──────────────────────────────────────────────────────────
FROM python:3.11-slim AS builder

WORKDIR /build

# Install build dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Create virtual environment
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Install Python dependencies
COPY requirements.txt .
RUN pip install --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# ── Stage 2: Runtime ──────────────────────────────────────────────────────────
FROM python:3.11-slim AS runtime

# Security: run as non-root user
RUN groupadd -r pavilion && useradd -r -g pavilion pavilion

WORKDIR /app

# Copy virtual environment from builder stage
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Copy application source
COPY --chown=pavilion:pavilion . .

# Switch to non-root user
USER pavilion

# Cloud Run injects $PORT — default to 8080 for local Docker runs
ENV PORT=8080
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# Health check — Cloud Run uses this to confirm the container is ready
HEALTHCHECK --interval=30s --timeout=10s --start-period=10s --retries=3 \
    CMD python -c "import httpx; httpx.get('http://localhost:${PORT}/health').raise_for_status()"

EXPOSE $PORT

# Start uvicorn — single worker on Cloud Run (scale via instances, not workers)
CMD exec uvicorn main:app \
    --host 0.0.0.0 \
    --port $PORT \
    --workers 1 \
    --log-level info \
    --access-log