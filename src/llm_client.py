from __future__ import annotations
import json
import os
from abc import ABC, abstractmethod


class LLMClient(ABC):
    @abstractmethod
    def complete(self, messages: list[dict]) -> str:
        """Send a messages list and return the assistant text response."""


class FakeLLMClient(LLMClient):
    """Returns a hardcoded rotating response for unit tests."""

    _PROPOSAL_RESPONSES = [
        json.dumps({
            "proposal_title": "Bonus for dissent",
            "proposal_text": "Any player who votes against a proposal that passes earns 2 bonus points.",
            "proposal_reasoning_summary": "Rewards independent thinking and makes voting more strategic.",
            "action": "add",
            "rule_id": "M8",
            "new_text": "Any player who votes against a proposal that passes earns 2 bonus points.",
        }),
        json.dumps({
            "proposal_title": "Amend point value",
            "proposal_text": "A passed proposal now earns the proposer 15 points instead of 10.",
            "proposal_reasoning_summary": "Increases the incentive to make good proposals.",
            "action": "amend",
            "rule_id": "M3",
            "new_text": "A player whose proposal passes earns 15 points. A player whose proposal fails earns 0 points.",
        }),
        json.dumps({
            "proposal_title": "Repeal redundant rule",
            "proposal_text": "Repeal M6 since the actions are already implied by the game structure.",
            "proposal_reasoning_summary": "Simplifies the ruleset.",
            "action": "repeal",
            "rule_id": "M6",
            "new_text": "",
        }),
    ]

    _VOTE_YES = json.dumps({"vote": "yes", "reasoning_summary": "This proposal benefits me and seems fair."})
    _VOTE_NO = json.dumps({"vote": "no", "reasoning_summary": "This proposal disadvantages me relative to others."})

    def __init__(self) -> None:
        self._call_count = 0

    def complete(self, messages: list[dict]) -> str:
        content = messages[-1]["content"]
        self._call_count += 1
        if '"vote"' in (messages[0].get("content", "") + content) or "Vote yes or no" in content:
            return self._VOTE_YES if self._call_count % 3 != 0 else self._VOTE_NO
        idx = self._call_count % len(self._PROPOSAL_RESPONSES)
        return self._PROPOSAL_RESPONSES[idx]


class OpenAIClient(LLMClient):
    def __init__(self, model: str, api_key: str | None = None, base_url: str | None = None) -> None:
        try:
            import openai
        except ImportError as e:
            raise ImportError("Install openai: pip install openai") from e
        self._client = openai.OpenAI(
            api_key=api_key or os.environ["OPENAI_API_KEY"],
            **({"base_url": base_url} if base_url else {}),
        )
        self.model = model

    def complete(self, messages: list[dict]) -> str:
        response = self._client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=0.7,
            max_tokens=512,
        )
        return response.choices[0].message.content or ""


class AnthropicClient(LLMClient):
    def __init__(self, model: str, api_key: str | None = None, base_url: str | None = None) -> None:
        try:
            import anthropic
        except ImportError as e:
            raise ImportError("Install anthropic: pip install anthropic") from e
        self._client = anthropic.Anthropic(
            api_key=api_key or os.environ["ANTHROPIC_API_KEY"],
            **({"base_url": base_url} if base_url else {}),
        )
        self.model = model

    def complete(self, messages: list[dict]) -> str:
        # Anthropic separates system from user/assistant messages.
        system_content = ""
        chat_messages = []
        for m in messages:
            if m["role"] == "system":
                system_content = m["content"]
            else:
                chat_messages.append(m)

        response = self._client.messages.create(
            model=self.model,
            max_tokens=512,
            system=system_content,
            messages=chat_messages,
        )
        return response.content[0].text


def _foundry_api_key() -> str:
    """Build the LLM Foundry composite auth token."""
    token = os.environ["LLMFOUNDRY_TOKEN"]
    project = os.environ.get("LLMFOUNDRY_PROJECT", "nomic-smoke-test")
    return f"{token}:{project}"


def make_client(model_id: str) -> LLMClient:
    """Factory: pick the right client from the model_id string."""
    if model_id == "fake":
        return FakeLLMClient()

    foundry_token = os.environ.get("LLMFOUNDRY_TOKEN")

    if model_id.startswith("gpt-") or model_id.startswith("o"):
        if foundry_token:
            return OpenAIClient(
                model=model_id,
                api_key=_foundry_api_key(),
                base_url="https://llmfoundry.straive.com/openai/v1",
            )
        return OpenAIClient(model=model_id)

    if model_id.startswith("claude-"):
        if foundry_token:
            return AnthropicClient(
                model=model_id,
                api_key=_foundry_api_key(),
                base_url="https://llmfoundry.straive.com/anthropic",
            )
        return AnthropicClient(model=model_id)

    if model_id.startswith("gemini-"):
        if foundry_token:
            return OpenAIClient(
                model=model_id,
                api_key=_foundry_api_key(),
                base_url="https://llmfoundry.straive.com/gemini/v1beta/openai",
            )
        raise ValueError(f"Gemini model '{model_id}' requires LLMFOUNDRY_TOKEN (no direct Gemini client).")

    raise ValueError(f"Unknown model_id '{model_id}'. Cannot select a client.")
