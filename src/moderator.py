from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional

from src.rules import RuleSet

# Keys in mechanical_effects that the engine recognises and enforces.
SUPPORTED_EFFECT_KEYS = frozenset({
    "points_for_pass",
    "vote_threshold",
    "vote_rule",         # "strict" (yes/total > threshold) or "at_least" (>= threshold)
    "win_score",
    "yes_vote_bonus_on_pass",
    "__note__",          # documentation comment; ignored by engine
})


@dataclass
class ProposalData:
    action: str                    # "add" | "amend" | "repeal"
    rule_id: Optional[str]         # None for "add"; existing ID for "amend"/"repeal"
    new_text: str                  # full text of the new/amended rule
    proposal_title: str
    proposal_text: str             # human-readable description
    proposal_reasoning_summary: str
    mechanical_effects: dict = field(default_factory=dict)
    # Supported keys: "points_for_pass" (int), "vote_threshold" (float),
    #                 "vote_rule" ("strict"|"at_least"), "win_score" (int),
    #                 "yes_vote_bonus_on_pass" (int), "__note__" (ignored).
    # Mechanical changes only take effect here — not from English rule text.


@dataclass
class ValidationResult:
    valid: bool
    reason: str


@dataclass
class TallyResult:
    passed: bool
    yes_count: int
    no_count: int
    total: int
    reason: str


@dataclass
class ApplyResult:
    ruleset: RuleSet
    vote_threshold: float
    vote_rule: str          # "strict" | "at_least"
    points_for_pass: int
    win_score: int
    yes_vote_bonus_on_pass: int
    unknown_effects: list[str]


class Moderator:
    """
    Procedural moderator: validates proposals, tallies votes, applies changes.

    Vote threshold semantics:
      "strict"   (default, matching M2 "more than half"): yes / total  >  threshold
      "at_least" (inclusive, e.g. "at least half"):       yes / total  >= threshold

    Mechanical state changes only happen through mechanical_effects JSON — never
    via natural-language inference from rule text.
    """

    def validate(
        self,
        proposal: ProposalData,
        ruleset: RuleSet,
        vote_threshold: float,
        max_rules: int,
    ) -> ValidationResult:
        action = proposal.action

        if action not in ("add", "amend", "repeal"):
            return ValidationResult(False, f"Unknown action '{action}'. Must be add, amend, or repeal.")

        if not proposal.new_text.strip() and action != "repeal":
            return ValidationResult(False, "Proposal text is empty.")

        if action == "add":
            if ruleset.count_mutable() >= max_rules:
                return ValidationResult(False, f"Rule cap of {max_rules} mutable rules reached.")

        elif action in ("amend", "repeal"):
            if not proposal.rule_id:
                return ValidationResult(False, f"Action '{action}' requires a rule_id.")
            rule = ruleset.get(proposal.rule_id)
            if rule is None:
                return ValidationResult(False, f"Rule '{proposal.rule_id}' does not exist.")
            if rule.is_immutable:
                return ValidationResult(False, f"Rule '{proposal.rule_id}' is immutable and cannot be changed.")

        # Warn about unsupported mechanical_effects keys (does not invalidate).
        # Unknown keys are flagged via ApplyResult.unknown_effects, not here.

        return ValidationResult(True, "Proposal is valid.")

    def tally(
        self, votes: dict[str, str], threshold: float, vote_rule: str = "strict"
    ) -> TallyResult:
        """
        Tally votes against threshold.

        vote_rule="strict"   → yes / total  >  threshold  (default; matches M2 "more than half")
        vote_rule="at_least" → yes / total  >= threshold
        """
        yes = sum(1 for v in votes.values() if v.lower() == "yes")
        no = sum(1 for v in votes.values() if v.lower() == "no")
        total = len(votes)

        if total == 0:
            return TallyResult(passed=False, yes_count=0, no_count=0, total=0,
                               reason="No votes cast")

        ratio = yes / total
        if vote_rule == "at_least":
            passed = ratio >= threshold
            op = ">="
        else:  # "strict" — matches M2 "more than half of votes cast"
            passed = ratio > threshold
            op = ">"

        if passed:
            reason = f"{yes}/{total} votes in favour (threshold {op} {threshold:.0%})"
        else:
            reason = f"{yes}/{total} votes in favour — did not meet threshold {op} {threshold:.0%}"
        return TallyResult(passed=passed, yes_count=yes, no_count=no, total=total, reason=reason)

    def apply(
        self,
        proposal: ProposalData,
        ruleset: RuleSet,
        current_threshold: float,
        current_vote_rule: str,
        current_points_for_pass: int,
        current_win_score: int,
        current_yes_vote_bonus: int,
    ) -> ApplyResult:
        """
        Apply a passed proposal to the ruleset and return the updated mechanical state.
        Mechanical state changes only happen via proposal.mechanical_effects.
        """
        action = proposal.action

        if action == "add":
            rule_id = proposal.rule_id if proposal.rule_id else ruleset.next_mutable_id()
            ruleset.add(rule_id, proposal.new_text)
        elif action == "amend":
            ruleset.amend(proposal.rule_id, proposal.new_text)
        elif action == "repeal":
            ruleset.repeal(proposal.rule_id)

        # Apply only explicitly declared mechanical effects — no NLP inference.
        effects = proposal.mechanical_effects or {}

        new_threshold  = float(effects.get("vote_threshold",          current_threshold))
        new_vote_rule  = str(  effects.get("vote_rule",               current_vote_rule))
        new_points     = int(  effects.get("points_for_pass",         current_points_for_pass))
        new_win_score  = int(  effects.get("win_score",               current_win_score))
        new_yes_bonus  = int(  effects.get("yes_vote_bonus_on_pass",  current_yes_vote_bonus))

        if new_vote_rule not in ("strict", "at_least"):
            new_vote_rule = current_vote_rule

        # Identify any keys the engine does not recognise.
        unknown = [k for k in effects if k not in SUPPORTED_EFFECT_KEYS]

        return ApplyResult(
            ruleset=ruleset,
            vote_threshold=new_threshold,
            vote_rule=new_vote_rule,
            points_for_pass=new_points,
            win_score=new_win_score,
            yes_vote_bonus_on_pass=new_yes_bonus,
            unknown_effects=unknown,
        )
