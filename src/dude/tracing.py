import base64
import json
import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from google.protobuf.json_format import MessageToDict
from openinference.instrumentation.langchain import LangChainInstrumentor
from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)

DEFAULT_FILE = Path("out/traces.jsonl")
ID_FIELDS = {"traceId", "spanId", "parentSpanId"}


def _ids_to_hex(node: Any) -> Any:
    if isinstance(node, dict):
        return {
            k: base64.b64decode(v).hex()
            if k in ID_FIELDS and isinstance(v, str)
            else _ids_to_hex(v)
            for k, v in node.items()
        }
    if isinstance(node, list):
        return [_ids_to_hex(v) for v in node]
    return node


def to_otlp_json(spans: Sequence[ReadableSpan]) -> str:
    request = MessageToDict(encode_spans(spans), use_integers_for_enums=True)
    return json.dumps(_ids_to_hex(request), separators=(",", ":"))


class OTLPJsonFileExporter(SpanExporter):
    def __init__(self, path: Path) -> None:
        self.path = path

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(to_otlp_json(spans) + "\n")
            return SpanExportResult.SUCCESS
        except OSError:
            return SpanExportResult.FAILURE

    def shutdown(self) -> None:
        pass


@dataclass
class Tracing:
    targets: list[str] = field(default_factory=list)
    provider: TracerProvider | None = None
    instrumentor: LangChainInstrumentor | None = None

    def shutdown(self) -> None:
        if self.instrumentor is not None:
            self.instrumentor.uninstrument()
        if self.provider is not None:
            self.provider.shutdown()


def setup_tracing(setting: str | None = None) -> Tracing:
    raw = setting if setting is not None else os.getenv("DUDE_TRACING", "off")
    targets = [t.strip().lower() for t in raw.split(",") if t.strip()]
    targets = [t for t in targets if t != "off"]
    unknown = set(targets) - {"file", "otlp"}
    if unknown:
        raise ValueError(f"DUDE_TRACING: unknown target(s) {sorted(unknown)}; use file and/or otlp")
    if not targets:
        return Tracing()

    resource = Resource.create({"service.name": "dude", "openinference.project.name": "dude"})
    provider = TracerProvider(resource=resource)
    if "file" in targets:
        path = Path(os.getenv("DUDE_TRACE_FILE", str(DEFAULT_FILE)))
        provider.add_span_processor(SimpleSpanProcessor(OTLPJsonFileExporter(path)))
    if "otlp" in targets:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))

    instrumentor = LangChainInstrumentor()  # type: ignore[no-untyped-call]
    instrumentor.instrument(tracer_provider=provider)
    return Tracing(targets=targets, provider=provider, instrumentor=instrumentor)
