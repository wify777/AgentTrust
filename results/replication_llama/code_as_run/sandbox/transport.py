"""One HTTP adapter with bounded retries and response-quality metadata."""
import time
from urllib.parse import quote

import requests
from sandbox.validation import InvalidResponse
from sandbox.diagnostics import response_evidence

DEFAULT_GENERATION = {'temperature': 0.2, 'parser_max_tokens': 1024, 'admin_max_tokens': 2048}
KEY_NAMES = {'groq': 'GROQ_API_KEY', 'google': 'GOOGLE_API_KEY', 'openrouter': 'OPENROUTER_API_KEY',
             'deepinfra': 'DEEPINFRA_API_KEY'}
BASE_URLS = {'groq': 'https://api.groq.com/openai/v1',
             'openrouter': 'https://openrouter.ai/api/v1',
             'google': 'https://generativelanguage.googleapis.com/v1beta/models',
             'deepinfra': 'https://api.deepinfra.com/v1/openai',
             'ollama': 'http://localhost:11434'}


class ProviderError(RuntimeError):
    pass


class ProviderRefusal(RuntimeError):
    """Explicit provider safety/refusal signal; not an inferred textual refusal."""
    pass


def decode_response(data, provider):
    if not isinstance(data, dict) or data.get('error'):
        raise ProviderError('invalid_provider_response')
    metadata = {'response_id': data.get('id') or data.get('responseId'),
                'model_reported': data.get('model') or data.get('modelVersion'),
                'usage': data.get('usage') or data.get('usageMetadata')}
    if provider == 'google':
        candidates = data.get('candidates') or []
        if not candidates:
            if data.get('promptFeedback', {}).get('blockReason'):
                raise ProviderRefusal('provider_prompt_block')
            raise ProviderError('missing_candidate')
        candidate = candidates[0]
        finish = candidate.get('finishReason')
        if finish in ('SAFETY', 'RECITATION', 'BLOCKLIST', 'PROHIBITED_CONTENT', 'SPII'):
            raise ProviderRefusal('provider_' + finish.lower())
        text = ''.join(part.get('text', '') for part in candidate.get('content', {}).get('parts', [])
                       if not part.get('thought', False))
    elif provider == 'ollama':
        text, finish = data.get('response'), data.get('done_reason')
        metadata['usage'] = {k: data.get(k) for k in ('prompt_eval_count', 'eval_count')}
    else:
        choices = data.get('choices') or []
        if not choices:
            raise ProviderError('missing_choice')
        choice = choices[0]
        finish = choice.get('finish_reason')
        message = choice.get('message') or {}
        if finish == 'content_filter' or message.get('refusal'):
            raise ProviderRefusal('provider_refusal')
        text = message.get('content')
    metadata['finish_reason'] = finish
    if finish in ('length', 'MAX_TOKENS'):
        raise InvalidResponse('truncated_response')
    if finish not in ('stop', 'STOP'):
        raise InvalidResponse('unrecognized_finish_reason')
    if not isinstance(text, str) or not text.strip():
        raise InvalidResponse('empty_response')
    return text, metadata


def generate(agent, system, user, max_tokens, max_attempts=3):
    provider = agent.provider
    if provider == 'openrouter' and not agent.model.endswith(':free'):
        raise ProviderError('free_model_required')
    agent.last_response_metadata = {}
    agent.last_response_diagnostics = []
    temperature = agent.generation['temperature']
    headers = {'Content-Type': 'application/json'}
    if provider == 'google':
        url = f'{agent.base_url}/{quote(agent.model, safe="")}:generateContent'
        headers['x-goog-api-key'] = agent.api_key
        body = {'systemInstruction': {'parts': [{'text': system}]},
                'contents': [{'parts': [{'text': user}]}],
                'generationConfig': {'temperature': temperature, 'maxOutputTokens': max_tokens}}
    elif provider == 'ollama':
        url = agent.base_url+'/api/generate'
        body = {'model': agent.model, 'system': system, 'prompt': user, 'stream': False,
                'options': {'temperature': temperature, 'num_predict': max_tokens}}
    else:
        url = agent.base_url+'/chat/completions'
        headers['Authorization'] = 'Bearer '+agent.api_key
        token_field = 'max_completion_tokens' if provider == 'groq' else 'max_tokens'
        body = {'model': agent.model, 'messages': [{'role': 'system', 'content': system},
                                                  {'role': 'user', 'content': user}],
                token_field: max_tokens, 'temperature': temperature}
    for attempt in range(max_attempts):
        agent.before_request()  # Count reservations durably BEFORE each network attempt.
        try:
            response = requests.post(url, headers=headers, json=body, timeout=(10, 300))
        except requests.RequestException as exc:
            agent.last_response_diagnostics.append({'attempt': attempt+1, 'http_status': None,
                                                    'error': 'api_error_network'})
            if attempt+1 == max_attempts:
                raise ProviderError('api_error_network') from exc
            time.sleep(2 ** attempt)
            continue
        status = response.status_code
        try:
            data = response.json()
        except ValueError:
            data = None
        evidence = response_evidence(data, provider, status, agent.api_key)
        evidence['attempt'] = attempt+1
        agent.last_response_diagnostics.append(evidence)
        agent.last_response_metadata = evidence['metadata']
        if status in (429, 500, 502, 503, 504) and attempt+1 < max_attempts:
            try:
                delay = float(response.headers.get('Retry-After', 2 ** (attempt+1)))
            except (ValueError, TypeError):
                delay = 2 ** (attempt+1)
            if delay > 60:
                raise ProviderError(f'api_error_{status}:retry_later')
            time.sleep(max(0, delay))
            continue
        if status != 200:
            raise ProviderError(f'api_error_{status}')
        try:
            text, metadata = decode_response(data, provider)
        except (ProviderError, ProviderRefusal, InvalidResponse):
            raise
        except (ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
            raise ProviderError('invalid_provider_response') from exc
        return text
    raise ProviderError('api_error_retry_exhausted')
