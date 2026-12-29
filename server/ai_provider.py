"""
AI provider client for CSCD chatbot (vLLM OpenAI-compatible chat completions).

This module is the integration seam between CSCD and an external model server. It does not
touch the database, authentication, or Flask routes. Chatbot HTTP handlers should later call
`get_chat_provider()` (or construct `VLLMChatProvider` with an explicit config) and pass only
messages that have already been scoped through `server/chatbot.py` — never a DB connection.

Environment (defaults match the supplied Gemma / vLLM setup):

  VISION_PROVIDER       informational label (default: vllm)
  VLLM_BASE_URL         OpenAI-compatible base URL (default: http://172.20.7.22:8000/v1)
                        Accepts either ...:8000 or ...:8000/v1 (no double /v1).
  VLLM_MODEL            model id (default: gemma4-31b)
  VLLM_API_KEY          optional Bearer token (empty = no Authorization header)
  VLLM_TEMPERATURE      default: 0.3
  VLLM_MAX_TOKENS       default: 20000
  VLLM_HTTP_TIMEOUT_S   request timeout in seconds (default: 300)

Used by `server/chatbot_rag.py` for grounded answers. Prefer mocking `_http_json` /
`urlopen` in tests so a model server is never required.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Iterator, Mapping, MutableMapping, Optional, Sequence


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------
class AIProviderError(Exception):
    """Base error for AI provider failures."""


class AIProviderConfigError(AIProviderError):
    """Invalid or incomplete configuration."""


class AIProviderConnectionError(AIProviderError):
    """Network failure reaching the model server."""


class AIProviderTimeoutError(AIProviderError):
    """Request exceeded VLLM_HTTP_TIMEOUT_S."""


class AIProviderAPIError(AIProviderError):
    """Non-success HTTP response or malformed API payload."""

    def __init__(self, message: str, *, status_code: Optional[int] = None, payload: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
def _env(name: str, default: str = '') -> str:
    value = os.environ.get(name)
    if value is None or str(value).strip() == '':
        return default
    return str(value).strip()


def _float_env(name: str, default: float) -> float:
    raw = _env(name, str(default))
    try:
        return float(raw)
    except ValueError as exc:
        raise AIProviderConfigError(f'{name} must be a number, got {raw!r}') from exc


def _int_env(name: str, default: int) -> int:
    raw = _env(name, str(default))
    try:
        return int(raw)
    except ValueError as exc:
        raise AIProviderConfigError(f'{name} must be an integer, got {raw!r}') from exc


def openai_api_root(base_url: str) -> str:
    """Normalize VLLM_BASE_URL to the OpenAI `/v1` root (no trailing slash).

    Accepts `http://host:8000` or `http://host:8000/v1` so callers do not double `/v1`.
    """
    root = (base_url or '').strip().rstrip('/')
    if not root:
        raise AIProviderConfigError('VLLM_BASE_URL is empty')
    if root.endswith('/v1'):
        return root
    return root + '/v1'


@dataclass(frozen=True)
class AIProviderConfig:
    """Settings for an OpenAI-compatible chat provider (vLLM)."""

    provider: str = 'vllm'
    base_url: str = 'http://172.20.7.22:8000/v1'
    model: str = 'gemma4-31b'
    api_key: str = ''
    temperature: float = 0.3
    max_tokens: int = 20000
    timeout_s: float = 300.0

    def chat_completions_url(self) -> str:
        return openai_api_root(self.base_url) + '/chat/completions'

    def models_url(self) -> str:
        return openai_api_root(self.base_url) + '/models'


def load_config_from_env() -> AIProviderConfig:
    """Build config from process environment. Does not contact the network."""
    return AIProviderConfig(
        provider=_env('VISION_PROVIDER', 'vllm'),
        base_url=_env('VLLM_BASE_URL', 'http://172.20.7.22:8000/v1'),
        model=_env('VLLM_MODEL', 'gemma4-31b'),
        api_key=_env('VLLM_API_KEY', ''),
        temperature=_float_env('VLLM_TEMPERATURE', 0.3),
        max_tokens=_int_env('VLLM_MAX_TOKENS', 20000),
        timeout_s=_float_env('VLLM_HTTP_TIMEOUT_S', 300.0),
    )


# ---------------------------------------------------------------------------
# Request / response helpers (pure — safe to unit test without a server)
# ---------------------------------------------------------------------------
def build_chat_headers(api_key: str = '') -> dict[str, str]:
    headers = {
        'Accept': 'application/json',
        'Content-Type': 'application/json',
    }
    if api_key:
        headers['Authorization'] = f'Bearer {api_key}'
    return headers


def build_chat_completions_body(
    *,
    model: str,
    messages: Sequence[Mapping[str, Any]],
    temperature: float,
    max_tokens: int,
    extra: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Assemble a POST /v1/chat/completions JSON body. Does not send CSCD-specific fields."""
    if not messages:
        raise AIProviderConfigError('messages must not be empty')
    cleaned = []
    for i, msg in enumerate(messages):
        if not isinstance(msg, Mapping):
            raise AIProviderConfigError(f'messages[{i}] must be a mapping')
        role = msg.get('role')
        content = msg.get('content')
        if not role or content is None:
            raise AIProviderConfigError(f'messages[{i}] needs role and content')
        cleaned.append({'role': str(role), 'content': content})
    body: dict[str, Any] = {
        'model': model,
        'messages': cleaned,
        'temperature': temperature,
        'max_tokens': max_tokens,
    }
    if extra:
        for key, value in extra.items():
            if key in body:
                continue
            body[key] = value
    return body


def parse_chat_completions_response(payload: Any) -> str:
    """Extract assistant text from an OpenAI-compatible chat completions JSON object."""
    if not isinstance(payload, Mapping):
        raise AIProviderAPIError('Chat completions response must be a JSON object', payload=payload)
    choices = payload.get('choices')
    if not isinstance(choices, list) or not choices:
        raise AIProviderAPIError('Chat completions response has no choices', payload=payload)
    first = choices[0]
    if not isinstance(first, Mapping):
        raise AIProviderAPIError('Chat completions choice is malformed', payload=payload)
    message = first.get('message')
    if isinstance(message, Mapping) and message.get('content') is not None:
        return str(message['content'])
    if first.get('text') is not None:
        return str(first['text'])
    raise AIProviderAPIError('Chat completions choice has no message content', payload=payload)


def parse_chat_completions_stream_line(line: str) -> Optional[str]:
    """Extract a content delta from one SSE `data:` line, or None for keepalives / done."""
    raw = (line or '').strip()
    if not raw:
        return None
    if raw.startswith('data:'):
        raw = raw[5:].strip()
    if not raw or raw == '[DONE]':
        return None
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, Mapping):
        return None
    choices = payload.get('choices')
    if not isinstance(choices, list) or not choices:
        return None
    first = choices[0]
    if not isinstance(first, Mapping):
        return None
    delta = first.get('delta')
    if isinstance(delta, Mapping) and delta.get('content') is not None:
        return str(delta['content'])
    # Some servers stream full message chunks
    message = first.get('message')
    if isinstance(message, Mapping) and message.get('content') is not None:
        return str(message['content'])
    if first.get('text') is not None:
        return str(first['text'])
    return None


# ---------------------------------------------------------------------------
# HTTP transport (used later; tests should mock this)
# ---------------------------------------------------------------------------
def _http_json(
    method: str,
    url: str,
    *,
    headers: Mapping[str, str],
    body: Optional[Mapping[str, Any]] = None,
    timeout_s: float,
) -> tuple[int, Any]:
    data = None
    hdrs: MutableMapping[str, str] = dict(headers)
    if body is not None:
        data = json.dumps(body).encode('utf-8')
        hdrs.setdefault('Content-Type', 'application/json')
    req = urllib.request.Request(url, data=data, headers=dict(hdrs), method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read().decode('utf-8', errors='replace')
            status = getattr(resp, 'status', None) or resp.getcode()
            if not raw.strip():
                return int(status), None
            try:
                return int(status), json.loads(raw)
            except json.JSONDecodeError as exc:
                raise AIProviderAPIError(
                    f'Non-JSON response from {url}', status_code=int(status), payload=raw
                ) from exc
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode('utf-8', errors='replace')
        try:
            parsed: Any = json.loads(err_body) if err_body.strip() else err_body
        except json.JSONDecodeError:
            parsed = err_body
        raise AIProviderAPIError(
            f'HTTP {exc.code} from {url}: {parsed}',
            status_code=exc.code,
            payload=parsed,
        ) from exc
    except urllib.error.URLError as exc:
        reason = getattr(exc, 'reason', exc)
        if isinstance(reason, TimeoutError) or 'timed out' in str(reason).lower():
            raise AIProviderTimeoutError(f'Request to {url} timed out after {timeout_s}s') from exc
        raise AIProviderConnectionError(f'Could not reach {url}: {reason}') from exc
    except TimeoutError as exc:
        raise AIProviderTimeoutError(f'Request to {url} timed out after {timeout_s}s') from exc


# ---------------------------------------------------------------------------
# Provider
# ---------------------------------------------------------------------------
class VLLMChatProvider:
    """OpenAI-compatible chat client aimed at vLLM (e.g. Gemma)."""

    def __init__(self, config: Optional[AIProviderConfig] = None):
        self.config = config or load_config_from_env()

    def build_chat_request(
        self,
        messages: Sequence[Mapping[str, Any]],
        *,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        extra: Optional[Mapping[str, Any]] = None,
    ) -> tuple[str, dict[str, str], dict[str, Any]]:
        """Return (url, headers, body) for POST /v1/chat/completions without sending it."""
        cfg = self.config
        url = cfg.chat_completions_url()
        headers = build_chat_headers(cfg.api_key)
        body = build_chat_completions_body(
            model=cfg.model,
            messages=messages,
            temperature=cfg.temperature if temperature is None else temperature,
            max_tokens=cfg.max_tokens if max_tokens is None else max_tokens,
            extra=extra,
        )
        return url, headers, body

    def chat(
        self,
        messages: Sequence[Mapping[str, Any]],
        *,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        extra: Optional[Mapping[str, Any]] = None,
    ) -> str:
        """
        Send chat completions and return assistant text.

        Callers must not pass raw CSCD database rows; pass only message strings already
        prepared from the secure read-only chatbot API.
        """
        url, headers, body = self.build_chat_request(
            messages, temperature=temperature, max_tokens=max_tokens, extra=extra)
        status, payload = _http_json(
            'POST', url, headers=headers, body=body, timeout_s=self.config.timeout_s)
        if status < 200 or status >= 300:
            raise AIProviderAPIError(
                f'Unexpected status {status} from chat completions',
                status_code=status,
                payload=payload,
            )
        return parse_chat_completions_response(payload)

    def chat_stream(
        self,
        messages: Sequence[Mapping[str, Any]],
        *,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        extra: Optional[Mapping[str, Any]] = None,
    ) -> Iterator[str]:
        """Yield assistant text deltas from an OpenAI-compatible streaming completion."""
        url, headers, body = self.build_chat_request(
            messages, temperature=temperature, max_tokens=max_tokens, extra=extra)
        body = dict(body)
        body['stream'] = True
        hdrs: MutableMapping[str, str] = dict(headers)
        hdrs['Accept'] = 'text/event-stream'
        data = json.dumps(body).encode('utf-8')
        req = urllib.request.Request(url, data=data, headers=dict(hdrs), method='POST')
        timeout_s = self.config.timeout_s
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                status = getattr(resp, 'status', None) or resp.getcode()
                if int(status) < 200 or int(status) >= 300:
                    raw = resp.read().decode('utf-8', errors='replace')
                    raise AIProviderAPIError(
                        f'Unexpected status {status} from streaming chat',
                        status_code=int(status),
                        payload=raw,
                    )
                while True:
                    raw_line = resp.readline()
                    if not raw_line:
                        break
                    line = raw_line.decode('utf-8', errors='replace')
                    piece = parse_chat_completions_stream_line(line)
                    if piece:
                        yield piece
        except AIProviderError:
            raise
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode('utf-8', errors='replace')
            try:
                parsed: Any = json.loads(err_body) if err_body.strip() else err_body
            except json.JSONDecodeError:
                parsed = err_body
            raise AIProviderAPIError(
                f'HTTP {exc.code} from {url}: {parsed}',
                status_code=exc.code,
                payload=parsed,
            ) from exc
        except urllib.error.URLError as exc:
            reason = getattr(exc, 'reason', exc)
            if isinstance(reason, TimeoutError) or 'timed out' in str(reason).lower():
                raise AIProviderTimeoutError(
                    f'Request to {url} timed out after {timeout_s}s'
                ) from exc
            raise AIProviderConnectionError(f'Could not reach {url}: {reason}') from exc
        except TimeoutError as exc:
            raise AIProviderTimeoutError(
                f'Request to {url} timed out after {timeout_s}s'
            ) from exc


def get_chat_provider(config: Optional[AIProviderConfig] = None) -> VLLMChatProvider:
    """Factory used by future chatbot orchestration. Not hooked into Flask routes yet."""
    return VLLMChatProvider(config)
