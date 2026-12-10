FROM node:22-alpine AS frontend-builder

WORKDIR /build/web

COPY web/package.json web/pnpm-lock.yaml ./

RUN corepack enable \
    && pnpm install --frozen-lockfile

COPY web ./

RUN pnpm build

FROM python:3.11-slim

ARG INSTALL_EXTRAS=postgres

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_ENV=prod \
    HOST=0.0.0.0 \
    PORT=9999 \
    TZ=Asia/Shanghai

WORKDIR /app

COPY pyproject.toml ./
COPY app ./app
COPY migrations ./migrations

RUN python -m pip install --upgrade pip \
    && if [ -n "${INSTALL_EXTRAS}" ]; then python -m pip install ".[${INSTALL_EXTRAS}]"; else python -m pip install .; fi

COPY --from=frontend-builder /build/web/dist ./web/dist

RUN groupadd --gid 10001 appuser \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /app/storage /app/app/logs /app/exports/auditlogs /app/.runtime \
    && chmod 700 /app/.runtime \
    && chown -R 10001:10001 /app/storage /app/app/logs /app/exports /app/.runtime

USER appuser

EXPOSE 9999

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9999/health', timeout=3)"

CMD ["python", "-m", "app", "serve"]
