# ╔══════════════════════════════════════════════════════════════╗
# ║  LUMINA FINANCE BACKEND — Production Dockerfile            ║
# ║  Multi-stage build for smaller image size                  ║
# ╚══════════════════════════════════════════════════════════════╝

# ─── Stage 1: Builder ──────────────────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /code

# Install system build dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libpq-dev && \
    rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# ─── Stage 2: Production ──────────────────────────────────
FROM python:3.12-slim

WORKDIR /code

# Install runtime dependencies only
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 curl && \
    rm -rf /var/lib/apt/lists/* && \
    groupadd -r lumina && useradd -r -g lumina lumina

# Copy installed Python packages from builder
COPY --from=builder /install /usr/local

# Copy application code
COPY . .

# Set ownership
RUN chown -R lumina:lumina /code

# Switch to non-root user
USER lumina

# Expose port (Render assigns PORT dynamically)
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD curl -f http://localhost:${PORT:-8000}/health || exit 1

# Production command — uses $PORT from Render
CMD uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 2 --log-level info
