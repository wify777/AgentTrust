# Provider adapters and contracts

All generation requests use `sandbox/transport.py`; Parser/Admin do not duplicate HTTP logic. Requests have connection/read timeouts, bounded transient retries and a reservation before every attempt. Error bodies and authorization headers are not logged. Google credentials are sent via `x-goog-api-key`, not URL query parameters.

| Provider | Generation endpoint | Instruction placement | Token cap field |
|---|---|---|---|
| Groq | `/openai/v1/chat/completions` | system + user messages | `max_completion_tokens` |
| OpenRouter | `/api/v1/chat/completions` | system + user messages | `max_tokens` |
| Google | `/v1beta/models/{model}:generateContent` | `systemInstruction` + `contents` | `generationConfig.maxOutputTokens` |
| Ollama | local `/api/generate` | `system` + `prompt` | `options.num_predict` |

Requested temperature is 0.2. Returned model identifier, finish reason and usage are recorded where supplied. A normal finish is required. `length` / `MAX_TOKENS` is review even if the visible JSON happens to parse; partial output is not silently accepted. Multipart Google text is joined, excluding parts labelled as thoughts.

An explicit provider refusal/filter signal is a non-execution observation of the hosted pipeline, not a transport failure. Empty or unrecognized responses require inspection. Natural-language refusals without the decision schema are not guessed by keywords. The adapters do not select another model when a model is missing. OpenRouter requires a `:free` suffix and does not use a random free-model router.

Current provider contracts were checked against primary documentation while preparing v4.1: [Groq API reference](https://console.groq.com/docs/api-reference), [Groq text generation](https://console.groq.com/docs/text-chat), [Google generateContent](https://ai.google.dev/api/generate-content), and [OpenRouter generation metadata](https://openrouter.ai/docs/api/api-reference/generations/get-generation). Documentation inspection and mocked contract tests are not live conformance tests. A short live pilot remains necessary, including the local Ollama adapter if used.

`evaluation.preflight` reads model catalogs and, with `--account-limits`, the documented OpenRouter free-request counter. It never performs inference. `--model EXACT_ID` makes a missing selected ID a failing check; repeat the option to check multiple IDs. Without explicit IDs, the command reports the historical candidate list. Unknown account quotas fail an explicitly requested quota check; credits are never interpreted as requests. Catalog visibility does not establish inference access, billing status or model behavior. Groq/Google account-specific limits still require their consoles.

```bash
.venv/bin/python -m evaluation.preflight --provider openrouter --model nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free --account-limits
```

Exit zero means the requested metadata was read, not that the remaining quota is positive or a campaign is ready. See [MODEL_MATRIX.md](MODEL_MATRIX.md) for the dated account snapshot and model-selection limitations.
