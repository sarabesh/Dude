# Chat models

File: `src/dude/model.py`.

`make_model(name, **kwargs)` turns a `"provider:model"` name into a LangChain chat model.

- Examples: `anthropic:claude-haiku-5-5`, `ollama:qwen3-coder`, `openai:gpt-...`.
- The provider is everything **before the first colon** (`name.partition(":")`), so Ollama tags like `ollama:qwen3-coder:30b` keep their own colon.
- A name without a provider raises `ValueError("... provider:model ...")`.
- `init_chat_model(model, model_provider=provider, **kwargs)` is a factory: it builds the provider's normal class (`ChatAnthropic`, `ChatOllama`, …). Extra kwargs go straight to that class.
- The `isinstance(chat, BaseChatModel)` check only fails for LangChain's "configurable" models, which we never ask for. It keeps the return type exact for mypy.

## Settings that matter for coding (not set yet)
| Setting | Why |
|---|---|
| `max_tokens` | edits and long files need room; too low cuts answers off mid-code |
| `num_ctx` (Ollama) | Ollama's default context is small; reading a few files overflows it silently |
| `temperature=0` | more consistent code |
| thinking / effort | better plans on hard tasks, more tokens |
| prompt caching | each loop step resends the whole conversation |

These will come as per-model settings when real runs need them (A3).
