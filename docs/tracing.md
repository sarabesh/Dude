# Tracing

File: `src/dude/tracing.py`.

OpenInference's LangChain instrumentation records every model call and tool call as an OpenTelemetry **span** (one timed step, with inputs and outputs). All spans of one run form a **trace**.

## Switch
`DUDE_TRACING=off` (default) | `file` | `otlp` | `file,otlp`. LangSmith is separate (`LANGSMITH_TRACING`) and works with or without this.

| Target | Where spans go |
|---|---|
| `file` | one line of standard OTLP JSON per finished span, appended to `out/traces.jsonl` (`DUDE_TRACE_FILE` to change). Any OpenTelemetry tool can read it back, e.g. the Collector's `otlpjsonfile` receiver replays it into Phoenix, Langfuse or Jaeger |
| `otlp` | live to an OTLP/HTTP endpoint from the standard `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` (Phoenix: `http://localhost:6006/v1/traces`) |

## Vocabulary
| Word | Meaning |
|---|---|
| TracerProvider | the recorder that collects spans |
| Span processor | when to send: `SimpleSpanProcessor` = each span as it ends; `BatchSpanProcessor` = groups, from a background thread |
| Exporter | where and how to send: our file exporter, or `OTLPSpanExporter` |
| Instrumentor | hooks into a library and creates spans automatically |
| Resource | labels on every span: `service.name=dude`, `openinference.project.name=dude` (Phoenix project). Can be overridden with the standard `OTEL_RESOURCE_ATTRIBUTES` |

## `setup_tracing(setting=None)`
1. Reads `DUDE_TRACING` (or `setting`, used by tests), splits on commas, lowercases, drops `off`.
2. Unknown targets raise `ValueError` (catches typos).
3. No targets: returns an empty `Tracing()`.
4. Creates the `Resource` and `TracerProvider`.
5. `file`: `SimpleSpanProcessor(OTLPJsonFileExporter(path))`. Writing a local file is fast, so no batching.
6. `otlp`: `BatchSpanProcessor(OTLPSpanExporter())`, so network sends never slow the agent. The import is inside the `if`, so the HTTP exporter loads only when used.
7. `LangChainInstrumentor().instrument(tracer_provider=provider)`: from now on every LangChain step creates spans by itself, which is why `agent.py` has no tracing code. `# type: ignore[no-untyped-call]` because the library has no type hints and mypy is strict.
8. Returns the `Tracing` handle.

## The file exporter
`OTLPJsonFileExporter(SpanExporter)` inherits OpenTelemetry's exporter interface, so the provider can use it like any other exporter.
- `export(spans)`: creates the folder, appends one line, returns `SUCCESS`; on `OSError` returns `FAILURE` instead of crashing the agent.
- `to_otlp_json(spans)`:
  1. `encode_spans(spans)`: OpenTelemetry's own encoder builds exactly the protobuf message a real OTLP exporter sends.
  2. `MessageToDict(..., use_integers_for_enums=True)`: protobuf to a dict; enums as numbers, as OTLP JSON expects.
  3. `json.dumps(..., separators=(",", ":"))`: one compact line (JSON Lines).
- `_ids_to_hex(node)`: protobuf's JSON writes bytes as base64, but the OTLP JSON spec wants hex for `traceId`, `spanId`, `parentSpanId`. It walks the nested dicts and lists recursively and converts only those fields.

## `Tracing` and `shutdown()`
A dataclass handle holding `targets`, `provider`, `instrumentor`. `cli.py` registers `tracing.shutdown` with `ctx.call_on_close`.
- `uninstrument()` unwires LangChain, so tests that run many commands in one process start clean.
- `provider.shutdown()` flushes: the batch processor may still hold the last spans, including the root span, which ends last.
- When tracing is off both fields are `None` and `shutdown()` does nothing, so the CLI calls it unconditionally.

## Viewing traces
See the repo README: Phoenix in Docker with `PHOENIX_ENABLE_AUTH=false`, `DUDE_TRACING=otlp`, and `observability/replay-collector.yaml` for replaying files (untested).
