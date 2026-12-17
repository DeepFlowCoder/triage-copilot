# Artifact Registry stores 0.5 GB a month for free, so the image keeps only what the demo runs:
# the build stage's uv, its download cache and the training-only dependency group stay out.
FROM python:3.12-slim AS build

COPY --from=ghcr.io/astral-sh/uv:0.13.16 /uv /usr/local/bin/uv
# The venv links to this image's Python, which the final stage shares; a Python downloaded by uv
# would live outside the copied folders.
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# Dependencies first, so a code-only change reuses this layer.
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --locked --no-default-groups --no-install-project

COPY . .
RUN uv sync --locked --no-default-groups

FROM python:3.12-slim
COPY --from=build /opt/venv /opt/venv
COPY --from=build /app /app
WORKDIR /app
RUN useradd --create-home app
USER app
ENV PORT=8080 TRIAGE_TRACE=gcp TRIAGE_WORK_DIR=/tmp
EXPOSE 8080
CMD ["/opt/venv/bin/triage-demo", "serve"]
