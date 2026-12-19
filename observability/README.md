# observability: viewing saved traces

How dude writes traces is in the `tracing.py` section of [../src/dude/README.md](../src/dude/README.md#tracingpy). Update this file when you change a config here.

## Files
| File | What it does |
|---|---|
| `replay-collector.yaml` | OpenTelemetry Collector config that replays saved trace files (`out/*.jsonl`, OTLP JSON) into a local Phoenix |

## replay-collector.yaml
| Part | Meaning |
|---|---|
| receiver `otlpjsonfile` | reads every `*.jsonl` under `/traces` from the beginning |
| exporter `otlphttp/phoenix` | sends to Phoenix on your PC (`host.docker.internal:6006`; `/v1/traces` is added) |
| exporter `debug` | prints a short summary of what was sent |
| pipeline `traces` | file receiver → both exporters |

Run it from the repo root while Phoenix is running (see the repo README, "Tracing"), then open http://localhost:6006:
```powershell
docker run --rm -v ${PWD}/out:/traces:ro -v ${PWD}/observability:/cfg:ro otel/opentelemetry-collector-contrib --config /cfg/replay-collector.yaml
```
Not tested yet.
