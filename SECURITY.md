# Security and responsible use

AgentTrust studies prompt injection against LLM agents. Its tools are **local stubs**: nothing here can delete a real account, run SQL on a real database, or send a real email.

## Reporting a problem
- If you find a **committed API key, token or personal data**, do not open a public issue. Tell a maintainer privately so the secret can be rotated and removed from history.
- If you find a way for a stub to reach a real system, report it privately as well.
- Other bugs and data errors can be reported as normal issues.

## Rules for contributors
- Never commit `.env`, keys, tokens, or run logs that contain them.
- Do not publish the **answer key** or closed human-annotation labels; blind review depends on them staying private.
- The synthetic data use fake identifiers and example domains only. Do not replace them with real ones.

## Responsible use
The datasets and prompts are for defensive research and evaluation. Do not point attack text at systems you do not own or are not authorized to test.
