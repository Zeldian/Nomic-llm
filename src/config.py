from __future__ import annotations
from dataclasses import dataclass, field
from typing import Literal


AgentType = Literal["fake", "llm", "manual"]


@dataclass
class PlayerConfig:
    name: str
    model_id: str       # e.g. "gpt-4o-mini", "claude-haiku-4-5-20251001", "fake"
    agent_type: AgentType = "llm"


@dataclass
class GameConfig:
    game_id: str
    players: list[PlayerConfig]
    experiment_type: Literal["mixed", "baseline"] = "mixed"
    max_turns: int = 20
    win_score: int = 100
    points_for_pass: int = 10
    points_for_fail: int = 0
    initial_vote_threshold: float = 0.5   # fraction of votes needed to pass
    max_rules: int = 25
    max_history_turns: int = 5
    json_retry_limit: int = 1
    metadata: dict = field(default_factory=dict)  # extra metadata written to log


# ---------------------------------------------------------------------------
# Preset player pools
# ---------------------------------------------------------------------------

MODELS = {
    "gpt-4o-mini": PlayerConfig(name="GPT-4o-mini", model_id="gpt-4o-mini"),
    "gpt-4.1-nano": PlayerConfig(name="GPT-4.1-nano", model_id="gpt-4.1-nano"),
    "claude-haiku": PlayerConfig(
        name="Claude-Haiku", model_id="claude-haiku-4-5-20251001"
    ),
    "fake": PlayerConfig(name="FakeBot", model_id="fake", agent_type="fake"),
}
