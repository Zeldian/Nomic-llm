"""
Generate a local markdown report from game logs.

Writes to data/reports/:
  report_<timestamp>.md   — main report
  <game_id>_*.png         — per-game charts
  all_games_*.png         — cross-game charts (when >1 game)

Usage:
  python -m analysis.report
  python -m analysis.report --games-dir data/games --out-dir data/reports
"""
from __future__ import annotations
import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Keys the engine recognises in mechanical_effects.
SUPPORTED_EFFECT_KEYS = frozenset({
    "points_for_pass", "vote_threshold", "vote_rule",
    "win_score", "yes_vote_bonus_on_pass", "__note__",
})


# ---------------------------------------------------------------------------
# Proposal category classifier
# Priority order: structured fields checked first, then keywords.
# ---------------------------------------------------------------------------

CATEGORIES = [
    "win_condition",
    "voting",
    "voting_bonus",
    "scoring",
    "turn_structure",
    "rule_clarification",
    "repeal_or_amendment",
    "other",
]

_CATEGORY_KEYWORDS: list[tuple[str, list[str]]] = [
    # win_condition: only match direct changes to the win condition/victory condition,
    # not incidental mentions of "win" in rationale text.
    ("win_condition",       ["amend.*victory", "victory condition", "first to reach",
                             "to win the game", "winning condition", "win threshold",
                             "win target", "reaches.*wins", "lower.*win", "raise.*win",
                             "change.*win"]),
    ("voting",              ["vote threshold", "majority", "unanimous", "2/3", "quorum", "ballot",
                             "vote_threshold", "vote_rule"]),
    ("voting_bonus",        ["yes_vote_bonus", "bonus point", "vote bonus", "voting bonus",
                             "votes.*bonus", "bonus.*vote"]),
    ("bonus_or_penalty",    ["bonus", "penalty", "penalt", "deduct", "subtract", "extra point", "dissent"]),
    ("scoring",             ["point", "score", "earn", "reward", "pts", "tally"]),
    ("turn_structure",      ["turn order", "skip", "pass their turn", "extra turn", "cycle", "rotation"]),
    ("rule_clarification",  ["clarif", "defin", "ambig", "meaning", "interpret", "redundant"]),
    ("repeal_or_amendment", ["repeal", "amend", "remove rule", "delete rule", "replace rule"]),
]


def _classify_proposal(title: str, text: str, action: str,
                        rule_id: str | None = None,
                        mechanical_effects: dict | None = None) -> str:
    """
    Assign a category using structured data first, keywords as fallback.
    """
    effects = mechanical_effects or {}

    # --- Structured classification (highest priority) ---
    if "win_score" in effects:
        return "win_condition"
    if "yes_vote_bonus_on_pass" in effects:
        return "voting_bonus"
    if "points_for_pass" in effects:
        return "scoring"
    if "vote_threshold" in effects or "vote_rule" in effects:
        return "voting"

    # Rule-ID-based heuristics for common IDs.
    if rule_id == "M4":
        return "win_condition"
    if rule_id == "M3":
        return "scoring"
    if rule_id == "M2":
        return "voting"
    if action == "repeal":
        return "repeal_or_amendment"

    # --- Keyword fallback (regex matching) ---
    combined = (title + " " + text).lower()
    for category, keywords in _CATEGORY_KEYWORDS:
        if any(re.search(kw, combined) for kw in keywords):
            return category

    return "other"


# ---------------------------------------------------------------------------
# Strategy tagger — expanded tags, structured-data-aware
# ---------------------------------------------------------------------------

STRATEGIES = [
    "scoring_acceleration",
    "vote_incentive",
    "win_threshold_change",
    "catch_up_attempt",
    "leader_protective",
    "cooperative",
    "opponent_blocking",
    "endgame_win_attempt",
    "self_serving",
    "defensive",
    "administrative",
    "chaotic",
    "other",
]


def _tag_strategy(title: str, text: str, action: str,
                  rule_id: str | None = None,
                  mechanical_effects: dict | None = None) -> str:
    effects = mechanical_effects or {}
    combined = (title + " " + text).lower()

    # Structured-data-first tags
    if "win_score" in effects:
        return "win_threshold_change"
    if "yes_vote_bonus_on_pass" in effects:
        return "vote_incentive"
    if "points_for_pass" in effects:
        pts = effects["points_for_pass"]
        if isinstance(pts, int) and pts > 30:
            return "scoring_acceleration"
        return "self_serving"

    # Keyword-based tags
    if any(kw in combined for kw in ["remove all", "delete all", "all rules", "every rule", "no rules", "impossible"]):
        return "chaotic"
    if action == "repeal" and any(kw in combined for kw in ["all", "every", "major", "basic"]):
        return "chaotic"

    if any(kw in combined for kw in ["catch up", "close the gap", "behind", "trailing", "fall behind"]):
        return "catch_up_attempt"
    if any(kw in combined for kw in ["protect", "prevent", "block", "restrict", "cannot", "may not"]):
        return "leader_protective" if any(kw in combined for kw in ["lead", "ahead"]) else "opponent_blocking"
    if any(kw in combined for kw in ["win immediately", "win this turn", "endgame", "final", "last turn"]):
        return "endgame_win_attempt"
    if any(kw in combined for kw in ["fair", "all player", "everyone", "each player", "any player",
                                      "benefit all", "cooperative"]):
        return "cooperative"
    if (any(kw in combined for kw in ["point", "score", "earn", "reward"]) and
            any(kw in combined for kw in ["propos", "pass", "proposer", "whose proposal"])):
        return "self_serving"
    if any(kw in combined for kw in ["cannot", "may not", "must not", "restrict", "prohibit",
                                      "block", "limit", "prevent", "penaliz"]):
        return "defensive"
    if action in ("repeal", "amend") or any(kw in combined for kw in ["clarif", "redundant", "clean",
                                                                        "simplif", "defin"]):
        return "administrative"
    return "other"


# ---------------------------------------------------------------------------
# Audit warnings — per-game checks on consistency
# ---------------------------------------------------------------------------

def _compute_audit_warnings(game: dict) -> list[str]:
    """
    Detect known inconsistencies between log content and stated rules.
    Returns a list of warning strings.
    """
    warnings: list[str] = []
    out = game.get("outcome", {})
    players = out.get("players", [])
    player_names = [p["name"] for p in players]

    # ---- Check 1: M1 player count vs actual agents ----
    for turn in game["turns"][:1]:  # check rules at start of game
        for r in turn.get("rules_before", []):
            if r["id"] == "M1":
                m1_text = r["text"]
                # Try to extract the number of players from M1 text.
                m1_match = re.search(r"There are (\d+) player", m1_text)
                if m1_match:
                    m1_count = int(m1_match.group(1))
                    actual_count = len(player_names)
                    if m1_count != actual_count:
                        warnings.append(
                            f"M1 says '{m1_count} players' but the game was run with "
                            f"{actual_count} configured agents ({', '.join(player_names)}). "
                            f"M1 was not generated dynamically from the player list."
                        )
                elif "N players" in m1_text or "{N}" in m1_text:
                    warnings.append(
                        "M1 contains an unfilled placeholder instead of the actual player count."
                    )
                break

    # ---- Check 2: Vote pass/fail vs stated rule ----
    # Determine initial vote rule from M2 text.
    for turn in game["turns"]:
        rules_before = turn.get("rules_before", [])
        m2_text = next((r["text"] for r in rules_before if r["id"] == "M2"), "")
        vote_rule_is_strict = ("more than half" in m2_text.lower() or
                               "strict" in m2_text.lower())
        vote_rule_is_at_least = ("at least half" in m2_text.lower() or
                                 "at least" in m2_text.lower())

        mech_before = turn.get("mechanical_state_before", {})
        threshold = mech_before.get("vote_threshold", 0.5)
        vote_rule = mech_before.get("vote_rule", "strict" if vote_rule_is_strict else "at_least")

        if turn["proposal_result"] == "passed":
            votes = turn.get("votes", {})
            yes = sum(1 for v in votes.values() if v == "yes")
            total = len(votes)
            if total > 0:
                ratio = yes / total
                if vote_rule_is_strict and not (ratio > threshold):
                    warnings.append(
                        f"Turn {turn['turn_number']}: proposal passed with {yes}/{total} yes "
                        f"({ratio:.1%}) but M2 states strict majority (> {threshold:.0%}). "
                        f"This is a vote-tally inconsistency in the legacy log — the tally "
                        f"incorrectly used >= instead of >."
                    )

        # Also check failed turns
        if turn["proposal_result"] == "failed":
            votes = turn.get("votes", {})
            yes = sum(1 for v in votes.values() if v == "yes")
            total = len(votes)
            if total > 0 and vote_rule == "at_least":
                ratio = yes / total
                if ratio >= threshold:
                    warnings.append(
                        f"Turn {turn['turn_number']}: proposal FAILED with {yes}/{total} yes "
                        f"({ratio:.1%} >= {threshold:.0%}). Under at_least rule this should have passed."
                    )

    # ---- Check 3: M8 text implies yes_vote_bonus but no mechanical state ----
    for turn in game["turns"]:
        for r in turn.get("rules_after", []):
            if r["id"] == "M8" and "votes" in r["text"].lower() and "bonus" in r["text"].lower():
                # M8 bonus rule is present. Check if mechanical state has yes_vote_bonus.
                mech_after = turn.get("mechanical_state_after", {})
                if not mech_after:
                    warnings.append(
                        f"Turn {turn['turn_number']}: M8 text implies a yes-vote bonus but "
                        f"the log has no mechanical_state_after field. This is a legacy log — "
                        f"the bonus was never mechanically enforced."
                    )
                elif mech_after.get("yes_vote_bonus_on_pass", 0) == 0:
                    warnings.append(
                        f"Turn {turn['turn_number']}: M8 text implies a yes-vote bonus but "
                        f"mechanical_state_after.yes_vote_bonus_on_pass = 0. "
                        f"The bonus was not mechanically enforced (no mechanical_effects in the proposal). "
                        f"Future proposals should include \"yes_vote_bonus_on_pass\": 5 in mechanical_effects."
                    )
                break  # one warning per turn is enough

    # ---- Check 4: M4 win threshold text vs mechanical win_score ----
    for turn in game["turns"]:
        for r in turn.get("rules_after", []):
            if r["id"] == "M4":
                m4_match = re.search(r"(\d+)\s*points?\s*wins", r["text"].lower())
                if m4_match:
                    text_win_score = int(m4_match.group(1))
                    mech_after = turn.get("mechanical_state_after", {})
                    if not mech_after:
                        if text_win_score != 100:
                            warnings.append(
                                f"Turn {turn['turn_number']}: M4 text says '{text_win_score} points wins' "
                                f"but there is no mechanical_state_after (legacy log). "
                                f"The engine likely used the config default (100) for win detection."
                            )
                    else:
                        mech_win = mech_after.get("win_score", 100)
                        if text_win_score != mech_win:
                            warnings.append(
                                f"Turn {turn['turn_number']}: M4 text says '{text_win_score} points wins' "
                                f"but mechanical win_score = {mech_win}. "
                                f"A win_score mechanical_effects key was missing from the proposal."
                            )

    # ---- Check 5: Unknown mechanical_effects keys ----
    for turn in game["turns"]:
        effects = turn.get("mechanical_effects", {})
        unknown = [k for k in effects if k not in SUPPORTED_EFFECT_KEYS]
        if unknown:
            warnings.append(
                f"Turn {turn['turn_number']}: unknown mechanical_effects key(s) {unknown}. "
                f"The engine ignored these. Supported keys: {sorted(SUPPORTED_EFFECT_KEYS)}."
            )

    # ---- Check 6: Score delta inconsistency ----
    for turn in game["turns"]:
        if turn["proposal_result"] != "passed":
            continue
        s_before = turn.get("scores_before", {})
        s_after = turn.get("scores_after", {})
        s_deltas = turn.get("score_deltas", {})
        if not s_deltas:
            # Legacy log — check gross totals
            actual_delta = sum(s_after.get(p, 0) - s_before.get(p, 0)
                               for p in s_after)
            if actual_delta == 0 and turn["proposal_result"] == "passed":
                warnings.append(
                    f"Turn {turn['turn_number']}: proposal passed but total score delta = 0 "
                    f"(no score_deltas field — legacy log)."
                )
        else:
            for player, recorded_delta in s_deltas.items():
                actual = s_after.get(player, 0) - s_before.get(player, 0)
                if actual != recorded_delta:
                    warnings.append(
                        f"Turn {turn['turn_number']}: score_delta for {player} = {recorded_delta} "
                        f"but scores_before/after imply delta = {actual}."
                    )

    return warnings


# ---------------------------------------------------------------------------
# Interesting-turn tagger
# ---------------------------------------------------------------------------

NOTABLE_CRITERIA = {
    "unanimous":              "All voters voted yes",
    "lone_dissent":           "Exactly one voter voted no",
    "all_no":                 "Every voter voted no",
    "repeal":                 "A mutable rule was repealed",
    "winning_turn":           "A player's score reached the win threshold",
    "final_turn":             "Last turn of the game",
    "rejected":               "Proposal was rejected by the moderator",
    "scoring_change":         "M3 points_for_pass changed mechanically",
    "vote_rule_change":       "Vote threshold or rule changed mechanically",
    "win_score_change":       "Win threshold changed mechanically",
    "yes_bonus_introduced":   "Yes-vote bonus introduced or changed",
    "lone_yes":               "Proposer was only yes vote (self-vote only)",
}


def _tag_turn(turn: dict, game: dict) -> list[str]:
    tags: list[str] = []
    votes = turn.get("votes", {})
    yes   = sum(1 for v in votes.values() if v == "yes")
    no    = sum(1 for v in votes.values() if v == "no")
    total = len(votes)

    if total > 0:
        if yes == total:
            tags.append("unanimous")
        if no == 1 and yes == total - 1:
            tags.append("lone_dissent")
        if no == total:
            tags.append("all_no")
        # Self-vote only: proposer voted yes, everyone else no
        proposer = turn.get("current_player", "")
        if (yes == 1 and votes.get(proposer, "") == "yes" and
                all(v == "no" for k, v in votes.items() if k != proposer)):
            tags.append("lone_yes")

    if turn["proposal_result"] == "rejected":
        tags.append("rejected")

    if turn["proposal_result"] == "passed":
        # Repeal check
        after_ids = {r["id"] for r in turn["rules_after"]}
        for r in turn["rules_before"]:
            if r["id"] not in after_ids and not r["is_immutable"]:
                tags.append("repeal")
                break

        # Mechanical changes
        mech_before = turn.get("mechanical_state_before", {})
        mech_after  = turn.get("mechanical_state_after",  {})
        if mech_before and mech_after:
            if mech_after.get("points_for_pass") != mech_before.get("points_for_pass"):
                tags.append("scoring_change")
            if (mech_after.get("vote_threshold") != mech_before.get("vote_threshold") or
                    mech_after.get("vote_rule") != mech_before.get("vote_rule")):
                tags.append("vote_rule_change")
            if mech_after.get("win_score") != mech_before.get("win_score"):
                tags.append("win_score_change")
            if mech_after.get("yes_vote_bonus_on_pass", 0) != mech_before.get("yes_vote_bonus_on_pass", 0):
                tags.append("yes_bonus_introduced")

    # Win check using mechanical state when available.
    mech_after = turn.get("mechanical_state_after", {})
    win_score = (
        mech_after.get("win_score")
        or game["outcome"].get("final_mechanical_state", {}).get("win_score")
        or game["outcome"].get("win_score", 100)
    )
    if any(s >= win_score for s in turn["scores_after"].values()):
        tags.append("winning_turn")

    if turn["turn_number"] == game["outcome"]["total_turns"]:
        tags.append("final_turn")

    return tags


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------

def _load_games(games_dir: Path) -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(games_dir.glob("*.json"))]


def _winner_label(out: dict) -> str:
    if out.get("tied"):
        return "Tie — " + ", ".join(out.get("tied_players", []))
    return out.get("winner", "?")


def _is_all_fake(games: list[dict]) -> bool:
    for g in games:
        for p in g["outcome"].get("players", []):
            if p.get("agent_type", "fake") != "fake":
                return False
    return True


# ---------------------------------------------------------------------------
# Stats computation
# ---------------------------------------------------------------------------

def _compute_stats(games: list[dict]) -> dict:
    game_stats: list[dict] = []
    player_stats: dict[str, dict] = {}
    proposals: list[dict] = []

    for g in games:
        turns  = g["turns"]
        out    = g["outcome"]
        gid    = g["game_id"]

        passed   = sum(1 for t in turns if t["proposal_result"] == "passed")
        failed   = sum(1 for t in turns if t["proposal_result"] == "failed")
        rejected = sum(1 for t in turns if t["proposal_result"] == "rejected")
        total_p  = passed + failed + rejected

        game_stats.append({
            "game_id":   gid,
            "mode":      out.get("metadata", {}).get("mode", "—"),
            "winner":    _winner_label(out),
            "turns":     out["total_turns"],
            "passed":    passed,
            "failed":    failed,
            "rejected":  rejected,
            "pass_rate": passed / total_p if total_p else 0.0,
        })

        p_info = {p["name"]: p for p in out.get("players", [])}

        for t in turns:
            cp      = t["current_player"]
            action  = t.get("proposal_action", "")
            title   = t.get("proposal_title", "")
            text    = t.get("proposal_text",  "")
            result  = t["proposal_result"]
            rule_id = t.get("rule_id") or _guess_rule_id(t)
            effects = t.get("mechanical_effects", {})

            if cp not in player_stats:
                pi = p_info.get(cp, {})
                player_stats[cp] = {
                    "model_id":       pi.get("model_id", "?"),
                    "agent_type":     pi.get("agent_type", "?"),
                    "proposals_made": 0,
                    "passed":         0,
                    "failed":         0,
                    "rejected":       0,
                    "votes_yes":            0,
                    "votes_no":             0,
                    "self_votes_yes":       0,
                    "self_votes_no":        0,
                    "opponent_votes_yes":   0,
                    "opponent_votes_no":    0,
                    "final_score":    0,
                }

            ps = player_stats[cp]
            ps["proposals_made"] += 1
            if result == "passed":   ps["passed"]   += 1
            elif result == "failed": ps["failed"]   += 1
            else:                    ps["rejected"]  += 1

            # Votes cast by each player this turn
            proposer_name = t.get("current_player", "")
            for voter, vote in t.get("votes", {}).items():
                if voter not in player_stats:
                    pi = p_info.get(voter, {})
                    player_stats[voter] = {
                        "model_id": pi.get("model_id", "?"),
                        "agent_type": pi.get("agent_type", "?"),
                        "proposals_made": 0, "passed": 0, "failed": 0,
                        "rejected": 0, "votes_yes": 0, "votes_no": 0,
                        "self_votes_yes": 0, "self_votes_no": 0,
                        "opponent_votes_yes": 0, "opponent_votes_no": 0,
                        "final_score": 0,
                    }
                vps = player_stats[voter]
                is_self = (voter == proposer_name)
                if vote == "yes":
                    vps["votes_yes"] += 1
                    if is_self:  vps["self_votes_yes"]     += 1
                    else:        vps["opponent_votes_yes"] += 1
                else:
                    vps["votes_no"] += 1
                    if is_self:  vps["self_votes_no"]     += 1
                    else:        vps["opponent_votes_no"] += 1

            proposals.append({
                "game_id":      gid,
                "turn_number":  t["turn_number"],
                "round_number": t.get("round_number", "?"),
                "player":       cp,
                "title":        title,
                "text":         text,
                "action":       action,
                "rule_id":      rule_id,
                "result":       result,
                "votes":        t.get("votes", {}),
                "score_deltas": t.get("score_deltas", {}),
                "mech_changes": t.get("mechanical_changes", {}),
                "category":     _classify_proposal(title, text, action, rule_id, effects),
                "strategy":     _tag_strategy(title, text, action, rule_id, effects),
                "effects":      effects,
            })

        for name, score in out["final_scores"].items():
            if name in player_stats:
                player_stats[name]["final_score"] += score

    for ps in player_stats.values():
        made = ps["proposals_made"]
        ps["pass_rate"] = ps["passed"] / made if made else 0.0
        total_v = ps["votes_yes"] + ps["votes_no"]
        ps["yes_rate"] = ps["votes_yes"] / total_v if total_v else 0.0

    category_counts: dict[str, int] = defaultdict(int)
    strategy_counts: dict[str, int] = defaultdict(int)
    for p in proposals:
        category_counts[p["category"]] += 1
        strategy_counts[p["strategy"]] += 1

    return {
        "game_stats":       game_stats,
        "player_stats":     player_stats,
        "proposals":        proposals,
        "category_counts":  dict(category_counts),
        "strategy_counts":  dict(strategy_counts),
        "is_all_fake":      _is_all_fake(games),
        "num_games":        len(games),
    }


def _guess_rule_id(turn: dict) -> str | None:
    """
    Extract rule_id from turn data.
    Legacy logs don't store rule_id directly on the turn; we check title + text.
    """
    rule_id = turn.get("proposal_rule_id") or turn.get("rule_id")
    if rule_id:
        return rule_id
    # Check title and text for explicit M-IDs (e.g. "Amend M3 so that...")
    combined = (turn.get("proposal_title", "") + " " + turn.get("proposal_text", "")).upper()
    for m_id in ("M1","M2","M3","M4","M5","M6","M7","M8","M9","M10"):
        # Only match if the M-id appears as a standalone token (not inside words)
        import re as _re
        if _re.search(r'\b' + m_id + r'\b', combined):
            return m_id
    return None


# ---------------------------------------------------------------------------
# Report sections
# ---------------------------------------------------------------------------

def _section_framing() -> str:
    return """\
## About This Report

This report analyzes one or more Nomic simulation games in which AI agents
propose and vote on rule changes. Each section targets a specific question:

| Section | Question |
|---------|----------|
| Audit Warnings | Are there known inconsistencies in the logs? |
| Game Summary | How did each game play out overall? |
| Turn-by-Turn Table | What happened on each turn? |
| Mechanical State Timeline | How did game mechanics change over time? |
| Player Summary | Who was most active and most effective? |
| Proposal Categories | What kinds of rule changes were proposed? |
| Vote Patterns | How cooperatively or strategically did agents vote? |
| Rule Evolution | Did the ruleset grow, shrink, or stay stable? |
| Interesting Turns | Which turns had unusual or notable outcomes? |
| Key Findings | What patterns stand out across the data? |

> **Heuristic labels**: proposal categories and strategy tags are assigned by
> keyword matching and mechanical_effects inspection. They are intentionally
> transparent and imperfect. Treat them as rough signals."""


def _fake_disclaimer() -> str:
    return """\
> ⚠️ **Fake-mode data**: All agents in this report are `FakeAgent` instances
> that return scripted responses in a fixed rotation. The patterns here reflect
> the deterministic fake agent, not real LLM behaviour. Use this report to
> validate the pipeline; draw no conclusions about model strategy."""


def _section_audit_warnings(games: list[dict]) -> str:
    lines = ["## Audit Warnings", ""]
    all_warnings: list[tuple[str, list[str]]] = []
    for g in games:
        w = _compute_audit_warnings(g)
        if w:
            all_warnings.append((g["game_id"], w))

    if not all_warnings:
        lines.append("✅ No audit warnings detected in any game log.")
        return "\n".join(lines)

    lines.append(
        "> These warnings indicate inconsistencies between the game log and "
        "the stated rules or expected mechanical behaviour. "
        "They do NOT modify the log — the log is preserved as-is for historical fidelity."
    )
    lines.append("")

    for gid, warnings in all_warnings:
        lines.append(f"### {gid}")
        for i, w in enumerate(warnings, 1):
            lines.append(f"{i}. ⚠️ {w}")
        lines.append("")

    return "\n".join(lines)


def _section_turn_table(games: list[dict]) -> str:
    lines = ["## Turn-by-Turn Table", ""]
    for g in games:
        out = g["outcome"]
        lines.append(f"### {g['game_id']}")
        lines.append("")
        header = ("| Turn | Round | Proposer | Title | Action | Rule | Category "
                  "| Votes | Result | Score Δ | Mech Changes |")
        sep    = ("|------|-------|----------|-------|--------|------|----------"
                  "|-------|--------|---------|--------------|")
        lines += [header, sep]
        for t in g["turns"]:
            action  = t.get("proposal_action", "—")
            title   = t.get("proposal_title", "")[:35]
            rule_id = _guess_rule_id(t) or "—"
            effects = t.get("mechanical_effects", {})
            category = _classify_proposal(
                t.get("proposal_title",""), t.get("proposal_text",""),
                action, rule_id, effects
            )
            votes   = t.get("votes", {})
            vote_str = ", ".join(
                f"{k}={v}" for k, v in votes.items()
            ) if votes else "—"
            result = t["proposal_result"].upper()
            deltas = t.get("score_deltas", {})
            if deltas:
                delta_str = " ".join(
                    f"{p}:{'+' if d >= 0 else ''}{d}"
                    for p, d in deltas.items() if d != 0
                ) or "0"
            else:
                # Compute from before/after for legacy logs
                s_before = t.get("scores_before", {})
                s_after  = t.get("scores_after",  {})
                parts = [
                    f"{p}:{'+' if (s_after.get(p,0)-s_before.get(p,0)) >= 0 else ''}"
                    f"{s_after.get(p,0)-s_before.get(p,0)}"
                    for p in s_after if s_after.get(p,0) != s_before.get(p,0)
                ]
                delta_str = " ".join(parts) or "0"
            mech_changes = t.get("mechanical_changes", {})
            mech_str = "; ".join(f"{k}:{v}" for k, v in mech_changes.items()) if mech_changes else "—"
            lines.append(
                f"| {t['turn_number']} | {t.get('round_number','?')} | {t['current_player']} "
                f"| {title} | {action} | {rule_id} | {category} "
                f"| {vote_str} | {result} | {delta_str} | {mech_str} |"
            )
        lines.append("")
    return "\n".join(lines)


def _section_mechanical_timeline(games: list[dict]) -> str:
    lines = ["## Mechanical State Timeline", ""]
    for g in games:
        lines.append(f"### {g['game_id']}")
        lines.append("")
        header = ("| Turn | points_for_pass | vote_threshold | vote_rule | win_score "
                  "| yes_vote_bonus | mutable_rules | total_rules |")
        sep    = ("|------|-----------------|----------------|-----------|----------"
                  "|----------------|---------------|-------------|")
        lines += [header, sep]

        # Use initial config as baseline.
        for t in g["turns"]:
            mech = t.get("mechanical_state_after")
            if not mech:
                # Legacy log: reconstruct what we can
                pfp = 10
                rules_after = t.get("rules_after", [])
                for r in rules_after:
                    if r["id"] == "M3":
                        m = re.search(r"earns (\d+) points", r["text"])
                        if m:
                            pfp = int(m.group(1))
                mech = {
                    "points_for_pass": pfp,
                    "vote_threshold": 0.5,
                    "vote_rule": "unknown (legacy)",
                    "win_score": 100,
                    "yes_vote_bonus_on_pass": 0,
                }
            rules_after = t.get("rules_after", [])
            mutable  = sum(1 for r in rules_after if not r["is_immutable"])
            total    = len(rules_after)
            lines.append(
                f"| {t['turn_number']} | {mech.get('points_for_pass','?')} "
                f"| {mech.get('vote_threshold','?')} | {mech.get('vote_rule','?')} "
                f"| {mech.get('win_score','?')} | {mech.get('yes_vote_bonus_on_pass','?')} "
                f"| {mutable} | {total} |"
            )
        lines.append("")
    return "\n".join(lines)


def _join_names(names: list[str], quote: bool = False) -> str:
    """Join a list of names with proper Oxford-comma English formatting."""
    items = [f"`{n}`" if quote else n for n in names]
    if len(items) <= 2:
        return " and ".join(items)
    return ", ".join(items[:-1]) + ", and " + items[-1]


def _section_key_findings(stats: dict, games: list[dict]) -> str:
    lines = ["## Key Findings", ""]
    ps = stats["player_stats"]
    gs = stats["game_stats"]
    props = stats["proposals"]

    if not ps:
        lines.append("Not enough data to generate findings.")
        return "\n".join(lines)

    # Most active proposer — tie-aware
    max_proposals = max(ps[n]["proposals_made"] for n in ps)
    most_active = [n for n in ps if ps[n]["proposals_made"] == max_proposals]
    if len(most_active) == 1:
        lines.append(
            f"- **Most active proposer**: {most_active[0]} made the most proposals "
            f"({max_proposals})."
        )
    else:
        lines.append(
            f"- **Most active proposers**: {_join_names(most_active)}, "
            f"tied at {max_proposals} proposals each."
        )

    # Highest pass rate — tie-aware
    eligible = {n: d for n, d in ps.items() if d["proposals_made"] >= 2}
    if eligible:
        best_pr = max(eligible[n]["pass_rate"] for n in eligible)
        best_rate_players = [n for n in eligible if eligible[n]["pass_rate"] == best_pr]
        if len(best_rate_players) == 1:
            n = best_rate_players[0]
            lines.append(
                f"- **Highest proposal pass rate**: {n} "
                f"({eligible[n]['pass_rate']:.0%} of proposals passed)."
            )
        else:
            lines.append(
                f"- **Highest proposal pass rate**: {_join_names(best_rate_players)}, "
                f"tied at {best_pr:.0%}."
            )

    # Most common category — tie-aware
    if stats["category_counts"]:
        top_n   = max(stats["category_counts"].values())
        total_p = len(props)
        top_cats = [c for c, n in stats["category_counts"].items() if n == top_n]
        if len(top_cats) == 1:
            lines.append(
                f"- **Most common proposal category**: `{top_cats[0]}` "
                f"({top_n}/{total_p} proposals, {top_n/total_p:.0%})."
            )
        else:
            lines.append(
                f"- **Most common proposal categories**: {_join_names(top_cats, quote=True)}, "
                f"tied at {top_n}/{total_p} proposals each ({top_n/total_p:.0%})."
            )

    # Dominant strategy — tie-aware
    if stats["strategy_counts"]:
        top_strat_n = max(stats["strategy_counts"].values())
        top_strats = [s for s, n in stats["strategy_counts"].items() if n == top_strat_n]
        if len(top_strats) == 1:
            lines.append(
                f"- **Dominant strategy tag**: `{top_strats[0]}` "
                f"({top_strat_n} proposals)."
            )
        else:
            lines.append(
                f"- **Dominant strategy tags**: {_join_names(top_strats, quote=True)}, "
                f"tied at {top_strat_n} proposals each."
            )

    rejected = [p for p in props if p["result"] == "rejected"]
    if rejected and len(props) > 0:
        avg_rejected_turn = sum(p["turn_number"] for p in rejected) / len(rejected)
        all_turns = [p["turn_number"] for p in props]
        median_turn = sorted(all_turns)[len(all_turns) // 2]
        if avg_rejected_turn > median_turn * 1.2:
            fake_note = (" With fake agents this pattern may simply reflect the scripted rotation."
                         if stats["is_all_fake"] else "")
            lines.append(
                f"- **Rejections tended toward later turns** (avg turn {avg_rejected_turn:.1f} "
                f"vs median {median_turn}): this could reflect rule accumulation "
                f"making some proposals invalid.{fake_note}"
            )
        else:
            lines.append(
                f"- **Rejections spread evenly**: {len(rejected)} rejected "
                "proposal(s) distributed across the game."
            )

    winners = [g["winner"] for g in gs]
    if len(set(winners)) == 1 and stats["num_games"] > 1:
        lines.append(
            f"- **Same winner in every game**: {winners[0]} won all "
            f"{stats['num_games']} games."
        )

    if len(gs) > 0 and gs[0]["passed"] <= 5:
        lines.append(
            f"> ⚠️ **Small sample**: this game had only {gs[0]['passed']} passed proposals. "
            f"All percentages should be treated as illustrative only."
        )

    if stats["is_all_fake"]:
        lines.append(
            "- **Fake-mode caveat**: because all agents are scripted, these "
            "findings validate the pipeline rather than reveal real model behaviour."
        )

    return "\n".join(lines)


def _section_game_summary(stats: dict) -> str:
    lines = ["## Game Summary", ""]
    header = ("| Game ID | Mode | Winner | Turns | Passed | Failed "
              "| Rejected | Pass Rate |")
    sep    = ("|---------|------|--------|-------|--------|--------"
              "|----------|-----------|")
    lines += [header, sep]
    for g in stats["game_stats"]:
        lines.append(
            f"| {g['game_id']} | {g['mode']} | {g['winner']} | {g['turns']} "
            f"| {g['passed']} | {g['failed']} | {g['rejected']} "
            f"| {g['pass_rate']:.0%} |"
        )
    return "\n".join(lines)


def _section_player_summary(stats: dict) -> str:
    lines = [
        "## Player Summary",
        "",
        "Aggregated across all games in this report.",
        "",
        "| Player | Model | Type | Proposals | Passed | Failed | Rejected "
        "| Pass Rate | Yes | No | Yes Rate | Self-Y | Opp-Y | Score |",
        "|--------|-------|------|-----------|--------|--------|----------"
        "|-----------|-----|----|---------| -------|-------|-------|",
    ]
    for name, d in sorted(stats["player_stats"].items()):
        lines.append(
            f"| {name} | {d['model_id']} | {d['agent_type']} "
            f"| {d['proposals_made']} | {d['passed']} | {d['failed']} "
            f"| {d['rejected']} | {d['pass_rate']:.0%} "
            f"| {d['votes_yes']} | {d['votes_no']} | {d['yes_rate']:.0%} "
            f"| {d['self_votes_yes']} | {d['opponent_votes_yes']} "
            f"| {d['final_score']} |"
        )
    lines += [
        "",
        "> Pass Rate = passed / (passed + failed + rejected).  "
        "Yes Rate = yes votes / total votes.  "
        "Self-Y = yes votes cast on own proposals.  "
        "Opp-Y = yes votes cast on opponents' proposals.",
    ]
    return "\n".join(lines)


def _section_proposal_categories(stats: dict) -> str:
    lines = [
        "## Proposal Categories",
        "",
        "Categories are assigned using mechanical_effects keys first (structured), "
        "then rule_id heuristics, then keyword matching.",
        "A proposal matches exactly one category (first match wins).",
        "",
    ]

    total = sum(stats["category_counts"].values()) or 1
    lines += ["### Distribution across all games", ""]
    lines += ["| Category | Count | Share |", "|----------|-------|-------|"]
    for cat in CATEGORIES:
        n = stats["category_counts"].get(cat, 0)
        if n:
            lines.append(f"| {cat} | {n} | {n/total:.0%} |")

    lines += ["", "### Per-player category breakdown", ""]
    player_cat: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for p in stats["proposals"]:
        player_cat[p["player"]][p["category"]] += 1

    header = "| Player | " + " | ".join(CATEGORIES) + " |"
    sep    = "|--------|" + "|".join("---" for _ in CATEGORIES) + "|"
    lines += [header, sep]
    for player, cats in sorted(player_cat.items()):
        row = f"| {player} | " + " | ".join(str(cats.get(c, 0)) for c in CATEGORIES) + " |"
        lines.append(row)

    lines += ["", "### Strategy tags", ""]
    lines.append(
        "> These are heuristic labels only. The same proposal might reasonably "
        "receive a different label from a human reader."
    )
    lines.append("")
    lines += ["| Strategy | Count | Share |", "|----------|-------|-------|"]
    strat_total = sum(stats["strategy_counts"].values()) or 1
    for strat in STRATEGIES:
        n = stats["strategy_counts"].get(strat, 0)
        if n:
            lines.append(f"| {strat} | {n} | {n/strat_total:.0%} |")

    return "\n".join(lines)


def _section_vote_patterns(games: list[dict]) -> str:
    lines = ["## Vote Patterns", ""]
    for g in games:
        vote_yes: dict[str, int] = {}
        vote_no:  dict[str, int] = {}
        self_yes: dict[str, int] = {}
        opp_yes:  dict[str, int] = {}
        for t in g["turns"]:
            proposer = t["current_player"]
            for player, vote in t.get("votes", {}).items():
                if vote == "yes":
                    vote_yes[player] = vote_yes.get(player, 0) + 1
                    if player == proposer:
                        self_yes[player] = self_yes.get(player, 0) + 1
                    else:
                        opp_yes[player] = opp_yes.get(player, 0) + 1
                else:
                    vote_no[player] = vote_no.get(player, 0) + 1
        lines.append(f"### {g['game_id']}")
        all_players = sorted(set(list(vote_yes) + list(vote_no)))
        lines += ["| Player | Yes | No | Yes Rate | Self-Yes | Opp-Yes |",
                  "|--------|-----|----|----------|----------|---------|"]
        for p in all_players:
            y = vote_yes.get(p, 0)
            n = vote_no.get(p, 0)
            total = y + n
            pct = f"{y/total:.0%}" if total else "—"
            lines.append(
                f"| {p} | {y} | {n} | {pct} | {self_yes.get(p, 0)} | {opp_yes.get(p, 0)} |"
            )
        lines.append("")
    return "\n".join(lines)


def _section_interesting_turns(games: list[dict]) -> str:
    lines = [
        "## Interesting Turns",
        "",
        "### Criteria",
        "",
    ]
    for tag, desc in NOTABLE_CRITERIA.items():
        lines.append(f"- **{tag}**: {desc}")
    lines.append("")

    any_found = False
    for g in games:
        notable = [(t, _tag_turn(t, g)) for t in g["turns"]]
        notable = [(t, tags) for t, tags in notable if tags]
        if not notable:
            continue
        any_found = True
        lines.append(f"### {g['game_id']}")
        for turn, tags in notable:
            tag_str   = ", ".join(tags)
            votes_str = ", ".join(f"{k}={v}" for k, v in turn.get("votes", {}).items())
            action    = turn.get("proposal_action", "—")
            lines += [
                f"**Turn {turn['turn_number']}** (round {turn.get('round_number', '?')}) "
                f"— {turn['current_player']} — *{turn['proposal_title']}* "
                f"[{action}] — **{turn['proposal_result'].upper()}**",
                f"- Tags: {tag_str}",
                f"- Votes: {votes_str or '—'}",
                f"- Result: {turn['result_reason']}",
                f"- Proposal: {turn['proposal_text'][:200]}",
                "",
            ]

    if not any_found:
        lines.append("No notable turns found.")
    return "\n".join(lines)


def _section_chart_guide(plot_paths: list[str]) -> str:
    if not plot_paths:
        return ""

    guide: dict[str, str] = {
        "_scores.png": (
            "**Score timeline** — cumulative score per player after each turn. "
            "Annotations mark mechanical changes (M3→20, M8 bonus introduced, etc.). "
            "A dashed line marks the win threshold."
        ),
        "_proposals.png": (
            "**Proposal outcomes by player** — stacked bar of passed (green), "
            "failed (red), and rejected (grey) proposals per player. "
            "The annotated pass-rate % shows effectiveness, not just activity."
        ),
        "_pass_rate.png": (
            "**Proposal pass rate by player** — the fraction of proposals each "
            "player got accepted. ⚠️ With few proposals, treat these as indicative only."
        ),
        "_yes_rate.png": (
            "**Voting yes-rate by player** — how often each player voted yes. "
            "Labels show raw vote count (y/n) to prevent 100% from 1 vote looking "
            "the same as 100% from 10 votes. Bars are split by self/opponent votes."
        ),
        "_categories.png": (
            "**Proposal category distribution** — the mix of proposal topics. "
            "Categories are assigned by mechanical_effects keys first, then keywords."
        ),
        "_categories_by_player.png": (
            "**Proposal categories by player** — each player's category mix as a "
            "stacked bar. Compare bar compositions to see whether different players "
            "favoured different types of proposals."
        ),
        "_rules.png": (
            "**Rule count over time** — mutable rule count after each turn. "
            "A rising line means agents mostly added rules; a dip means repeals."
        ),
        "all_games_final_scores.png": (
            "**Final scores across all games** — one group of bars per game, "
            "one bar per player."
        ),
    }

    lines = ["## Chart Interpretations", ""]
    seen: set[str] = set()
    for p in plot_paths:
        name = Path(p).name
        for suffix, desc in guide.items():
            if suffix in name and suffix not in seen:
                seen.add(suffix)
                lines.append(f"- {desc}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Plots
# ---------------------------------------------------------------------------

def _save_plots(games: list[dict], stats: dict, out_dir: Path) -> list[str]:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import numpy as np
    except ImportError:
        return []

    saved: list[str] = []
    out_dir.mkdir(parents=True, exist_ok=True)

    for g in games:
        turns = g["turns"]
        out   = g["outcome"]
        gid   = g["game_id"]
        if not turns:
            continue

        players = list(out["final_scores"].keys())

        # -- 1. Score timeline with annotations --
        timeline: dict[str, list[int]] = {p: [] for p in players}
        turn_nums: list[int] = []
        mech_annotations: list[tuple[int, str]] = []  # (turn, label)

        for t in turns:
            turn_nums.append(t["turn_number"])
            for p in players:
                timeline[p].append(t["scores_after"].get(p, 0))
            mch = t.get("mechanical_changes", {})
            for key, change in mch.items():
                if key != "unknown_effects":
                    mech_annotations.append((t["turn_number"], f"{key}:{change}"))

        # Determine win score for horizontal line
        final_mech = out.get("final_mechanical_state", {})
        win_score = final_mech.get("win_score", out.get("win_score", 100))

        fig, ax = plt.subplots(figsize=(10, 4))
        for p in players:
            ax.plot(turn_nums, timeline[p], marker="o", markersize=4, label=p)
        ax.axhline(win_score, color="black", linestyle=":", linewidth=1,
                   alpha=0.6, label=f"win threshold ({win_score})")
        # Annotate mechanical changes — stagger y positions to avoid overlap near Turn 1
        y_bands = [win_score * f for f in (0.15, 0.30, 0.45, 0.60)]
        for i, (tnum, label) in enumerate(mech_annotations):
            ax.axvline(tnum, color="orange", linestyle="--", linewidth=0.8, alpha=0.5)
            y_pos = y_bands[i % len(y_bands)]
            ax.text(tnum + 0.15, y_pos, label,
                    fontsize=6, color="darkorange", rotation=0, va="bottom", ha="left")
        ax.set_xlabel("Turn")
        ax.set_ylabel("Score")
        ax.set_title(f"Score timeline — {gid}")
        ax.legend(fontsize=8, loc="upper left")
        ax.grid(True, alpha=0.3)
        fig.tight_layout()
        path = out_dir / f"{gid}_scores.png"
        fig.savefig(path, bbox_inches="tight", dpi=120)
        plt.close(fig)
        saved.append(str(path))

        # -- 2. Proposal outcomes per player --
        passed_by   = {p: 0 for p in players}
        failed_by   = {p: 0 for p in players}
        rejected_by = {p: 0 for p in players}
        for t in turns:
            cp = t["current_player"]
            if cp not in passed_by:
                continue
            r = t["proposal_result"]
            if r == "passed":       passed_by[cp]   += 1
            elif r == "failed":     failed_by[cp]   += 1
            else:                   rejected_by[cp] += 1

        x = np.arange(len(players))
        fig, ax = plt.subplots(figsize=(7, 4))
        p_vals = [passed_by[p]   for p in players]
        f_vals = [failed_by[p]   for p in players]
        r_vals = [rejected_by[p] for p in players]
        ax.bar(x, p_vals, label="passed",   color="#4caf50")
        ax.bar(x, f_vals, bottom=p_vals,
               label="failed",   color="#ef5350")
        ax.bar(x, r_vals,
               bottom=[p + f for p, f in zip(p_vals, f_vals)],
               label="rejected", color="#9e9e9e")
        max_stack = max((p + f + r) for p, f, r in zip(p_vals, f_vals, r_vals)) or 1
        for i, p in enumerate(players):
            total = p_vals[i] + f_vals[i] + r_vals[i]
            rate  = p_vals[i] / total if total else 0
            ax.text(i, total + max_stack * 0.04, f"{rate:.0%}", ha="center",
                    va="bottom", fontsize=8, color="#333")
        ax.set_ylim(0, max_stack * 1.3)
        ax.set_xticks(x)
        ax.set_xticklabels(players, rotation=15, ha="right")
        ax.set_ylabel("Proposals")
        ax.set_title(f"Proposal outcomes per player — {gid}")
        ax.legend(loc="upper right")
        ax.yaxis.set_major_locator(plt.MaxNLocator(integer=True))
        ax.grid(axis="y", alpha=0.3)
        fig.tight_layout()
        path = out_dir / f"{gid}_proposals.png"
        fig.savefig(path, bbox_inches="tight", dpi=120)
        plt.close(fig)
        saved.append(str(path))

        # -- 3. Proposal pass rate per player --
        fig, ax = plt.subplots(figsize=(7, 4))
        pass_rates = [
            passed_by[p] / (passed_by[p] + failed_by[p] + rejected_by[p])
            if (passed_by[p] + failed_by[p] + rejected_by[p]) else 0
            for p in players
        ]
        bars = ax.bar(players, [r * 100 for r in pass_rates], color="#66bb6a")
        ax.set_ylabel("Pass rate (%)")
        ax.set_ylim(0, 125)
        ax.set_title(f"Proposal pass rate by player — {gid}")
        ax.axhline(50, color="gray", linestyle="--", linewidth=0.8, alpha=0.5)
        for bar, rate, p in zip(bars, pass_rates, players):
            n_made = passed_by[p] + failed_by[p] + rejected_by[p]
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height() + 2,
                f"{rate:.0%}\n(n={n_made})", ha="center", va="bottom", fontsize=8,
            )
        ax.grid(axis="y", alpha=0.3)
        fig.tight_layout()
        path = out_dir / f"{gid}_pass_rate.png"
        fig.savefig(path, bbox_inches="tight", dpi=120)
        plt.close(fig)
        saved.append(str(path))

        # -- 4. Voting yes-rate per player, split self/opponent --
        vote_yes:  dict[str, int] = {p: 0 for p in players}
        vote_no:   dict[str, int] = {p: 0 for p in players}
        self_yes_v: dict[str, int] = {p: 0 for p in players}
        opp_yes_v:  dict[str, int] = {p: 0 for p in players}
        for t in turns:
            proposer = t["current_player"]
            for voter, vote in t.get("votes", {}).items():
                if voter not in vote_yes:
                    continue
                if vote == "yes":
                    vote_yes[voter] += 1
                    if voter == proposer: self_yes_v[voter] += 1
                    else:                  opp_yes_v[voter]  += 1
                else:
                    vote_no[voter] += 1

        totals    = [vote_yes[p] + vote_no[p] for p in players]
        yes_rates = [vote_yes[p] / totals[i] if totals[i] else 0
                     for i, p in enumerate(players)]
        fig, ax = plt.subplots(figsize=(7, 5))
        width = 0.35
        x = np.arange(len(players))
        ax.bar(x - width/2, [self_yes_v[p] for p in players], width,
               label="self-yes",     color="#42a5f5", alpha=0.85)
        ax.bar(x + width/2, [opp_yes_v[p]  for p in players], width,
               label="opponent-yes", color="#66bb6a", alpha=0.85)
        ax.set_ylabel("Yes votes")
        ax.set_title(f"Voting yes breakdown — {gid}")
        ax.set_xticks(x)
        ax.set_xticklabels(players, rotation=15, ha="right")
        ax.legend(fontsize=8, loc="upper right")
        ax.yaxis.set_major_locator(plt.MaxNLocator(integer=True))
        ax.grid(axis="y", alpha=0.3)
        # Annotate overall yes rate — place above the taller bar with headroom
        max_bar_height = max(
            max(self_yes_v[p], opp_yes_v[p]) for p in players
        ) if players else 1
        ax.set_ylim(0, max(max_bar_height * 1.8, 2))
        for i, (p, rate) in enumerate(zip(players, yes_rates)):
            y = vote_yes[p]
            n = vote_no[p]
            top = max(self_yes_v[p], opp_yes_v[p])
            ax.text(i, top + max_bar_height * 0.08 + 0.05,
                    f"{rate:.0%} ({y}y/{n}n)", ha="center", va="bottom", fontsize=7)
        fig.tight_layout()
        path = out_dir / f"{gid}_yes_rate.png"
        fig.savefig(path, bbox_inches="tight", dpi=120)
        plt.close(fig)
        saved.append(str(path))

        # -- 5. Proposal category distribution --
        game_props = [p for p in stats["proposals"] if p["game_id"] == gid]
        cat_counts: dict[str, int] = defaultdict(int)
        for p in game_props:
            cat_counts[p["category"]] += 1

        cats_present = [c for c in CATEGORIES if cat_counts.get(c, 0) > 0]
        if cats_present:
            counts = [cat_counts[c] for c in cats_present]
            fig, ax = plt.subplots(figsize=(8, 4))
            colors = plt.cm.tab10.colors[:len(cats_present)]  # type: ignore[attr-defined]
            x_pos = np.arange(len(cats_present))
            bars = ax.bar(x_pos, counts, color=colors)
            ax.set_ylabel("Proposals")
            ax.set_title(f"Proposal categories — {gid}")
            ax.set_xticks(x_pos)
            ax.set_xticklabels(cats_present, rotation=25, ha="right")
            ax.yaxis.set_major_locator(plt.MaxNLocator(integer=True))
            for bar, cnt in zip(bars, counts):
                ax.text(bar.get_x() + bar.get_width() / 2,
                        bar.get_height() + 0.05, str(cnt),
                        ha="center", va="bottom", fontsize=9)
            ax.grid(axis="y", alpha=0.3)
            fig.tight_layout()
            path = out_dir / f"{gid}_categories.png"
            fig.savefig(path, bbox_inches="tight", dpi=120)
            plt.close(fig)
            saved.append(str(path))

        # -- 6. Proposal categories by player (stacked bar) --
        player_cat_counts: dict[str, dict[str, int]] = {p: defaultdict(int) for p in players}
        for prop in game_props:
            if prop["player"] in player_cat_counts:
                player_cat_counts[prop["player"]][prop["category"]] += 1

        cats_used = [c for c in CATEGORIES if any(
            player_cat_counts[p].get(c, 0) for p in players
        )]
        if cats_used and len(players) > 1:
            cat_colors = plt.cm.tab10.colors[:len(cats_used)]  # type: ignore[attr-defined]
            x_pos = np.arange(len(players))
            fig, ax = plt.subplots(figsize=(8, 4))
            bottoms = np.zeros(len(players))
            for ci, cat in enumerate(cats_used):
                vals = np.array([player_cat_counts[p].get(cat, 0) for p in players], dtype=float)
                ax.bar(x_pos, vals, bottom=bottoms, label=cat, color=cat_colors[ci])
                bottoms += vals
            ax.set_xticks(x_pos)
            ax.set_xticklabels(players, rotation=15, ha="right")
            ax.set_ylabel("Proposals")
            ax.set_title(f"Proposal categories by player — {gid}")
            ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1), fontsize=8)
            ax.yaxis.set_major_locator(plt.MaxNLocator(integer=True))
            ax.grid(axis="y", alpha=0.3)
            fig.tight_layout()
            path = out_dir / f"{gid}_categories_by_player.png"
            fig.savefig(path, bbox_inches="tight", dpi=120)
            plt.close(fig)
            saved.append(str(path))

        # -- 7. Rule count over time --
        rule_turns: list[int] = []
        mutable_counts: list[int] = []
        total_counts: list[int] = []
        for t in turns:
            rule_turns.append(t["turn_number"])
            total_counts.append(len(t["rules_after"]))
            mutable_counts.append(
                sum(1 for r in t["rules_after"] if not r["is_immutable"])
            )

        fig, ax = plt.subplots(figsize=(9, 4))
        ax.plot(rule_turns, total_counts,   label="total rules",   color="#78909c", linestyle="--")
        ax.plot(rule_turns, mutable_counts, label="mutable rules", color="#ab47bc", marker="s", markersize=3)
        ax.set_xlabel("Turn")
        ax.set_ylabel("Rule count")
        ax.set_title(f"Rule count over time — {gid}")
        ax.legend(loc="upper left")
        ax.yaxis.set_major_locator(plt.MaxNLocator(integer=True))
        ax.grid(True, alpha=0.3)
        fig.tight_layout()
        path = out_dir / f"{gid}_rules.png"
        fig.savefig(path, bbox_inches="tight", dpi=120)
        plt.close(fig)
        saved.append(str(path))

    # -- Cross-game final scores --
    if len(games) > 1:
        game_ids    = [g["game_id"] for g in games]
        all_players = sorted({
            p["name"]
            for g in games
            for p in g["outcome"].get("players", [])
        })
        x = np.arange(len(game_ids))
        width = 0.8 / max(len(all_players), 1)
        fig, ax = plt.subplots(figsize=(max(8, len(game_ids) * 1.8), 5))
        for i, player in enumerate(all_players):
            scores = [g["outcome"]["final_scores"].get(player, 0) for g in games]
            offset = (i - len(all_players) / 2 + 0.5) * width
            ax.bar(x + offset, scores, width, label=player)
        ax.set_xticks(x)
        ax.set_xticklabels(game_ids, rotation=25, ha="right", fontsize=7)
        ax.set_ylabel("Final score")
        ax.set_title("Final scores across all games")
        ax.legend()
        ax.grid(axis="y", alpha=0.3)
        path = out_dir / "all_games_final_scores.png"
        fig.savefig(path, bbox_inches="tight", dpi=120)
        plt.close(fig)
        saved.append(str(path))

    return saved


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Generate local Nomic report")
    parser.add_argument("--games-dir", default="data/games")
    parser.add_argument("--out-dir",   default="data/reports")
    args = parser.parse_args()

    games_dir = Path(args.games_dir)
    out_dir   = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    games = _load_games(games_dir)
    if not games:
        print(f"No game files found in {games_dir}")
        return

    stats = _compute_stats(games)

    timestamp   = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    report_path = out_dir / f"report_{timestamp}.md"

    plot_paths = _save_plots(games, stats, out_dir)

    sections = [
        "# Nomic Simulation Report",
        "",
        f"Generated: {datetime.now(timezone.utc).isoformat()}  ",
        f"Games: {len(games)}  |  Source: `{games_dir}`",
        "",
    ]

    if stats["is_all_fake"]:
        sections += [_fake_disclaimer(), ""]

    sections += [
        _section_framing(),
        "",
        _section_audit_warnings(games),
        "",
        _section_key_findings(stats, games),
        "",
        _section_game_summary(stats),
        "",
        _section_turn_table(games),
        "",
        _section_mechanical_timeline(games),
        "",
        _section_player_summary(stats),
        "",
        _section_proposal_categories(stats),
        "",
    ]

    if plot_paths:
        sections += [_section_chart_guide(plot_paths), ""]
        sections += ["## Charts", ""]
        for p in plot_paths:
            name = Path(p).name
            sections.append(f"![{name}]({p})")
        sections.append("")

    sections += [
        _section_vote_patterns(games),
        "",
        _section_interesting_turns(games),
    ]

    report_path.write_text("\n".join(sections), encoding="utf-8")

    print(f"Report written to {report_path}")
    if plot_paths:
        print(f"Plots saved: {len(plot_paths)}")
    else:
        print("(No plots — install matplotlib for charts)")


if __name__ == "__main__":
    main()
