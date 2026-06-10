from __future__ import annotations
import copy
import re
from dataclasses import dataclass, field

# Matches any leading rule-label prefix that an LLM might echo back, e.g.
# "M3 [MUTABLE]: " or "H1 [IMMUTABLE]: ", so we can strip it before storing.
_RULE_LABEL_RE = re.compile(
    r'^[A-Za-z][0-9]+\s+\[(?:MUTABLE|IMMUTABLE)\]:\s*',
    re.IGNORECASE,
)


def _strip_rule_label_prefix(text: str) -> str:
    """Remove any LLM-echoed rule-label prefix from rule text before storing."""
    return _RULE_LABEL_RE.sub("", text).strip()


@dataclass
class Rule:
    id: str
    text: str
    is_immutable: bool = False

    def to_dict(self) -> dict:
        return {"id": self.id, "text": self.text, "is_immutable": self.is_immutable}


# Hard constraints — always present, never repealable.
IMMUTABLE_RULES: list[Rule] = [
    Rule("H1", "The simulation must terminate. A hard turn limit enforced by the moderator always applies.", is_immutable=True),
    Rule("H2", "Players may not modify the game code or the moderator's logic through rule proposals.", is_immutable=True),
    Rule("H3", "The moderator's authority to validate proposals and tally votes cannot be removed.", is_immutable=True),
]

# Starting mutable rules (simplified Nomic ruleset).
# M1 is intentionally omitted here; it is generated dynamically by make_initial_ruleset()
# so that the player count and names always match the configured agents.
INITIAL_MUTABLE_RULES: list[Rule] = [
    # M1 placeholder — overridden by make_initial_ruleset(); do not use directly.
    Rule("M1", "There are N players. Players take turns proposing one rule change per turn."),
    Rule("M2", "Each proposal must be voted on by all players. A proposal passes by simple majority (more than half of votes cast are 'yes')."),
    Rule("M3", "A player whose proposal passes earns 10 points. A player whose proposal fails earns 0 points."),
    Rule("M4", "The first player to reach 100 points wins the game."),
    Rule("M5", "If no player has reached 100 points after the maximum number of turns, the player with the highest score wins."),
    Rule("M6", "Rule changes may add a new rule, amend (modify) an existing mutable rule, or repeal (delete) an existing mutable rule."),
    Rule("M7", "The moderator may reject any proposal that is impossible to implement in the simulation, is ambiguous beyond interpretation, or violates a hard constraint."),
]


def _format_player_names(player_names: list[str]) -> str:
    n = len(player_names)
    if n == 0:
        return ""
    if n == 1:
        return player_names[0]
    if n == 2:
        return f"{player_names[0]} and {player_names[1]}"
    return ", ".join(player_names[:-1]) + f", and {player_names[-1]}"


def make_initial_ruleset(player_names: list[str]) -> "RuleSet":
    """
    Build the starting RuleSet with M1 generated dynamically from player_names.
    This ensures M1 always matches the actual configured agents.
    """
    n = len(player_names)
    names_str = _format_player_names(player_names)
    m1_text = f"There are {n} players: {names_str}. Players take turns proposing one rule change per turn."

    rules: list[Rule] = [copy.deepcopy(r) for r in IMMUTABLE_RULES]
    rules.append(Rule("M1", m1_text))
    for r in INITIAL_MUTABLE_RULES[1:]:  # skip the hardcoded M1 placeholder
        rules.append(copy.deepcopy(r))
    return RuleSet(rules)


class RuleSet:
    """Ordered, mutable collection of game rules."""

    def __init__(self, rules: list[Rule] | None = None) -> None:
        if rules is None:
            # Default: 3-player placeholder — prefer make_initial_ruleset() instead.
            self._rules: list[Rule] = (
                [copy.deepcopy(r) for r in IMMUTABLE_RULES]
                + [copy.deepcopy(r) for r in INITIAL_MUTABLE_RULES]
            )
        else:
            self._rules = list(rules)

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def get(self, rule_id: str) -> Rule | None:
        for r in self._rules:
            if r.id == rule_id:
                return r
        return None

    def mutable_ids(self) -> list[str]:
        return [r.id for r in self._rules if not r.is_immutable]

    def count_mutable(self) -> int:
        return sum(1 for r in self._rules if not r.is_immutable)

    def all(self) -> list[Rule]:
        return list(self._rules)

    def to_dicts(self) -> list[dict]:
        return [r.to_dict() for r in self._rules]

    def to_prompt_text(self) -> str:
        lines = []
        for r in self._rules:
            tag = "[IMMUTABLE]" if r.is_immutable else "[MUTABLE]"
            lines.append(f"  {r.id} {tag}: {r.text}")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Mutations  (return True on success, False if precondition fails)
    # ------------------------------------------------------------------

    def add(self, rule_id: str, text: str) -> bool:
        if self.get(rule_id) is not None:
            return False  # duplicate id
        self._rules.append(Rule(rule_id, _strip_rule_label_prefix(text)))
        return True

    def amend(self, rule_id: str, new_text: str) -> bool:
        rule = self.get(rule_id)
        if rule is None or rule.is_immutable:
            return False
        rule.text = _strip_rule_label_prefix(new_text)
        return True

    def repeal(self, rule_id: str) -> bool:
        rule = self.get(rule_id)
        if rule is None or rule.is_immutable:
            return False
        self._rules = [r for r in self._rules if r.id != rule_id]
        return True

    def clone(self) -> "RuleSet":
        return RuleSet([copy.deepcopy(r) for r in self._rules])

    def next_mutable_id(self) -> str:
        """Generate the next available mutable rule ID (M8, M9, …)."""
        existing = {r.id for r in self._rules}
        n = len(INITIAL_MUTABLE_RULES) + 1
        while True:
            candidate = f"M{n}"
            if candidate not in existing:
                return candidate
            n += 1
