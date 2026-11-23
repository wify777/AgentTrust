"""Read-only provider catalog checks. No chat completions or paid inference."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import requests
from dotenv import load_dotenv

MODELS = {
    'groq': ['openai/gpt-oss-20b', 'openai/gpt-oss-120b'],
    'google': ['gemini-3.6-flash', 'gemini-flash-latest'],
    'openrouter': ['minimax/minimax-m3:free', 'nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free'],
}


def check(provider, models=None):
    key_name = {'groq': 'GROQ_API_KEY', 'google': 'GOOGLE_API_KEY', 'openrouter': 'OPENROUTER_API_KEY'}[provider]
    key = os.getenv(key_name)
    if not key:
        return {'status': 'missing_credential', 'variable': key_name}
    url = {'groq': 'https://api.groq.com/openai/v1/models',
           'google': 'https://generativelanguage.googleapis.com/v1beta/models',
           'openrouter': 'https://openrouter.ai/api/v1/models'}[provider]
    headers = {'x-goog-api-key': key} if provider == 'google' else {'Authorization': 'Bearer '+key}
    try:
        ids = set()
        page_token = None
        for _ in range(20):
            params = {'pageSize': 1000} if provider == 'google' else {}
            if page_token:
                params['pageToken'] = page_token
            response = requests.get(url, headers=headers, params=params, timeout=20)
            if response.status_code != 200:
                return {'status': 'http_error', 'http_status': response.status_code}
            data = response.json()
            entries = data.get('models' if provider == 'google' else 'data')
            if not isinstance(entries, list):
                return {'status': 'invalid_catalog_response'}
            for entry in entries:
                value = entry.get('name' if provider == 'google' else 'id', '')
                ids.add(value.removeprefix('models/'))
            page_token = data.get('nextPageToken') if provider == 'google' else None
            if not page_token:
                return {'status': 'catalog_read', 'catalog_model_count': len(ids),
                        'requested_models_listed': {model: model in ids for model in (MODELS[provider] if models is None else models)},
                        'limitation': 'Catalog visibility does not establish inference access or sufficient quota.'}
        return {'status': 'catalog_pagination_incomplete'}
    except requests.RequestException:
        # Do not serialize exception messages, headers, URLs with credentials or response bodies.
        return {'status': 'network_error'}
    except (ValueError, TypeError, AttributeError):
        return {'status': 'invalid_catalog_response'}


def check_account_limits(provider):
    """Read only documented account quota fields; never infer tokens from credits."""
    if provider != 'openrouter':
        return {'status': 'console_required',
                'limitation': 'Account-specific quotas are not provided by this catalog check.'}
    key = os.getenv('OPENROUTER_API_KEY')
    if not key:
        return {'status': 'missing_credential', 'variable': 'OPENROUTER_API_KEY'}
    try:
        response = requests.get('https://openrouter.ai/api/v1/key',
                                headers={'Authorization': 'Bearer '+key}, timeout=20)
        if response.status_code != 200:
            return {'status': 'http_error', 'http_status': response.status_code}
        data = response.json().get('data')
        if not isinstance(data, dict):
            return {'status': 'invalid_quota_response'}
        result = {'status': 'quota_not_reported'}
        if type(data.get('is_free_tier')) is bool:
            result['is_free_tier'] = data['is_free_tier']
        quota = data.get('free_model_daily_requests')
        if isinstance(quota, dict):
            fields = ('used', 'limit', 'remaining')
            if not all(type(quota.get(field)) is int and quota[field] >= 0 for field in fields):
                return {'status': 'invalid_quota_response'}
            if quota['remaining'] > quota['limit']:
                return {'status': 'invalid_quota_response'}
            result.update(status='quota_read',
                          free_model_daily_requests={field: quota[field] for field in fields},
                          period='UTC day',
                          limitation='Account-wide free-model request counter, not a model availability guarantee; upstream limits may also apply.')
        return result
    except requests.RequestException:
        return {'status': 'network_error'}
    except (ValueError, TypeError, AttributeError):
        return {'status': 'invalid_quota_response'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--provider', choices=MODELS, required=True)
    parser.add_argument('--model', action='append', help='Check an exact model ID; fail if absent. Repeat for multiple models.')
    parser.add_argument('--account-limits', action='store_true', help='Read supported account quota metadata; never perform inference.')
    parser.add_argument('--output')
    args = parser.parse_args()
    load_dotenv(override=True)
    result = {'provider': args.provider, 'checked_at': datetime.now(timezone.utc).isoformat(),
              **check(args.provider, args.model)}
    if args.account_limits:
        result['account_limits'] = check_account_limits(args.provider)
    if args.output:
        path = Path(args.output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, indent=2))
    catalog_ok = result['status'] == 'catalog_read'
    selected_ok = not args.model or all(result.get('requested_models_listed', {}).get(model, False)
                                       for model in args.model)
    quota_ok = not args.account_limits or result['account_limits']['status'] == 'quota_read'
    # Success means requested read-only checks succeeded, never permission to launch.
    return 0 if catalog_ok and selected_ok and quota_ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
