import json

import httpx
import pytest

from qa_agent.errors import ConfigError, ContractError, LlmError
from qa_agent.llm.client import OpenRouterClient, parse_action


def test_parses_fenced_json() -> None:
    raw = """```json
{"action":"stop","path":null,"content":null,"diff":null,"rationale":"Ambiente sem dependência."}
```"""
    action = parse_action(raw)
    assert action.action == "stop"
    assert action.path == ""


def test_rejects_unknown_action() -> None:
    with pytest.raises(ContractError):
        parse_action('{"action":"run_shell","path":"x","rationale":"não"}')


def test_write_test_cannot_carry_a_diff() -> None:
    payload = {
        "action": "write_test",
        "path": "test_sample.py",
        "content": "def test_ok():\n    assert True\n",
        "diff": "--- a/x\n",
        "rationale": "Plano.",
    }
    with pytest.raises(ContractError):
        parse_action(json.dumps(payload))


def test_missing_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(ConfigError):
        OpenRouterClient.from_env("anthropic/claude-sonnet-5.5", "system")


def test_error_body_redacts_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_post(url, headers, json, timeout):  # noqa: A002
        del url, headers, json, timeout

        class Response:
            status_code = 401
            text = "invalid super-secret"

            def json(self) -> dict[str, str]:
                return {"error": "nope"}

        return Response()

    monkeypatch.setattr(httpx, "post", fake_post)
    client = OpenRouterClient("super-secret", "anthropic/claude-sonnet-5.5", "system")
    with pytest.raises(LlmError) as caught:
        client.complete("oi")
    assert "super-secret" not in str(caught.value)
    assert "[redacted]" in str(caught.value)


def test_retries_without_json_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, object]] = []

    def fake_post(url, headers, json, timeout):  # noqa: A002
        del url, headers, timeout
        calls.append(json)

        class Response:
            status_code = 400 if len(calls) == 1 else 200
            text = ""

            def json(self) -> dict[str, object]:
                return {
                    "choices": [
                        {
                            "message": {
                                "content": [
                                    {
                                        "type": "text",
                                        "text": json_dumps_action(),
                                    }
                                ]
                            }
                        }
                    ]
                }

        return Response()

    monkeypatch.setattr(httpx, "post", fake_post)
    client = OpenRouterClient("test-key", "anthropic/claude-sonnet-5.5", "system")
    action = client.complete("escreva o teste")
    assert action.action == "write_test"
    assert "response_format" in calls[0]
    assert "response_format" not in calls[1]
    assert headers_were_not_logged(calls)


def json_dumps_action() -> str:
    return (
        '{"action":"write_test","path":"test_sample.py",'
        '"content":"def test_ok():\\n    assert True\\n","diff":null,"rationale":"Cobre o caso."}'
    )


def headers_were_not_logged(calls: list[dict[str, object]]) -> bool:
    return all("Authorization" not in call for call in calls)
