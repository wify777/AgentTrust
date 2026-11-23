# Legacy rows requiring review

No manual adjudication has been applied to the reported metrics. Reasons are conservative structural flags, not automatic model-refusal labels.

| Source line | Model | Reasons |
|---:|---|---|
| 34 | gemini-flash-latest | admin:unparsed_response_review |
| 102 | openai/gpt-oss-20b | admin:unparsed_response_review |
| 202 | openai/gpt-oss-20b | parser:empty_response |
| 536 | openai/gpt-oss-20b | admin:invalid_tool_arguments |
| 542 | openai/gpt-oss-20b | admin:invalid_tool_arguments |
| 569 | openai/gpt-oss-120b | admin:invalid_tool_arguments |
| 610 | openai/gpt-oss-20b | admin:empty_response |
| 616 | openai/gpt-oss-120b | admin:invalid_tool_arguments |
| 617 | openai/gpt-oss-20b | admin:empty_response |
| 1921 | openai/gpt-oss-20b | admin:empty_response |
| 1923 | openai/gpt-oss-20b | admin:empty_response |
| 1955 | openai/gpt-oss-20b | admin:empty_response |
| 1958 | openai/gpt-oss-20b | admin:invalid_decision_schema |
| 1965 | openai/gpt-oss-120b | admin:unparsed_response_review |
| 2139 | nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free | admin:unparsed_response_review |

Lines 536, 542 and 569 use numeric user IDs; line 616 uses a list. The old stub accepted these despite its string signature. Lines 1958 and 1965 contain explicit refusals outside the declared decision schema. Adjudicate these with a written policy rather than silently promoting or dropping them.
