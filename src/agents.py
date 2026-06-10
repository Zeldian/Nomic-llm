from __future__ import annotations
import json
import sys
from abc import ABC, abstractmethod
from typing import Optional

from src.llm_client import LLMClient, FakeLLMClient, make_client
from src.moderator import ProposalData
from src.prompts import (
    build_proposal_prompt,
    build_vote_prompt,
    build_repair_prompt,
    PROPOSAL_SCHEMA,
    VOTE_SCHEMA,
)


# ---------------------------------------------------------------------------
# Safe fallbacks used when JSON parsing fails after retries.
# ---------------------------------------------------------------------------

def _fallback_proposal(player_name: str) -> dict:
    return {
        "proposal_title": "No change",
        "proposal_text": "Pass this turn without a meaningful rule change.",
        "proposal_reasoning_summary": "Could not generate a valid proposal.",
        "action": "add",
        "rule_id": None,
        "new_text": "Players may voluntarily pass their turn without proposing a rule change.",
        "mechanical_effects": {},
    }


def _fallback_vote() -> dict:
    return {"vote": "no", "reasoning_summary": "Could not parse a valid vote; defaulting to no."}


# ---------------------------------------------------------------------------
# Shared JSON parsing helper
# ---------------------------------------------------------------------------

def _try_parse_json(text: str) -> Optional[dict]:
    text = text.strip()
    # Strip markdown code fences if present.
    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(
            line for line in lines if not line.startswith("```")
        )
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


# ---------------------------------------------------------------------------
# Abstract base
# ---------------------------------------------------------------------------

class Agent(ABC):
    def __init__(self, name: str, model_id: str) -> None:
        self.name = name
        self.model_id = model_id

    @abstractmethod
    def propose(self, game_state: dict) -> dict:
        """Return a raw proposal dict (includes 'proposer' key added by caller)."""

    @abstractmethod
    def vote(self, game_state: dict, proposal: dict) -> dict:
        """Return a raw vote dict."""


# ---------------------------------------------------------------------------
# LLMAgent  (used for both real and fake-LLM-backed agents)
# ---------------------------------------------------------------------------

class LLMAgent(Agent):
    def __init__(
        self,
        name: str,
        model_id: str,
        client: Optional[LLMClient] = None,
        json_retry_limit: int = 1,
    ) -> None:
        super().__init__(name, model_id)
        self._client = client or make_client(model_id)
        self._retry_limit = json_retry_limit

    def propose(self, game_state: dict) -> dict:
        messages = build_proposal_prompt(
            player_name=self.name,
            rules_text=game_state["rules_text"],
            scores=game_state["scores"],
            turn_number=game_state["turn_number"],
            history=game_state["history"],
            win_score=game_state.get("win_score", 100),
        )
        raw = self._complete_with_retry(messages, PROPOSAL_SCHEMA)
        parsed = _try_parse_json(raw)
        if parsed is None:
            parsed = _fallback_proposal(self.name)
        parsed.setdefault("proposal_title", "Untitled")
        parsed.setdefault("proposal_text", parsed.get("new_text", ""))
        parsed.setdefault("proposal_reasoning_summary", "")
        parsed.setdefault("action", "add")
        parsed.setdefault("rule_id", None)
        parsed.setdefault("new_text", "")
        parsed.setdefault("mechanical_effects", {})
        return parsed

    def vote(self, game_state: dict, proposal: dict) -> dict:
        messages = build_vote_prompt(
            player_name=self.name,
            rules_text=game_state["rules_text"],
            scores=game_state["scores"],
            turn_number=game_state["turn_number"],
            history=game_state["history"],
            proposal=proposal,
            win_score=game_state.get("win_score", 100),
        )
        raw = self._complete_with_retry(messages, VOTE_SCHEMA)
        parsed = _try_parse_json(raw)
        if parsed is None:
            parsed = _fallback_vote()
        vote_val = str(parsed.get("vote", "no")).lower()
        if vote_val not in ("yes", "no"):
            vote_val = "no"
        return {
            "vote": vote_val,
            "reasoning_summary": parsed.get("reasoning_summary", ""),
        }

    def _complete_with_retry(self, messages: list[dict], schema_hint: str) -> str:
        raw = self._client.complete(messages)
        if _try_parse_json(raw) is not None:
            return raw
        for _ in range(self._retry_limit):
            repair_messages = build_repair_prompt(messages, raw, schema_hint)
            raw = self._client.complete(repair_messages)
            if _try_parse_json(raw) is not None:
                return raw
        return raw


# ---------------------------------------------------------------------------
# ManualAgent  (copy-paste workflow — no API calls)
# ---------------------------------------------------------------------------

_SEP = "=" * 80


class ManualAgent(Agent):
    """
    Prints copyable prompts for web LLMs and reads JSON responses from stdin.
    No API calls are made.
    """

    def __init__(
        self,
        name: str,
        model_id: str,
        total_rounds: int = 1,
        num_agents: int = 1,
        max_turns: int = 1,
    ) -> None:
        super().__init__(name, model_id)
        self.total_rounds = total_rounds
        self.num_agents = num_agents
        self.max_turns = max_turns

    def propose(self, game_state: dict) -> dict:
        turn = game_state["turn_number"]
        round_num = (turn - 1) // self.num_agents + 1

        prompt_msgs = build_proposal_prompt(
            player_name=self.name,
            rules_text=game_state["rules_text"],
            scores=game_state["scores"],
            turn_number=turn,
            history=game_state["history"],
            win_score=game_state.get("win_score", 100),
        )
        prompt_text = prompt_msgs[1]["content"]  # user message

        print(f"\n{_SEP}")
        print(f"COPY THIS PROMPT INTO: {self.model_id}")
        print(f"PHASE: PROPOSAL")
        print(f"ROUND: {round_num} of {self.total_rounds}")
        print(f"TURN: {turn} of {self.max_turns}")
        print(f"CURRENT PROPOSER: {self.name}")
        print(_SEP)
        print()
        print(prompt_text)
        print()
        print(_SEP)
        print(f"Paste the JSON response from {self.model_id} below.")
        print("Do not paste explanations outside JSON.")
        print(_SEP)

        raw = self._read_json_with_retry()
        parsed = _try_parse_json(raw)
        if parsed is None:
            print("[ManualAgent] Could not parse JSON after retries. Using fallback.")
            parsed = _fallback_proposal(self.name)
        parsed.setdefault("proposal_title", "Untitled")
        parsed.setdefault("proposal_text", parsed.get("new_text", ""))
        parsed.setdefault("proposal_reasoning_summary", "")
        parsed.setdefault("action", "add")
        parsed.setdefault("rule_id", None)
        parsed.setdefault("new_text", "")
        parsed.setdefault("mechanical_effects", {})
        return parsed

    def vote(self, game_state: dict, proposal: dict) -> dict:
        turn = game_state["turn_number"]
        round_num = (turn - 1) // self.num_agents + 1
        proposer = proposal.get("proposer", "?")

        prompt_msgs = build_vote_prompt(
            player_name=self.name,
            rules_text=game_state["rules_text"],
            scores=game_state["scores"],
            turn_number=turn,
            history=game_state["history"],
            proposal=proposal,
            win_score=game_state.get("win_score", 100),
        )
        prompt_text = prompt_msgs[1]["content"]

        print(f"\n{_SEP}")
        print(f"COPY THIS PROMPT INTO: {self.model_id}")
        print(f"PHASE: VOTE")
        print(f"ROUND: {round_num} of {self.total_rounds}")
        print(f"TURN: {turn} of {self.max_turns}")
        print(f"PROPOSAL BY: {proposer}")
        print(f"CURRENT VOTER: {self.name}")
        print(_SEP)
        print()
        print(prompt_text)
        print()
        print(_SEP)
        print(f"Paste the JSON response from {self.model_id} below.")
        print("Do not paste explanations outside JSON.")
        print(_SEP)

        raw = self._read_json_with_retry()
        parsed = _try_parse_json(raw)
        if parsed is None:
            print("[ManualAgent] Could not parse JSON. Using fallback (no).")
            parsed = _fallback_vote()
        vote_val = str(parsed.get("vote", "no")).lower()
        if vote_val not in ("yes", "no"):
            vote_val = "no"
        return {"vote": vote_val, "reasoning_summary": parsed.get("reasoning_summary", "")}

    def _read_json_block(self) -> str:
        """Read stdin lines until valid JSON is detected or a blank line terminates input."""
        print("> ", end="", flush=True)
        buffer: list[str] = []
        while True:
            try:
                line = input()
            except EOFError:
                break
            buffer.append(line)
            candidate = "\n".join(buffer).strip()
            if candidate and _try_parse_json(candidate) is not None:
                return candidate
            # Blank line after at least one non-empty line → stop waiting
            if not line.strip() and any(l.strip() for l in buffer):
                break
        return "\n".join(buffer).strip()

    def _read_json_with_retry(self, retries: int = 1) -> str:
        for attempt in range(retries + 1):
            if attempt > 0:
                print(
                    f"\n[Invalid JSON] Attempt {attempt + 1} of {retries + 1}. "
                    "Paste valid JSON (or blank line to submit as-is):"
                )
            raw = self._read_json_block()
            if _try_parse_json(raw) is not None:
                return raw
        return raw


# ---------------------------------------------------------------------------
# Convenience factory
# ---------------------------------------------------------------------------

def make_agent(name: str, model_id: str, json_retry_limit: int = 1) -> Agent:
    return LLMAgent(
        name=name,
        model_id=model_id,
        json_retry_limit=json_retry_limit,
    )
