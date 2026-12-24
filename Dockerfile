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

# The image stays under the 450 MiB check only because these are dropped: packages' own test
# suites (pandas alone is about 10 MiB compressed) and phonenumbers' geocoding, carrier and
# time-zone tables, which Presidio's phone matcher never imports. This must run in the build
# stage; deleting in the final stage would leave the files in the copied layer.
RUN find /opt/venv/lib -type d -name tests -prune -exec rm -rf {} + \
    && rm -rf /opt/venv/lib/python3.12/site-packages/phonenumbers/geodata \
              /opt/venv/lib/python3.12/site-packages/phonenumbers/carrierdata \
              /opt/venv/lib/python3.12/site-packages/phonenumbers/tzdata

FROM python:3.12-slim
COPY --from=build /opt/venv /opt/venv
COPY --from=build /app /app
WORKDIR /app
RUN useradd --create-home app
USER app
# Gradio otherwise calls api.gradio.app at startup and reports usage, which the privacy notice
# does not mention.
ENV PORT=8080 TRIAGE_TRACE=gcp TRIAGE_WORK_DIR=/tmp GRADIO_ANALYTICS_ENABLED=False
EXPOSE 8080
CMD ["/opt/venv/bin/triage-demo", "serve"]
