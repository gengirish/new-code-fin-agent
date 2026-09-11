# syntax=docker/dockerfile:1

FROM python:3.12-slim AS base

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
COPY alembic.ini ./
COPY alembic/ ./alembic/
COPY quorum/ ./quorum/

# The observability extra (Langfuse, Sentry, OpenTelemetry) is inert until its env
# vars are set; without it in the image, setting them in production does nothing.
RUN pip install ".[observability]"

FROM python:3.12-slim AS production

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 appuser

COPY --from=base /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY --from=base /usr/local/bin /usr/local/bin
COPY --from=base /app/quorum /app/quorum
COPY --from=base /app/alembic /app/alembic
COPY --from=base /app/alembic.ini /app/alembic.ini

USER appuser

EXPOSE 8080

CMD ["sh", "-c", "uvicorn quorum.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
