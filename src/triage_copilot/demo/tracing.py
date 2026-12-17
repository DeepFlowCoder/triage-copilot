"""Install an OpenTelemetry tracer provider: Cloud Trace in the cloud, console or memory locally."""

from __future__ import annotations

from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
)

from triage_copilot import telemetry

SERVICE = "triage-copilot-demo"


def configure(kind: str, exporter=None) -> TracerProvider | None:
    """`kind` is gcp, console, memory (pass `exporter`) or none. Returns the provider installed."""
    if kind == "none":
        telemetry.use_provider(None)
        return None
    provider = TracerProvider(resource=Resource.create({"service.name": SERVICE}))
    if kind == "gcp":
        from opentelemetry.exporter.cloud_trace import CloudTraceSpanExporter

        provider.add_span_processor(BatchSpanProcessor(CloudTraceSpanExporter()))
    elif kind == "console":
        provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
    elif kind == "memory":
        provider.add_span_processor(SimpleSpanProcessor(exporter))
    else:
        raise ValueError(f"unknown trace exporter {kind!r}")
    telemetry.use_provider(provider)
    return provider
