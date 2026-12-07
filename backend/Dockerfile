# Build context = thư mục gốc repo (cần cả orchestrator/ và uv.lock)
#   docker build -f backend/Dockerfile -t cyberrange/backend .
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/srv/.venv

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv

# iproute2 + iptables: worker dùng để debug/fallback lệnh `ip`, `tc`, `iptables`
RUN apt-get update \
 && apt-get install -y --no-install-recommends iproute2 iptables util-linux wireguard-tools \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /srv
# 1) cài dependency trước (cache layer)
COPY pyproject.toml uv.lock ./
COPY backend/pyproject.toml backend/pyproject.toml
COPY orchestrator/pyproject.toml orchestrator/pyproject.toml
RUN uv sync --frozen --no-dev --package cyberrange-backend --no-install-workspace

# 2) copy source và cài workspace packages
COPY orchestrator orchestrator
COPY backend backend
COPY scripts/seed.py /srv/scripts/seed.py
RUN chmod -R a+rX backend orchestrator scripts && uv sync --frozen --no-dev --package cyberrange-backend

ENV PATH="/srv/.venv/bin:$PATH"
WORKDIR /srv/backend

# API chạy non-root. Worker override `user: root` trong compose (cần netlink trên host).
RUN useradd --system --uid 10001 --home /nonexistent app
RUN install -d -o app -g app -m 0750 /srv/scenario-bundles
COPY --chown=app topologies /srv/topologies
USER app

EXPOSE 8000
# Nginx logs the path without the query string, which can carry a WebSocket ticket.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*' --no-access-log"]
