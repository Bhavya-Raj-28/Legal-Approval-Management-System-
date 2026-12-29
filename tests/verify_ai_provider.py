"""
Unit tests for server/ai_provider.py — request construction and response parsing.

Uses mocks only; does not start Flask, open the database, or contact a model server.
Does not send CSCD data.

Run:  python verify_ai_provider.py
"""
import _bootstrap  # noqa: F401
import json
import os
import unittest
from unittest.mock import patch

import ai_provider as ap


class TestAIProviderConfig(unittest.TestCase):
    def test_01_defaults_match_supplied_vllm_settings(self):
        with patch.dict(os.environ, {}, clear=True):
            # Clear only our keys so unrelated env does not leak into defaults.
            for key in (
                'VISION_PROVIDER', 'VLLM_BASE_URL', 'VLLM_MODEL', 'VLLM_API_KEY',
                'VLLM_TEMPERATURE', 'VLLM_MAX_TOKENS', 'VLLM_HTTP_TIMEOUT_S',
            ):
                os.environ.pop(key, None)
            cfg = ap.load_config_from_env()
        self.assertEqual(cfg.provider, 'vllm')
        self.assertEqual(cfg.base_url, 'http://172.20.7.22:8000/v1')
        self.assertEqual(cfg.model, 'gemma4-31b')
        self.assertEqual(cfg.api_key, '')
        self.assertEqual(cfg.temperature, 0.3)
        self.assertEqual(cfg.max_tokens, 20000)
        self.assertEqual(cfg.timeout_s, 300.0)
        self.assertEqual(cfg.chat_completions_url(), 'http://172.20.7.22:8000/v1/chat/completions')

    def test_02_env_overrides(self):
        env = {
            'VISION_PROVIDER': 'vllm',
            'VLLM_BASE_URL': 'http://10.0.0.5:9000/',
            'VLLM_MODEL': 'gemma4-31b',
            'VLLM_API_KEY': 'secret-test-key',
            'VLLM_TEMPERATURE': '0.1',
            'VLLM_MAX_TOKENS': '128',
            'VLLM_HTTP_TIMEOUT_S': '12',
        }
        with patch.dict(os.environ, env, clear=False):
            cfg = ap.load_config_from_env()
        self.assertEqual(cfg.base_url, 'http://10.0.0.5:9000/')
        self.assertEqual(cfg.api_key, 'secret-test-key')
        self.assertEqual(cfg.temperature, 0.1)
        self.assertEqual(cfg.max_tokens, 128)
        self.assertEqual(cfg.timeout_s, 12.0)
        self.assertEqual(cfg.chat_completions_url(), 'http://10.0.0.5:9000/v1/chat/completions')
        # Base URL that already includes /v1 must not double the path segment.
        with patch.dict(os.environ, {'VLLM_BASE_URL': 'http://172.20.7.22:8000/v1'}, clear=False):
            cfg2 = ap.load_config_from_env()
        self.assertEqual(cfg2.chat_completions_url(), 'http://172.20.7.22:8000/v1/chat/completions')
        self.assertEqual(cfg2.models_url(), 'http://172.20.7.22:8000/v1/models')


class TestRequestConstruction(unittest.TestCase):
    def test_01_build_chat_request_shape_and_auth_header(self):
        cfg = ap.AIProviderConfig(
            base_url='http://172.20.7.22:8000/v1',
            model='gemma4-31b',
            api_key='',
            temperature=0.3,
            max_tokens=20000,
            timeout_s=300,
        )
        provider = ap.VLLMChatProvider(cfg)
        messages = [{'role': 'user', 'content': 'Say hello only.'}]
        url, headers, body = provider.build_chat_request(messages)

        self.assertEqual(url, 'http://172.20.7.22:8000/v1/chat/completions')
        self.assertEqual(headers['Content-Type'], 'application/json')
        self.assertEqual(headers['Accept'], 'application/json')
        self.assertNotIn('Authorization', headers)
        self.assertEqual(body['model'], 'gemma4-31b')
        self.assertEqual(body['temperature'], 0.3)
        self.assertEqual(body['max_tokens'], 20000)
        self.assertEqual(body['messages'], messages)
        # No CSCD identifiers in the outbound body.
        serialized = json.dumps(body)
        self.assertNotIn('approval', serialized.lower())
        self.assertNotIn('cscd', serialized.lower())

        keyed = ap.VLLMChatProvider(ap.AIProviderConfig(api_key='tok-1'))
        _, hdr2, _ = keyed.build_chat_request(messages)
        self.assertEqual(hdr2['Authorization'], 'Bearer tok-1')

    def test_02_empty_messages_are_rejected(self):
        with self.assertRaises(ap.AIProviderConfigError):
            ap.build_chat_completions_body(
                model='gemma4-31b', messages=[], temperature=0.3, max_tokens=16)


class TestResponseParsing(unittest.TestCase):
    def test_01_openai_style_message_content(self):
        payload = {
            'id': 'chatcmpl-test',
            'choices': [
                {'index': 0, 'message': {'role': 'assistant', 'content': 'Online and ready.'}},
            ],
        }
        self.assertEqual(ap.parse_chat_completions_response(payload), 'Online and ready.')

    def test_02_text_fallback_and_errors(self):
        self.assertEqual(
            ap.parse_chat_completions_response({'choices': [{'text': 'legacy'}]}),
            'legacy',
        )
        with self.assertRaises(ap.AIProviderAPIError):
            ap.parse_chat_completions_response({'choices': []})
        with self.assertRaises(ap.AIProviderAPIError):
            ap.parse_chat_completions_response('not-json-object')


class TestChatUsesHttpMock(unittest.TestCase):
    def test_01_chat_posts_constructed_body_and_returns_parsed_text(self):
        cfg = ap.AIProviderConfig(
            base_url='http://172.20.7.22:8000/v1',
            model='gemma4-31b',
            temperature=0.3,
            max_tokens=64,
            timeout_s=5,
        )
        provider = ap.VLLMChatProvider(cfg)
        messages = [{'role': 'user', 'content': 'Ping'}]
        expected_url, expected_headers, expected_body = provider.build_chat_request(messages)

        def fake_http(method, url, *, headers, body, timeout_s):
            self.assertEqual(method, 'POST')
            self.assertEqual(url, expected_url)
            self.assertEqual(headers, expected_headers)
            self.assertEqual(body, expected_body)
            self.assertEqual(timeout_s, 5)
            return 200, {
                'choices': [{'message': {'role': 'assistant', 'content': 'pong'}}],
            }

        with patch.object(ap, '_http_json', side_effect=fake_http):
            text = provider.chat(messages)
        self.assertEqual(text, 'pong')

    def test_02_http_errors_surface_clearly(self):
        provider = ap.VLLMChatProvider(ap.AIProviderConfig(timeout_s=1))
        messages = [{'role': 'user', 'content': 'x'}]

        with patch.object(ap, '_http_json', side_effect=ap.AIProviderConnectionError('down')):
            with self.assertRaises(ap.AIProviderConnectionError):
                provider.chat(messages)

        with patch.object(ap, '_http_json', side_effect=ap.AIProviderTimeoutError('slow')):
            with self.assertRaises(ap.AIProviderTimeoutError):
                provider.chat(messages)

        with patch.object(
            ap, '_http_json',
            side_effect=ap.AIProviderAPIError('bad', status_code=500, payload={'error': 'x'}),
        ):
            with self.assertRaises(ap.AIProviderAPIError) as ctx:
                provider.chat(messages)
            self.assertEqual(ctx.exception.status_code, 500)


if __name__ == '__main__':
    unittest.main()
