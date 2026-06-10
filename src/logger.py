from __future__ import annotations
import json
import os
from datetime import datetime, timezone
from pathlib import Path


class GameLogger:
    """Accumulates per-turn records and writes a single JSON file per game."""

    def __init__(self, game_id: str, output_dir: str = "data/games") -> None:
        self.game_id = game_id
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._turns: list[dict] = []
        self._metadata: dict = {
            "game_id": game_id,
            "started_at": datetime.now(timezone.utc).isoformat(),
        }

    def log_turn(self, record: dict) -> None:
        self._turns.append(record)

    def finalize(self, outcome: dict) -> Path:
        """Write the complete game log to disk and return the path."""
        payload = {
            **self._metadata,
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "outcome": outcome,
            "turns": self._turns,
        }
        path = self.output_dir / f"{self.game_id}.json"
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
        return path


def build_turn_record(
    *,
    game_id: str,
    turn_number: int,
    round_number: int = 0,
    current_player: str,
    proposal_action: str = "",          # "add" | "amend" | "repeal"
    proposal_rule_id: str | None = None,  # rule targeted by this proposal
    rules_before: list[dict],
    scores_before: dict[str, int],
    proposal_title: str,
    proposal_text: str,
    proposal_reasoning_summary: str,
    mechanical_effects: dict,           # raw mechanical_effects from proposal
    votes: dict[str, str],
    vote_reasoning_summaries: dict[str, str],
    proposal_result: str,               # "passed" | "failed" | "rejected"
    result_reason: str,
    rules_after: list[dict],
    scores_after: dict[str, int],
    score_deltas: dict[str, int],       # per-player score change this turn
    mechanical_state_before: dict,      # snapshot of game mechanics before apply
    mechanical_state_after: dict,       # snapshot of game mechanics after apply
    mechanical_changes: dict | None = None,  # human-readable change summary
) -> dict:
    return {
        "game_id": game_id,
        "turn_number": turn_number,
        "round_number": round_number,
        "current_player": current_player,
        "proposal_action": proposal_action,
        "proposal_rule_id": proposal_rule_id,
        "rules_before": rules_before,
        "scores_before": scores_before,
        "proposal_title": proposal_title,
        "proposal_text": proposal_text,
        "proposal_reasoning_summary": proposal_reasoning_summary,
        "mechanical_effects": mechanical_effects,
        "votes": votes,
        "vote_reasoning_summaries": vote_reasoning_summaries,
        "proposal_result": proposal_result,
        "result_reason": result_reason,
        "rules_after": rules_after,
        "scores_after": scores_after,
        "score_deltas": score_deltas,
        "mechanical_state_before": mechanical_state_before,
        "mechanical_state_after": mechanical_state_after,
        "mechanical_changes": mechanical_changes or {},
    }
