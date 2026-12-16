FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.16 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /app

# Dependencies first, so a code-only change reuses this layer.
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --locked --no-dev --no-install-project

COPY . .
RUN uv sync --locked --no-dev

RUN useradd --create-home app
USER app
ENV PORT=8080 TRIAGE_TRACE=gcp TRIAGE_WORK_DIR=/tmp
EXPOSE 8080
CMD ["/opt/venv/bin/triage-demo", "serve"]
