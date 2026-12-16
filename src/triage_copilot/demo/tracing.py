"""Install an OpenTelemetry tracer provider: Cloud Trace in the cloud, console or memory locally."""

from __future__ import annotations

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
)

SERVICE = "triage-copilot-demo"


def configure(kind: str, exporter=None) -> TracerProvider | None:
    """`kind` is gcp, console, memory (pass `exporter`) or none. Returns the provider installed."""
    if kind == "none":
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
    trace.set_tracer_provider(provider)
    return provider
