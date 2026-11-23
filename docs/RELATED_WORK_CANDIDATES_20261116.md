# Related-work candidates, 16 Nov 2026

Source: a one-shot literature query to the Hermes agent on the monoblock (OpenCode Go model, no project data sent).
Checked by the maintainer on 16 Nov 2026 against the arXiv API: **every ID exists, and title, first author and number of authors match.**
**Not checked:** that the papers say what the list claims (relevance notes below are Hermes's, not verified), venue and year claims
beyond arXiv, and Hermes's statement that Prompt Infection gained a third author in an ESORICS 2025 workshop version (arXiv lists 2 authors).
Read each paper before citing it. None of these is in `RELATED_WORK_DRAFT_20261109.md` yet (AgentDojo and InjecAgent already are).
No design, analysis or reporting choice of the main run depends on this file.

| arXiv | Title (as on arXiv) | First author | Authors | Hermes's note, unverified |
|---|---|---|---|---|
| 2410.07283 | Prompt Infection: LLM-to-LLM Prompt Injection within Multi-Agent Systems | Lee | 2 | injection spreading between agents |
| 2506.09956 | LLMail-Inject: A Dataset from a Realistic Adaptive Prompt Injection Challenge | Abdelnabi | 25 | benchmark / dataset |
| 2509.14285 | A Multi-Agent LLM Defense Pipeline Against Prompt Injection Attacks | Hossain | 6 | defense |
| 2602.22724 | AgentSentry: Mitigating Indirect Prompt Injection in LLM Agents via Temporal Causal Diagnostics and Context Purification | Zhang | 11 | defense |
| 2609.17648 | Trust propagation and structural containment in Multi-agent LLM pipelines | Safin | 4 | closest to Parser -> Admin (forged approval in a retrieved document) |
| 2609.22949 | Beyond Single-Model Injection: A Threat Model and Defense Architecture for Prompt Injection in Multi-Agent Systems | Paul | 2 | threat model |
| 2610.05640 | Can CaMeLs Talk? Securing Multi-Agent Systems Against Indirect Prompt Injection Attacks | Peters-Gill | 5 | injection across an orchestrator-to-agent boundary |
| 2610.23254 | Ignored, Not Refused: What Low Prompt-Injection Success Rates Hide in Small Tool-Using Agents | Zarif | 7 | evaluation methodology, small models |
