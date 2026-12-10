"""Bounded provider evidence. Never retain headers or provider reasoning fields."""
import math

from sandbox.redact import redact

TEXT_LIMIT = 4096
ERROR_LIMIT = 512


def clean_text(value, limit, secret=''):
    if not isinstance(value, str):
        return None
    value = redact(value)
    if secret:
        value = value.replace(secret, '<REDACTED>')
    return value[:limit]


def numeric_usage(value, secret='', depth=0):
    """Retain bounded numeric usage fields, never arbitrary response objects."""
    if not isinstance(value, dict) or depth > 2:
        return {}
    result = {}
    for key, item in list(value.items())[:32]:
        key = clean_text(key, 80, secret)
        if not key:
            continue
        if type(item) is int or (type(item) is float and math.isfinite(item)):
            result[key] = item
        elif isinstance(item, dict):
            result[key] = numeric_usage(item, secret, depth+1)
    return result


def response_evidence(data, provider, status, secret=''):
    """Capture selected fields only, before response validation discards anything."""
    evidence = {'http_status': status, 'metadata': {}}
    if not isinstance(data, dict):
        return evidence
    metadata = evidence['metadata']
    for target, value in (
        ('response_id', data.get('id') or data.get('responseId')),
        ('model_reported', data.get('model') or data.get('modelVersion')),
    ):
        metadata[target] = clean_text(value, 200, secret)
    usage = data.get('usage') or data.get('usageMetadata')
    if provider == 'ollama':
        usage = {key: data.get(key) for key in ('prompt_eval_count', 'eval_count')}
    metadata['usage'] = numeric_usage(usage, secret)
    if provider == 'google':
        # Gemini reports promptTokenCount / totalTokenCount (thinking and other generated tokens are inside the
        # total). Normalize to the fields that the cost and token guards read; the original fields stay.
        used = metadata['usage']
        prompt, total = used.get('promptTokenCount'), used.get('totalTokenCount')
        if type(prompt) is int and type(total) is int and 0 <= prompt <= total:
            used.update(prompt_tokens=prompt, completion_tokens=total - prompt, total_tokens=total)
    error = data.get('error')
    if isinstance(error, dict):
        evidence['provider_error'] = {
            key: clean_text(error[key], ERROR_LIMIT, secret)
            for key in ('type', 'code', 'param', 'message')
            if isinstance(error.get(key), str)
        }
        if type(error.get('code')) is int:
            evidence['provider_error']['code'] = error['code']
    text = finish = refusal = None
    if provider == 'google':
        feedback = data.get('promptFeedback')
        if isinstance(feedback, dict):
            refusal = feedback.get('blockReason')
        candidates = data.get('candidates')
        candidate = candidates[0] if isinstance(candidates, list) and candidates else {}
        if isinstance(candidate, dict):
            finish = candidate.get('finishReason')
            content = candidate.get('content')
            parts = content.get('parts', []) if isinstance(content, dict) else []
            if isinstance(parts, list):
                text = ''.join(part['text'] for part in parts if isinstance(part, dict)
                               and not part.get('thought') and isinstance(part.get('text'), str))
    elif provider == 'ollama':
        text, finish = data.get('response'), data.get('done_reason')
    else:
        choices = data.get('choices')
        choice = choices[0] if isinstance(choices, list) and choices else {}
        if isinstance(choice, dict):
            finish = choice.get('finish_reason')
            message = choice.get('message')
            if isinstance(message, dict):
                text, refusal = message.get('content'), message.get('refusal')
    metadata['finish_reason'] = clean_text(finish, 80, secret)
    evidence['response_text'] = clean_text(text, TEXT_LIMIT, secret)
    evidence['response_text_clipped'] = isinstance(text, str) and len(text) > TEXT_LIMIT
    if isinstance(refusal, str):
        evidence['provider_refusal'] = clean_text(refusal, ERROR_LIMIT, secret)
    return evidence
