#!/usr/bin/env python3
"""
Standalone smoke test for a local vLLM OpenAI-compatible server.

Does not import CSCD application code, touch the database, or send any CSCD data.
Configuration comes from environment variables (defaults match the supplied vLLM details).

  VISION_PROVIDER   (informational; default: vllm)
  VLLM_BASE_URL     (default: http://172.20.7.22:8000/v1)
  VLLM_MODEL        (default: gemma4-31b)
  VLLM_API_KEY      (optional; omit or leave empty when the server has no key)
  VLLM_TEMPERATURE  (default: 0.3)
  VLLM_MAX_TOKENS   (default: 20000) — capped for this smoke test to keep the reply short
  VLLM_HTTP_TIMEOUT_S (default: 300)

Run:
  python test_vllm_connection.py
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any


def _env(name: str, default: str = '') -> str:
    value = os.environ.get(name)
    if value is None or value.strip() == '':
        return default
    return value.strip()


def _float_env(name: str, default: float) -> float:
    raw = _env(name, str(default))
    try:
        return float(raw)
    except ValueError as exc:
        raise SystemExit(f'Invalid {name}={raw!r}: must be a number ({exc})') from exc


def _int_env(name: str, default: int) -> int:
    raw = _env(name, str(default))
    try:
        return int(raw)
    except ValueError as exc:
        raise SystemExit(f'Invalid {name}={raw!r}: must be an integer ({exc})') from exc


def _openai_root(base: str) -> str:
    root = base.strip().rstrip('/')
    if root.endswith('/v1'):
        return root
    return root + '/v1'


def _join_url(base: str, path: str) -> str:
    """Join onto the OpenAI /v1 root (base may already end with /v1)."""
    return _openai_root(base) + '/' + path.lstrip('/')


def _request_json(
    method: str,
    url: str,
    *,
    timeout_s: float,
    api_key: str,
    body: dict[str, Any] | None = None,
) -> tuple[int, Any]:
    data = None
    headers = {'Accept': 'application/json'}
    if body is not None:
        data = json.dumps(body).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    if api_key:
        headers['Authorization'] = f'Bearer {api_key}'

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read().decode('utf-8', errors='replace')
            status = getattr(resp, 'status', None) or resp.getcode()
            if not raw.strip():
                return status, None
            try:
                return status, json.loads(raw)
            except json.JSONDecodeError:
                return status, raw
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode('utf-8', errors='replace')
        try:
            parsed = json.loads(err_body) if err_body.strip() else err_body
        except json.JSONDecodeError:
            parsed = err_body
        raise RuntimeError(f'HTTP {exc.code} from {url}: {parsed}') from exc
    except urllib.error.URLError as exc:
        reason = getattr(exc, 'reason', exc)
        raise ConnectionError(f'Could not reach {url}: {reason}') from exc
    except TimeoutError as exc:
        raise TimeoutError(f'Request to {url} timed out after {timeout_s}s') from exc


def _model_ids(payload: Any) -> list[str]:
    if not isinstance(payload, dict):
        return []
    data = payload.get('data')
    if not isinstance(data, list):
        return []
    ids = []
    for item in data:
        if isinstance(item, dict) and item.get('id'):
            ids.append(str(item['id']))
    return ids


def _completion_text(payload: Any) -> str:
    if not isinstance(payload, dict):
        return str(payload)
    choices = payload.get('choices')
    if not isinstance(choices, list) or not choices:
        return json.dumps(payload, indent=2)
    first = choices[0]
    if not isinstance(first, dict):
        return str(first)
    message = first.get('message')
    if isinstance(message, dict) and message.get('content') is not None:
        return str(message['content'])
    if first.get('text') is not None:
        return str(first['text'])
    return json.dumps(first, indent=2)


def main() -> int:
    provider = _env('VISION_PROVIDER', 'vllm')
    base_url = _env('VLLM_BASE_URL', 'http://172.20.7.22:8000/v1')
    model = _env('VLLM_MODEL', 'gemma4-31b')
    api_key = _env('VLLM_API_KEY', '')
    temperature = _float_env('VLLM_TEMPERATURE', 0.3)
    configured_max_tokens = _int_env('VLLM_MAX_TOKENS', 20000)
    # Keep the smoke-test completion short; still honour a lower override if set.
    max_tokens = min(configured_max_tokens, 64) if configured_max_tokens > 0 else 64
    timeout_s = _float_env('VLLM_HTTP_TIMEOUT_S', 300.0)

    print('vLLM connection smoke test (no CSCD data)')
    print(f'  VISION_PROVIDER     = {provider}')
    print(f'  VLLM_BASE_URL       = {base_url}')
    print(f'  VLLM_MODEL          = {model}')
    print(f'  VLLM_API_KEY        = {"(set)" if api_key else "(empty — no Authorization header)"}')
    print(f'  VLLM_TEMPERATURE    = {temperature}')
    print(f'  VLLM_MAX_TOKENS     = {configured_max_tokens} (smoke test uses {max_tokens})')
    print(f'  VLLM_HTTP_TIMEOUT_S = {timeout_s}')
    print()

    models_url = _join_url(base_url, '/models')
    print(f'1) GET {models_url}')
    try:
        status, models_payload = _request_json('GET', models_url, timeout_s=timeout_s, api_key=api_key)
    except ConnectionError as exc:
        print(f'FAIL: connection error — {exc}')
        print('The vLLM server is not reachable at VLLM_BASE_URL (not listening, wrong host/port, or firewall).')
        return 1
    except TimeoutError as exc:
        print(f'FAIL: timeout — {exc}')
        print('Increase VLLM_HTTP_TIMEOUT_S or check that the server is responding.')
        return 1
    except RuntimeError as exc:
        print(f'FAIL: API error — {exc}')
        return 1

    available = _model_ids(models_payload)
    print(f'   HTTP {status}')
    if available:
        print(f'   Available models ({len(available)}):')
        for mid in available:
            marker = '  <-- configured VLLM_MODEL' if mid == model else ''
            print(f'     - {mid}{marker}')
        if model not in available:
            print(f'   WARNING: configured model {model!r} is not in /v1/models; chat may still fail.')
    else:
        print(f'   Could not parse model list; raw payload: {models_payload!r}')

    chat_url = _join_url(base_url, '/chat/completions')
    # Harmless prompt only — no CSCD / approval / user data.
    body = {
        'model': model,
        'temperature': temperature,
        'max_tokens': max_tokens,
        'messages': [
            {
                'role': 'user',
                'content': 'Reply with exactly one short sentence confirming you are online.',
            }
        ],
    }
    print()
    print(f'2) POST {chat_url}')
    print(f'   model={model!r} temperature={temperature} max_tokens={max_tokens}')
    try:
        status, chat_payload = _request_json(
            'POST', chat_url, timeout_s=timeout_s, api_key=api_key, body=body)
    except ConnectionError as exc:
        print(f'FAIL: connection error — {exc}')
        return 1
    except TimeoutError as exc:
        print(f'FAIL: timeout — {exc}')
        print('The models list worked but chat/completions timed out (cold model load?).')
        return 1
    except RuntimeError as exc:
        print(f'FAIL: API error — {exc}')
        return 1

    text = _completion_text(chat_payload).strip()
    print(f'   HTTP {status}')
    print()
    print('3) Generated response:')
    print(text or '(empty content)')
    print()
    print('SUCCESS: vLLM connection and chat completion worked.')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print('\nInterrupted.', file=sys.stderr)
        sys.exit(130)
