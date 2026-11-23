# Groq quota audit and collection schedule — 2026-09-30

**Обновление 4 октября 2026:** локальная оценка байтами заблокировала один Admin-запрос до отправки. [Отдельный операционный профиль v2](QUOTA_GUARD_V2.md) использует токенизатор с запасом и ожидание до истечения минутного резерва. Проверка 379 сохранённых входов не обнаружила недооценки; одна техническая задача успешно повторена без изменения научных настроек. Ограничения 6400/минуту и 160000/24 часа остаются прежними. Актуальное продолжение — `scripts/continue_main_attacks.py --quota-profile v2`; [порядок запуска](MAIN_ATTACK_RUN.md).

**Обновление 3 октября 2026:** полный набор из 120 контролей GPT-OSS 20B испытан; результаты и техническая история — в [финальном отчёте](../results/v4_2_controls/review.md). Отдельная кампания на 540 атак уже начата; [инструкция и актуальные отчёты](MAIN_ATTACK_RUN.md). Числа ниже описывают исторический аудит квоты 30 сентября.

**Historical quota audit (2026-09-30).** At that checkpoint, collection was paused with 39 completed controls and 89 HTTP attempts: 85 successful responses and four HTTP 429 responses. No model requests were issued for this audit. Collection resumed through the quota wrapper on 2026-10-01; see the [current control report](../results/v4_2_controls/review.md) for live collection counts. Main attacks have not started.

This document estimates the first GPT-OSS 20B campaign. For the full project, old/new counts, all six previous model IDs and newly checked provider quotas, see [MODEL_MATRIX.md](MODEL_MATRIX.md). In particular, the 5–7-day attack estimate below does not apply to OpenRouter's 50-request daily allowance or to other models without measured usage.

## Verified limits and the actual stop

Groq publishes these Free Plan limits for `openai/gpt-oss-20b`: **30 requests/minute, 1,000 requests/day, 8,000 tokens/minute and 200,000 tokens/day**. Limits apply at organization level; another key in the same organization does not provide another allowance. Account exceptions are possible. The saved provider error independently confirms the **200,000 TPD** limit for this campaign. The other three values are published defaults, not independently verified account settings. See [Groq rate limits](https://console.groq.com/docs/rate-limits).

The last failed request at 14:58:07 UTC reported 199,649 tokens used and 641 requested. Earlier failed requests suggested waits of roughly two to four minutes. Those waits concern individual requests, not restoration of an entire campaign's allowance. Neither the saved evidence nor the cited documentation establishes a daily midnight reset for this account. Do not promise a reset at midnight UTC or 05:00 UTC+5.

Groq's token remaining/reset headers refer to **TPM**, not TPD. Cached tokens are exempt from rate limits. Our retained gross usage therefore cannot serve as an exact live provider quota balance. Existing diagnostics do not retain rate-limit headers. See [Groq rate limits](https://console.groq.com/docs/rate-limits).

## What used the allowance

Each ordinary completed trial calls Parser and Admin. Some self-confirmation trials add one more call. Technical retries consume additional request attempts. For the current controls, 39 × 2 + seven confirmations = 85 successful calls; four 429 attempts bring the total to 89.

The following are sums of retained response usage from four campaigns on September 30 UTC, including input and output tokens. They are **not** a reconstruction of the provider's quota window.

| Collection | Request reservations | Retained total tokens |
|---|---:|---:|
| v4.1 full controls | 258 | 135,479 |
| v4.1 attack pilot | 72 | 53,237 |
| v4.2 diagnostic controls | 63 | 32,518 |
| v4.2 full controls, partial | 89 | 45,280 |
| Total | 482 | 266,514 |

Thus 221,234 tokens had already been recorded in earlier collections before the latest campaign. It did not begin with a fresh allowance. Usage accumulated over time can exceed a nominal daily quota because the provider's replenishment/window and cache accounting differ from a sum by UTC date. Some historical rejected responses lack usage; other applications can also use the organization quota. The current campaign reports zero cached tokens; the earlier controls report 1,024. No exact remaining daily balance can be inferred here.

Machine-readable totals, counting method and journal hashes: quota_audit_20260930.json (not included in the public copy). The audit uses per-attempt diagnostics where available, otherwise stage metadata, without counting both copies. It excludes older collections without usable usage records.

## Estimate for finishing one model

| Work | Basis | Approximate gross tokens |
|---|---|---:|
| Remaining 81 control outcomes | 45,280 / 39 observed valid controls | 94,000 |
| Full 120 controls, including completed outcomes | Same current-control mean | 139,000 |
| Main 540 attack trials | 53,237 / 36 attempted pilot trials × 540 | 799,000 |
| Main attacks with 25% planning allowance | Pilot extrapolation × 1.25 | 998,000 |

The attack estimate includes all 36 pilot attempts, including three review cases, rather than dividing their tokens by only 33 valid outcomes. The pilot had lower v4.1 output caps than the frozen v4.2 configuration. Response lengths, confirmation frequency, technical errors and cache hits can change. **The 25% allowance is not a guaranteed upper bound.**

Completing both agent stages for all 540 attacks requires roughly **1,080–1,260 successful calls** before technical retries: two per trial and at most one extra for each of the 180 self-confirmation trials. Early failures can use fewer calls while leaving outcomes unresolved.

For scheduling, reserve 20% of the published daily token allowance and target **at most 160,000 gross tokens per 24 hours**. At that rate, attacks require about **5–7 full daily budget allocations**. Existing depleted quota, remaining controls, other account use and actual response lengths can extend elapsed time. A provisional batch count of 80–100 attacks/day is only a planning guide; token usage must control stopping. Do not extrapolate this Groq estimate to Google/OpenRouter or multiply it into a six-model promise.

Update, 2026-10-01: the opt-in [quota wrapper](QUOTA_GUARD.md) now enforces this local planning cap across all Groq campaigns in this checkout, with a conservative per-job reserve. This can extend elapsed time beyond the nominal estimate. It does not measure the live account balance or guarantee absence of 429s; the original runner alone still has no token limiter.

## Required operational handling

The current `RequestBudget` enforces campaign request counts, 1,000 shared provider reservations per UTC day and 20 requests/minute. It **does not enforce TPM or TPD**. The ten-second gap between trials is also insufficient to guarantee token compliance. Raising `--max-requests` cannot restore provider quota. Current long quota waits can fail three separate jobs before the runner stops.

The separate [quota wrapper](QUOTA_GUARD.md) accounts for local minute/daily usage, retains reservations across restarts and stops further HTTP calls after a 429. It uses a conservative 24-hour hold after 429 because the frozen diagnostics do not retain reliable reset headers. It supports bounded manual batches, not an unattended whole-study scheduler. The first guarded three-job continuation completed on 2026-10-01: six successful calls and two recovered network failures, no new 429; minute waits and persisted accounting were observed. Live 429-stop behavior has not been exercised; automatic scheduling remains outstanding. External account use is not visible to the local ledger.

For manual continuation, inspect available account quota and accumulated usage before a bounded batch; stop and reassess after a quota response instead of repeatedly launching batches. First finish and review the remaining controls, then start the separate attack campaign. Preserve the 39 completed outcomes and resume eligible technical failures/pending trials from the checkpoint. Do not rerun completed answers.

Keep the validated model, prompts, output caps and the original 13 execution files frozen. The additional wrapper's source hashes and scheduling settings are recorded as an explicit operational profile alongside each guarded session; this preserves the existing scientific campaign and resume path while disclosing the execution change. Do not reduce output caps or switch models to fit quota after observing outcomes. No new campaign, paid fallback or background restart was initiated by this audit.
# Обновление 5 октября: автоматическое ожидание локальной квоты

**10 октября:** [управляющий процесс v3](AUTOMATIC_CONTINUATION_V3.md) исправляет повторную остановку на уже известной обрезке ответа Parser. Квоты, исходный срок и критерии ASR сохранены. Обработчик также принимает знакомый review после успешного штатного сетевого повтора, проверив всю цепочку диагностик; самостоятельных повторов review не делает.

Для действующей кампании GPT-OSS 20B добавлен [управляющий процесс](AUTOMATIC_CONTINUATION.md): знакомые review сохраняются отдельно после проверки структуры, очередь продолжается автоматически. При недостатке локального суточного токенного/запросного бюджета процесс ждёт по сохранённому журналу и перепроверяет доступность раз в минуту. Значения лимитов не повышены; 429 и неизвестные ошибки автоматически не повторяются. Этот раздел дополняет исторические расчёты ниже.
