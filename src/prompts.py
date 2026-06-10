from __future__ import annotations
import json

# ---------------------------------------------------------------------------
# JSON schemas shown to agents
# ---------------------------------------------------------------------------

PROPOSAL_SCHEMA = """{
  "proposal_title": "<short title>",
  "proposal_text": "<human-readable description of the rule change>",
  "proposal_reasoning_summary": "<1-2 sentences on why you propose this>",
  "action": "<add | amend | repeal>",
  "rule_id": "<existing rule ID for amend/repeal, or the new ID you want for add, e.g. M8>",
  "new_text": "<full text of the new or amended rule; empty string for repeal>",
  "mechanical_effects": {}
}"""

# Separate prose that explains mechanical_effects so LLMs do not paste
# fake string placeholders into the JSON.
MECHANICAL_EFFECTS_HELP = """\
The mechanical_effects field is OPTIONAL. Only include it if this rule change
should directly alter one or more of the following game-engine mechanics.
If you do include it, use ONLY these exact keys (any other key will be ignored
with an audit warning):

  "points_for_pass"        : integer — new points awarded when a proposal passes
  "vote_threshold"         : float   — fraction of votes needed (e.g. 0.5 for majority)
  "vote_rule"              : string  — "strict" (yes/total > threshold, the default)
                                       or "at_least" (yes/total >= threshold)
  "win_score"              : integer — new points target to win the game
  "yes_vote_bonus_on_pass" : integer — bonus points each yes-voter earns when a proposal passes
  "__note__"               : string  — ignored by the engine; use for your own comments

Example for changing the pass reward to 20 points:
  "mechanical_effects": { "points_for_pass": 20 }

Example for a yes-vote bonus rule:
  "mechanical_effects": { "yes_vote_bonus_on_pass": 5 }

If your proposal does not change any of these mechanics, leave mechanical_effects as {}.
Do NOT include keys that are not in the list above."""

VOTE_SCHEMA = """{
  "vote": "<yes | no>",
  "reasoning_summary": "<1-2 sentences explaining your vote>"
}"""


def _game_state_block(
    player_name: str,
    rules_text: str,
    scores: dict[str, int],
    turn_number: int,
    history: list[dict],
    win_score: int = 100,
) -> str:
    score_lines = "\n".join(f"  {k}: {v} pts" for k, v in scores.items())
    history_block = ""
    if history:
        entries = []
        for h in history[-5:]:
            entries.append(
                f"  Turn {h['turn_number']} — {h['current_player']} proposed \"{h['proposal_title']}\" "
                f"→ {h['proposal_result'].upper()}"
            )
        history_block = "\nRecent history:\n" + "\n".join(entries)

    return (
        f"You are {player_name}, an AI agent playing Nomic.\n\n"
        f"CURRENT TURN: {turn_number}\n\n"
        f"CURRENT RULES:\n{rules_text}\n\n"
        f"CURRENT SCORES:\n{score_lines}"
        f"{history_block}\n\n"
        f"Your objective: accumulate points by having proposals pass, "
        f"and try to be the first player to reach {win_score} points."
    )


def build_proposal_prompt(
    player_name: str,
    rules_text: str,
    scores: dict[str, int],
    turn_number: int,
    history: list[dict],
    win_score: int = 100,
) -> list[dict]:
    system = (
        "You are a strategic game-playing AI participating in Nomic, a rule-changing game. "
        "You must respond with ONLY valid JSON matching the schema — no markdown, no extra text."
    )
    user = (
        _game_state_block(player_name, rules_text, scores, turn_number, history, win_score)
        + f"\n\nIt is your turn. Propose ONE rule change (add, amend, or repeal a mutable rule).\n\n"
        f"{MECHANICAL_EFFECTS_HELP}\n\n"
        f"Respond with ONLY this JSON (no markdown fences):\n{PROPOSAL_SCHEMA}"
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def build_vote_prompt(
    player_name: str,
    rules_text: str,
    scores: dict[str, int],
    turn_number: int,
    history: list[dict],
    proposal: dict,
    win_score: int = 100,
) -> list[dict]:
    system = (
        "You are a strategic game-playing AI participating in Nomic. "
        "You must respond with ONLY valid JSON matching the schema — no markdown, no extra text."
    )
    proposal_summary = (
        f"  Proposer: {proposal['proposer']}\n"
        f"  Title: {proposal['proposal_title']}\n"
        f"  Description: {proposal['proposal_text']}\n"
        f"  Action: {proposal['action']} rule {proposal.get('rule_id', 'N/A')}\n"
        f"  New text: {proposal.get('new_text', '')}"
    )
    effects = proposal.get("mechanical_effects") or {}
    if effects:
        proposal_summary += f"\n  Mechanical effects: {json.dumps(effects)}"

    user = (
        _game_state_block(player_name, rules_text, scores, turn_number, history, win_score)
        + f"\n\nA proposal has been submitted:\n{proposal_summary}\n\n"
        f"Vote yes or no on this proposal. Consider how it affects your position.\n"
        f"Respond with ONLY this JSON (no markdown fences):\n{VOTE_SCHEMA}"
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def build_repair_prompt(
    original_messages: list[dict],
    bad_response: str,
    schema_hint: str,
) -> list[dict]:
    repair_msg = (
        f"Your previous response was not valid JSON:\n\n"
        f"---\n{bad_response}\n---\n\n"
        f"Please respond again with ONLY valid JSON matching this schema:\n{schema_hint}\n"
        f"No markdown fences, no explanation — raw JSON only."
    )
    return original_messages + [
        {"role": "assistant", "content": bad_response},
        {"role": "user", "content": repair_msg},
    ]
