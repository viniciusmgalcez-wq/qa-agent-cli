"""Cliente OpenRouter. A resposta vira um AgentAction já validado."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from qa_agent.errors import ConfigError, ContractError, LlmError
from qa_agent.safety import MAX_DIFF_CHARS, MAX_RATIONALE_CHARS, MAX_TEST_CHARS

DEFAULT_MODEL = "openrouter/free"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
_ACTIONS = {"write_test", "patch_code", "patch_test", "stop"}
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


@dataclass(frozen=True)
class AgentAction:
    action: str
    path: str
    content: str | None
    diff: str | None
    rationale: str


class Llm(Protocol):
    def complete(self, user_message: str) -> AgentAction:
        """Uma etapa do loop. O system prompt fica dentro do cliente."""


class OpenRouterClient:
    def __init__(self, api_key: str, model: str, system_prompt: str) -> None:
        if not api_key.strip():
            raise ConfigError("OPENROUTER_API_KEY vazia")
        self._api_key = api_key.strip()
        self._model = model
        self._system_prompt = system_prompt

    @classmethod
    def from_env(cls, model: str | None, system_prompt: str) -> OpenRouterClient:
        api_key = os.environ.get("OPENROUTER_API_KEY", "")
        if not api_key.strip():
            raise ConfigError("defina OPENROUTER_API_KEY no ambiente ou num .env local")
        chosen = model or os.environ.get("QA_AGENT_MODEL") or DEFAULT_MODEL
        return cls(api_key=api_key, model=chosen, system_prompt=system_prompt)

    def complete(self, user_message: str) -> AgentAction:
        message = self._post(user_message, json_mode=True)
        if message is None:
            message = self._post(user_message, json_mode=False)
        if message is None:
            raise LlmError("OpenRouter não devolveu texto")
        return parse_action(message, self._api_key)

    def _post(self, user_message: str, *, json_mode: bool) -> str | None:
        payload: dict[str, Any] = {
            "model": self._model,
            "temperature": 0,
            "max_tokens": 8192,
            "messages": [
                {"role": "system", "content": self._system_prompt},
                {"role": "user", "content": user_message},
            ],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        try:
            response = httpx.post(
                OPENROUTER_URL,
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                    "X-Title": "qa-agent-cli",
                },
                json=payload,
                timeout=120,
            )
        except httpx.HTTPError as exc:
            raise LlmError("falha de rede ao chamar o OpenRouter") from exc
        if response.status_code == 400 and json_mode:
            return None
        if response.status_code >= 400:
            raise LlmError(
                f"OpenRouter respondeu {response.status_code}: "
                f"{_redact(response.text[:400], self._api_key)}"
            )
        try:
            body = response.json()
        except json.JSONDecodeError as exc:
            raise LlmError("OpenRouter devolveu um corpo que não é JSON") from exc
        if "error" in body and "choices" not in body:
            raise LlmError("OpenRouter recusou a chamada")
        try:
            message = body["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LlmError("resposta do OpenRouter sem choices") from exc
        return _message_text(message)


def parse_action(raw: str, secret: str = "") -> AgentAction:
    data = _load_object(raw, secret)
    action = data.get("action")
    if action not in _ACTIONS:
        raise ContractError("action fora do contrato")
    path = data.get("path") or ""
    content = data.get("content")
    diff = data.get("diff")
    rationale = data.get("rationale")
    if not isinstance(path, str) or not isinstance(rationale, str):
        raise ContractError("path e rationale precisam ser texto")
    rationale = rationale.strip()
    if not rationale or len(rationale) > MAX_RATIONALE_CHARS:
        raise ContractError("rationale precisa ter de 1 a 400 caracteres")
    if content is not None and not isinstance(content, str):
        raise ContractError("content precisa ser texto ou null")
    if diff is not None and not isinstance(diff, str):
        raise ContractError("diff precisa ser texto ou null")

    if action == "write_test":
        if not path or not content or diff:
            raise ContractError("write_test exige path e content, sem diff")
        if len(content) > MAX_TEST_CHARS:
            raise ContractError("teste maior que o limite")
    elif action in {"patch_code", "patch_test"}:
        if not path or not diff or content:
            raise ContractError("patch exige path e diff, sem content")
        if len(diff) > MAX_DIFF_CHARS:
            raise ContractError("diff maior que o limite")
    elif path or content or diff:
        raise ContractError("stop não carrega path, content nem diff")
    return AgentAction(action=action, path=path, content=content, diff=diff, rationale=rationale)


def _load_object(raw: str, secret: str) -> dict[str, Any]:
    text = _FENCE.sub("", raw.strip())
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end <= start:
            raise ContractError(f"resposta sem JSON: {_redact(text[:180], secret)}") from None
        try:
            value = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise ContractError("JSON inválido na resposta") from exc
    if not isinstance(value, dict):
        raise ContractError("o JSON precisa ser um objeto")
    return value


def _message_text(message: dict[str, Any]) -> str:
    content = message.get("content")
    if isinstance(content, str) and content.strip():
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
        text = "\n".join(part for part in parts if part.strip())
        if text.strip():
            return text
    raise ContractError("resposta sem texto")


def _redact(text: str, secret: str) -> str:
    if secret:
        text = text.replace(secret, "[redacted]")
    return text
