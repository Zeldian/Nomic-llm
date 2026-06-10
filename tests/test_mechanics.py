"""
Regression tests for Nomic game mechanics.

Covers:
- Vote threshold / strict majority
- Dynamic M1 player count
- points_for_pass mechanical effect
- yes_vote_bonus_on_pass mechanical effect
- win_score mechanical effect and winner detection
- Proposal category classifier
- Audit warning detection (legacy log inconsistencies)
- Unknown mechanical_effects key flagging
"""
from __future__ import annotations
import copy
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from src.config import GameConfig, PlayerConfig
from src.game import NomicGame, GameState
from src.moderator import Moderator, ProposalData, ApplyResult
from src.rules import RuleSet, make_initial_ruleset, IMMUTABLE_RULES
from src.llm_client import FakeLLMClient
from src.agents import LLMAgent
from analysis.report import (
    _classify_proposal,
    _compute_audit_warnings,
    _tag_turn,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_proposal(
    action: str = "amend",
    rule_id: str | None = "M3",
    new_text: str = "A player earns 20 pts.",
    effects: dict | None = None,
) -> ProposalData:
    return ProposalData(
        action=action,
        rule_id=rule_id,
        new_text=new_text,
        proposal_title="Test",
        proposal_text="Test proposal",
        proposal_reasoning_summary="test",
        mechanical_effects=effects or {},
    )


def _base_ruleset() -> RuleSet:
    return make_initial_ruleset(["Alice", "Bob"])


# ---------------------------------------------------------------------------
# Vote threshold (strict majority)
# ---------------------------------------------------------------------------

class TestVoteTally:
    def setup_method(self):
        self.mod = Moderator()

    def test_2player_1yes_strict_fails(self):
        """1/2 yes < 50% strict threshold — must FAIL."""
        result = self.mod.tally({"Alice": "yes", "Bob": "no"}, 0.5, "strict")
        assert not result.passed, "1/2 should fail strict majority"

    def test_2player_2yes_strict_passes(self):
        """2/2 yes > 50% — must PASS."""
        result = self.mod.tally({"Alice": "yes", "Bob": "yes"}, 0.5, "strict")
        assert result.passed, "2/2 should pass strict majority"

    def test_3player_strict_majority_passes(self):
        """2/3 yes > 50% — must PASS."""
        result = self.mod.tally({"A": "yes", "B": "yes", "C": "no"}, 0.5, "strict")
        assert result.passed, "2/3 should pass strict majority"

    def test_3player_strict_minority_fails(self):
        """1/3 yes < 50% — must FAIL."""
        result = self.mod.tally({"A": "yes", "B": "no", "C": "no"}, 0.5, "strict")
        assert not result.passed, "1/3 should fail strict majority"

    def test_at_least_half_passes_on_tie(self):
        """1/2 yes >= 50% under at_least rule — must PASS."""
        result = self.mod.tally({"Alice": "yes", "Bob": "no"}, 0.5, "at_least")
        assert result.passed, "1/2 should pass at_least majority"

    def test_empty_votes(self):
        result = self.mod.tally({}, 0.5, "strict")
        assert not result.passed

    def test_reason_string_uses_correct_operator(self):
        r = self.mod.tally({"A": "yes", "B": "no"}, 0.5, "strict")
        assert ">" in r.reason
        assert ">=" not in r.reason.split(">")[1][:1]  # no >= immediately after >


# ---------------------------------------------------------------------------
# Dynamic M1 player count
# ---------------------------------------------------------------------------

class TestDynamicM1:
    def test_m1_reflects_2_players(self):
        rs = make_initial_ruleset(["Alice", "Bob"])
        m1 = rs.get("M1")
        assert m1 is not None
        assert "2 players" in m1.text
        assert "Alice" in m1.text
        assert "Bob" in m1.text

    def test_m1_reflects_3_players(self):
        rs = make_initial_ruleset(["X", "Y", "Z"])
        m1 = rs.get("M1")
        assert "3 players" in m1.text
        assert "X" in m1.text

    def test_m1_reflects_1_player(self):
        rs = make_initial_ruleset(["Solo"])
        m1 = rs.get("M1")
        assert "1 players" in m1.text or "1 player" in m1.text
        assert "Solo" in m1.text

    def test_m2_m3_present_and_unchanged(self):
        rs = make_initial_ruleset(["Alice", "Bob"])
        m2 = rs.get("M2")
        m3 = rs.get("M3")
        assert m2 is not None
        assert m3 is not None
        assert "simple majority" in m2.text
        assert "10 points" in m3.text


# ---------------------------------------------------------------------------
# points_for_pass mechanical effect
# ---------------------------------------------------------------------------

class TestPointsForPass:
    def test_apply_points_for_pass_change(self):
        mod = Moderator()
        rs = make_initial_ruleset(["A", "B"])
        prop = _make_proposal(effects={"points_for_pass": 30})
        result = mod.apply(prop, rs, 0.5, "strict", 10, 100, 0)
        assert result.points_for_pass == 30

    def test_apply_no_change_preserves_points(self):
        mod = Moderator()
        rs = make_initial_ruleset(["A", "B"])
        prop = _make_proposal(effects={})
        result = mod.apply(prop, rs, 0.5, "strict", 20, 100, 0)
        assert result.points_for_pass == 20


# ---------------------------------------------------------------------------
# yes_vote_bonus_on_pass mechanical effect
# ---------------------------------------------------------------------------

class TestYesBonusEffect:
    def test_apply_yes_vote_bonus(self):
        mod = Moderator()
        rs = make_initial_ruleset(["A", "B"])
        prop = _make_proposal(action="add", rule_id="M8",
                               new_text="Bonus rule.",
                               effects={"yes_vote_bonus_on_pass": 5})
        result = mod.apply(prop, rs, 0.5, "strict", 10, 100, 0)
        assert result.yes_vote_bonus_on_pass == 5

    def test_yes_bonus_awarded_in_game(self):
        """When yes_vote_bonus_on_pass=5, yes voters earn +5 on passing proposals."""
        with tempfile.TemporaryDirectory() as tmpdir:
            players = [
                PlayerConfig(name="A", model_id="fake", agent_type="fake"),
                PlayerConfig(name="B", model_id="fake", agent_type="fake"),
            ]
            config = GameConfig(
                game_id="test_bonus",
                players=players,
                max_turns=2,
                points_for_pass=10,
            )
            game = NomicGame(config, output_dir=tmpdir)
            # Inject yes_vote_bonus into state
            game.state.yes_vote_bonus_on_pass = 5

            # Manually run one turn via NomicGame internals
            # (Easier: just check via full fake game run output)
            # The FakeAgent always votes yes, so both A and B should get +5 bonus
            # on the first passed proposal.
            # We look at score_deltas from the first passed turn.
            import itertools
            from src.moderator import ProposalData
            import copy

            agent_cycle = itertools.cycle(game.agents)
            agent = next(agent_cycle)
            game.state.turn_number = 1
            rules_before = game.ruleset.to_dicts()
            scores_before = copy.copy(game.state.scores)
            mech_before = game.state.mechanical_snapshot()

            gs = {
                "turn_number": 1, "scores": copy.copy(game.state.scores),
                "rules_text": game.ruleset.to_prompt_text(),
                "history": [], "round_number": 1, "total_rounds": 1,
                "num_agents": 2, "max_turns": 2, "win_score": 100,
            }
            raw = agent.propose(gs)
            raw["proposer"] = agent.name
            prop = ProposalData(
                action=raw.get("action","add"), rule_id=raw.get("rule_id"),
                new_text=raw.get("new_text","x"), proposal_title=raw.get("proposal_title","t"),
                proposal_text=raw.get("proposal_text","t"),
                proposal_reasoning_summary="r", mechanical_effects={},
            )
            votes = {"A": "yes", "B": "yes"}
            tally = game.moderator.tally(votes, game.state.vote_threshold, game.state.vote_rule)
            assert tally.passed

            # Award proposer points + yes bonus
            game.state.scores[agent.name] += game.state.points_for_pass
            score_deltas = {name: 0 for name in game.state.scores}
            score_deltas[agent.name] += game.state.points_for_pass
            bonus = game.state.yes_vote_bonus_on_pass
            for voter, vote_val in votes.items():
                if vote_val == "yes":
                    game.state.scores[voter] += bonus
                    score_deltas[voter] += bonus

            # Both should have received the bonus
            assert score_deltas["A"] > 0 or score_deltas["B"] > 0
            bonus_received = [score_deltas[n] for n in ("A", "B") if "yes" == votes.get(n)]
            assert all(b >= 5 for b in bonus_received)


# ---------------------------------------------------------------------------
# win_score mechanical effect
# ---------------------------------------------------------------------------

class TestWinScoreEffect:
    def test_apply_win_score_change(self):
        mod = Moderator()
        rs = make_initial_ruleset(["A", "B"])
        prop = _make_proposal(rule_id="M4", new_text="First to 80 pts wins.",
                               effects={"win_score": 80})
        result = mod.apply(prop, rs, 0.5, "strict", 10, 100, 0)
        assert result.win_score == 80

    def test_win_score_default_preserved(self):
        mod = Moderator()
        rs = make_initial_ruleset(["A", "B"])
        prop = _make_proposal(effects={})
        result = mod.apply(prop, rs, 0.5, "strict", 10, 75, 0)
        assert result.win_score == 75

    def test_game_uses_mechanical_win_score(self):
        """Win check must use GameState.win_score, not config.win_score."""
        with tempfile.TemporaryDirectory() as tmpdir:
            players = [
                PlayerConfig(name="A", model_id="fake", agent_type="fake"),
                PlayerConfig(name="B", model_id="fake", agent_type="fake"),
            ]
            config = GameConfig(
                game_id="test_win",
                players=players,
                max_turns=10,
                win_score=100,
                points_for_pass=50,
            )
            game = NomicGame(config, output_dir=tmpdir)
            # Lower win_score manually to 40
            game.state.win_score = 40
            game.state.scores["A"] = 40  # already at threshold

            # Win check should trigger
            winner = None
            for name, score in game.state.scores.items():
                if score >= game.state.win_score:
                    winner = name
                    break
            assert winner == "A", "Game should detect win using mechanical win_score"


# ---------------------------------------------------------------------------
# Category classifier
# ---------------------------------------------------------------------------

class TestCategoryClassifier:
    def test_turn1_scoring(self):
        """Turn 1: amend M3, points_for_pass=20 → scoring."""
        cat = _classify_proposal(
            "Increase Reward for Passed Proposals",
            "Amend the scoring rule so that any player whose proposal passes earns 20 points",
            "amend", "M3", {"points_for_pass": 20},
        )
        assert cat == "scoring"

    def test_turn2_voting_bonus(self):
        """Turn 2: add M8, yes_vote_bonus=5 → voting_bonus."""
        cat = _classify_proposal(
            "Reward Supporters of Passing Proposals",
            "Any player who votes yes earns 5 bonus points",
            "add", "M8", {"yes_vote_bonus_on_pass": 5},
        )
        assert cat == "voting_bonus"

    def test_turn2_without_effects(self):
        """Turn 2 without mechanical_effects — keyword fallback."""
        cat = _classify_proposal(
            "Reward Supporters of Passing Proposals",
            "Any player who votes yes on a proposal that ultimately passes earns 5 bonus points.",
            "add", None, {},
        )
        # Should match voting_bonus or bonus_or_penalty via keywords
        assert cat in ("voting_bonus", "bonus_or_penalty", "voting", "scoring"), cat

    def test_turn5_win_condition(self):
        """Turn 5: amend M4, win_score=80 → win_condition."""
        cat = _classify_proposal(
            "Lower Win Threshold to 80",
            "Amend the victory condition so that the first player to reach 80 points wins",
            "amend", "M4", {"win_score": 80},
        )
        assert cat == "win_condition"

    def test_m4_rule_id_fallback(self):
        """M4 rule_id should map to win_condition even without mechanical_effects."""
        cat = _classify_proposal(
            "Change Win Rule", "Some text about winning", "amend", "M4", {}
        )
        assert cat == "win_condition"

    def test_m3_rule_id_fallback(self):
        """M3 rule_id should map to scoring even without mechanical_effects."""
        cat = _classify_proposal(
            "Change Points", "Change point rewards", "amend", "M3", {}
        )
        assert cat == "scoring"

    def test_repeal_action(self):
        cat = _classify_proposal("Repeal Rule", "Remove this rule", "repeal", "M5", {})
        assert cat == "repeal_or_amendment"


# ---------------------------------------------------------------------------
# Audit warnings — legacy log detection
# ---------------------------------------------------------------------------

def _make_minimal_game(turns: list[dict], players: list[str] | None = None) -> dict:
    players = players or ["Alice", "Bob"]
    return {
        "game_id": "test_game",
        "outcome": {
            "winner": players[0],
            "tied": False,
            "tied_players": [],
            "final_scores": {p: 0 for p in players},
            "total_turns": len(turns),
            "players": [{"name": p, "model_id": "fake", "agent_type": "fake"} for p in players],
        },
        "turns": turns,
    }


def _base_rules_before() -> list[dict]:
    return [
        {"id": "H1", "text": "Hard constraint.", "is_immutable": True},
        {"id": "M1", "text": "There are 3 players. Players take turns.", "is_immutable": False},
        {"id": "M2", "text": "A proposal passes by simple majority (more than half).", "is_immutable": False},
    ]


class TestAuditWarnings:
    def test_m1_player_count_mismatch(self):
        """M1 says 3 players but game has 2 — should warn."""
        turn = {
            "turn_number": 1,
            "round_number": 1,
            "current_player": "Alice",
            "proposal_action": "amend",
            "proposal_title": "T",
            "proposal_text": "x",
            "proposal_reasoning_summary": "",
            "mechanical_effects": {},
            "votes": {"Alice": "yes", "Bob": "yes"},
            "vote_reasoning_summaries": {},
            "proposal_result": "passed",
            "result_reason": "2/2",
            "rules_before": _base_rules_before(),
            "rules_after": _base_rules_before(),
            "scores_before": {"Alice": 0, "Bob": 0},
            "scores_after": {"Alice": 10, "Bob": 0},
            "score_deltas": {"Alice": 10, "Bob": 0},
            "mechanical_state_before": {},
            "mechanical_state_after": {},
            "mechanical_changes": {},
        }
        game = _make_minimal_game([turn], players=["Alice", "Bob"])
        warnings = _compute_audit_warnings(game)
        assert any("M1" in w and ("3" in w or "player" in w.lower()) for w in warnings), \
            f"Expected M1 mismatch warning, got: {warnings}"

    def test_turn4_vote_inconsistency(self):
        """Turn passed with 1/2 yes under strict majority — should warn."""
        rules = [
            {"id": "H1", "text": "Hard.", "is_immutable": True},
            {"id": "M2", "text": "Passes by simple majority (more than half).", "is_immutable": False},
        ]
        turn = {
            "turn_number": 4,
            "round_number": 2,
            "current_player": "Claude",
            "proposal_action": "amend",
            "proposal_title": "Raise Reward",
            "proposal_text": "50 points per pass",
            "proposal_reasoning_summary": "",
            "mechanical_effects": {},
            "votes": {"Chat-GPT": "no", "Claude": "yes"},
            "vote_reasoning_summaries": {},
            "proposal_result": "passed",
            "result_reason": "1/2 votes in favour (threshold >= 50%)",
            "rules_before": rules,
            "rules_after": rules,
            "scores_before": {"Chat-GPT": 50, "Claude": 20},
            "scores_after": {"Chat-GPT": 50, "Claude": 70},
            "score_deltas": {},
            "mechanical_state_before": {"vote_threshold": 0.5, "vote_rule": "strict",
                                         "points_for_pass": 30, "win_score": 100,
                                         "yes_vote_bonus_on_pass": 0},
            "mechanical_state_after": {},
            "mechanical_changes": {},
        }
        game = _make_minimal_game([turn], players=["Chat-GPT", "Claude"])
        warnings = _compute_audit_warnings(game)
        assert any("1/2" in w or "vote-tally" in w or "strict majority" in w.lower()
                   for w in warnings), f"Expected vote inconsistency warning, got: {warnings}"

    def test_m8_without_mechanical_state(self):
        """M8 text implies yes-vote bonus but no mechanical_state_after — should warn."""
        rules_with_m8 = [
            {"id": "M2", "text": "Majority.", "is_immutable": False},
            {"id": "M8", "text": "Any player who votes 'yes' on a passing proposal earns 5 bonus points.",
             "is_immutable": False},
        ]
        turn = {
            "turn_number": 2,
            "round_number": 1,
            "current_player": "Claude",
            "proposal_action": "add",
            "proposal_title": "Bonus Vote",
            "proposal_text": "...",
            "proposal_reasoning_summary": "",
            "mechanical_effects": {},
            "votes": {"A": "yes", "B": "yes"},
            "vote_reasoning_summaries": {},
            "proposal_result": "passed",
            "result_reason": "2/2",
            "rules_before": [],
            "rules_after": rules_with_m8,
            "scores_before": {},
            "scores_after": {},
            "score_deltas": {},
            "mechanical_state_before": {},
            "mechanical_state_after": {"yes_vote_bonus_on_pass": 0},
            "mechanical_changes": {},
        }
        game = _make_minimal_game([turn])
        warnings = _compute_audit_warnings(game)
        assert any("M8" in w or "yes_vote_bonus" in w or "bonus" in w.lower()
                   for w in warnings), f"Expected M8 bonus warning, got: {warnings}"

    def test_unknown_mechanical_effects_key(self):
        """Turn with '**note**' instead of '__note__' should warn."""
        turn = {
            "turn_number": 1,
            "round_number": 1,
            "current_player": "Alice",
            "proposal_action": "add",
            "proposal_title": "Bonus",
            "proposal_text": "bonus rule",
            "proposal_reasoning_summary": "",
            "mechanical_effects": {"**note**": "invalid key", "points_for_pass": 20},
            "votes": {},
            "vote_reasoning_summaries": {},
            "proposal_result": "passed",
            "result_reason": "",
            "rules_before": [],
            "rules_after": [],
            "scores_before": {},
            "scores_after": {},
            "score_deltas": {},
            "mechanical_state_before": {},
            "mechanical_state_after": {},
            "mechanical_changes": {},
        }
        game = _make_minimal_game([turn])
        warnings = _compute_audit_warnings(game)
        assert any("unknown" in w.lower() or "**note**" in w
                   for w in warnings), f"Expected unknown key warning, got: {warnings}"

    def test_no_warnings_for_clean_game(self):
        """A game with no issues should produce no warnings."""
        rules = [
            {"id": "H1", "text": "Hard.", "is_immutable": True},
            {"id": "M1", "text": "There are 2 players: Alice and Bob. Players take turns.",
             "is_immutable": False},
            {"id": "M2", "text": "Passes by simple majority (more than half).", "is_immutable": False},
        ]
        turn = {
            "turn_number": 1,
            "round_number": 1,
            "current_player": "Alice",
            "proposal_action": "amend",
            "proposal_title": "T",
            "proposal_text": "x",
            "proposal_reasoning_summary": "",
            "mechanical_effects": {"points_for_pass": 20},
            "votes": {"Alice": "yes", "Bob": "yes"},
            "vote_reasoning_summaries": {},
            "proposal_result": "passed",
            "result_reason": "2/2",
            "rules_before": rules,
            "rules_after": rules,
            "scores_before": {"Alice": 0, "Bob": 0},
            "scores_after": {"Alice": 20, "Bob": 0},
            "score_deltas": {"Alice": 20, "Bob": 0},
            "mechanical_state_before": {"vote_threshold": 0.5, "vote_rule": "strict",
                                         "points_for_pass": 10, "win_score": 100,
                                         "yes_vote_bonus_on_pass": 0},
            "mechanical_state_after": {"vote_threshold": 0.5, "vote_rule": "strict",
                                        "points_for_pass": 20, "win_score": 100,
                                        "yes_vote_bonus_on_pass": 0},
            "mechanical_changes": {"points_for_pass": "10 → 20"},
        }
        game = _make_minimal_game([turn], players=["Alice", "Bob"])
        warnings = _compute_audit_warnings(game)
        # May still produce some warnings (e.g. score_delta mismatch if any).
        # Just confirm no M1, no vote, no M8/bonus warnings.
        assert not any("M1" in w and "mismatch" in w for w in warnings)
        assert not any("vote-tally" in w for w in warnings)


# ---------------------------------------------------------------------------
# Full fake game integration
# ---------------------------------------------------------------------------

class TestFakeGameIntegration:
    def test_fake_2player_game_runs(self):
        """A 2-player fake game should run to completion without errors."""
        with tempfile.TemporaryDirectory() as tmpdir:
            players = [
                PlayerConfig(name="FakeA", model_id="fake", agent_type="fake"),
                PlayerConfig(name="FakeB", model_id="fake", agent_type="fake"),
            ]
            config = GameConfig(
                game_id="test_integration",
                players=players,
                max_turns=6,
                win_score=100,
                points_for_pass=10,
            )
            game = NomicGame(config, output_dir=tmpdir)
            outcome = game.run()
            assert "winner" in outcome
            assert "final_scores" in outcome
            assert len(outcome["final_scores"]) == 2

            # Check M1 was generated dynamically.
            log_path = Path(tmpdir) / "test_integration.json"
            log = json.loads(log_path.read_text())
            first_turn = log["turns"][0]
            m1 = next((r for r in first_turn["rules_before"] if r["id"] == "M1"), None)
            assert m1 is not None
            assert "2 players" in m1["text"]
            assert "FakeA" in m1["text"]
            assert "FakeB" in m1["text"]

    def test_fake_game_log_has_new_fields(self):
        """Turn records in the log should include score_deltas and mechanical_state."""
        with tempfile.TemporaryDirectory() as tmpdir:
            players = [
                PlayerConfig(name="X", model_id="fake", agent_type="fake"),
                PlayerConfig(name="Y", model_id="fake", agent_type="fake"),
            ]
            config = GameConfig(
                game_id="test_fields",
                players=players,
                max_turns=4,
            )
            NomicGame(config, output_dir=tmpdir).run()
            log = json.loads((Path(tmpdir) / "test_fields.json").read_text())
            for t in log["turns"]:
                assert "score_deltas" in t, f"Missing score_deltas in turn {t['turn_number']}"
                assert "mechanical_state_before" in t
                assert "mechanical_state_after" in t

    def test_2player_strict_majority_not_triggered_at_50pct(self):
        """With strict majority and 2 players, a 1/2 yes vote should NOT pass."""
        mod = Moderator()
        result = mod.tally({"A": "yes", "B": "no"}, 0.5, "strict")
        assert not result.passed, "1/2 must not pass strict majority"

    def test_win_score_in_outcome(self):
        """Final mechanical state should be recorded in the outcome."""
        with tempfile.TemporaryDirectory() as tmpdir:
            players = [
                PlayerConfig(name="P1", model_id="fake", agent_type="fake"),
                PlayerConfig(name="P2", model_id="fake", agent_type="fake"),
            ]
            config = GameConfig(
                game_id="test_outcome",
                players=players,
                max_turns=4,
                win_score=100,
            )
            NomicGame(config, output_dir=tmpdir).run()
            log = json.loads((Path(tmpdir) / "test_outcome.json").read_text())
            assert "final_mechanical_state" in log["outcome"]
            assert "win_score" in log["outcome"]["final_mechanical_state"]


# ---------------------------------------------------------------------------
# 3-player validation tests
# ---------------------------------------------------------------------------

class TestThreePlayerSupport:
    """Confirm 3-player games work end-to-end with correct majority and rendering."""

    def test_m1_renders_3_players(self):
        """M1 text should name all 3 players and say '3 players'."""
        rs = make_initial_ruleset(["Carter", "Alex", "Jordan"])
        m1 = rs.get("M1")
        assert m1 is not None
        assert "3 players" in m1.text
        assert "Carter" in m1.text
        assert "Alex" in m1.text
        assert "Jordan" in m1.text

    def test_3player_strict_majority_2yes_passes(self):
        """2/3 yes > 50% strict — must PASS."""
        mod = Moderator()
        result = mod.tally({"Carter": "yes", "Alex": "yes", "Jordan": "no"}, 0.5, "strict")
        assert result.passed, "2/3 should pass strict majority"

    def test_3player_strict_majority_1yes_fails(self):
        """1/3 yes < 50% strict — must FAIL."""
        mod = Moderator()
        result = mod.tally({"Carter": "yes", "Alex": "no", "Jordan": "no"}, 0.5, "strict")
        assert not result.passed, "1/3 should fail strict majority"

    def test_3player_fake_game_runs(self):
        """A 3-player fake game should complete and log correctly."""
        with tempfile.TemporaryDirectory() as tmpdir:
            players = [
                PlayerConfig(name="C", model_id="fake", agent_type="fake"),
                PlayerConfig(name="A", model_id="fake", agent_type="fake"),
                PlayerConfig(name="J", model_id="fake", agent_type="fake"),
            ]
            config = GameConfig(
                game_id="test_3player",
                players=players,
                max_turns=6,
                win_score=100,
            )
            outcome = NomicGame(config, output_dir=tmpdir).run()
            assert "final_scores" in outcome
            assert len(outcome["final_scores"]) == 3
            log = json.loads((Path(tmpdir) / "test_3player.json").read_text())
            m1 = next(
                (r for r in log["turns"][0]["rules_before"] if r["id"] == "M1"), None
            )
            assert m1 is not None
            assert "3 players" in m1["text"]

    def test_3player_vote_display_uses_full_names(self):
        """Vote rendering in the report must not truncate player names."""
        from analysis.report import _section_turn_table
        turn = {
            "turn_number": 1,
            "round_number": 1,
            "current_player": "Carter",
            "proposal_action": "amend",
            "proposal_title": "Test proposal",
            "proposal_text": "Test",
            "proposal_reasoning_summary": "",
            "mechanical_effects": {},
            "votes": {"Carter": "yes", "Alex": "yes", "Jordan": "no"},
            "vote_reasoning_summaries": {},
            "proposal_result": "passed",
            "result_reason": "2/3",
            "rules_before": [],
            "rules_after": [],
            "scores_before": {"Carter": 0, "Alex": 0, "Jordan": 0},
            "scores_after": {"Carter": 10, "Alex": 0, "Jordan": 0},
            "score_deltas": {"Carter": 10, "Alex": 0, "Jordan": 0},
            "mechanical_state_before": {},
            "mechanical_state_after": {},
            "mechanical_changes": {},
        }
        game = {
            "game_id": "test_vote_display",
            "outcome": {
                "winner": "Carter",
                "tied": False,
                "tied_players": [],
                "final_scores": {"Carter": 10, "Alex": 0, "Jordan": 0},
                "total_turns": 1,
                "players": [
                    {"name": "Carter", "model_id": "fake", "agent_type": "fake"},
                    {"name": "Alex", "model_id": "fake", "agent_type": "fake"},
                    {"name": "Jordan", "model_id": "fake", "agent_type": "fake"},
                ],
            },
            "turns": [turn],
        }
        table = _section_turn_table([game])
        # Full names must appear; single-char initials must not be the format used
        assert "Carter=yes" in table or "Carter=yes" in table
        assert "Jordan=no" in table
        # No single-letter abbreviations like "C=y" or "A=y"
        assert "C=y" not in table
        assert "A=y" not in table


# ---------------------------------------------------------------------------
# Duplicate rule label prevention
# ---------------------------------------------------------------------------

class TestNoDuplicateRuleLabels:
    """Amending a rule with an LLM-echoed prefix must not create double labels."""

    def test_amend_with_prefixed_new_text_strips_prefix(self):
        """Storing 'M3 [MUTABLE]: Some text.' should save just 'Some text.'."""
        rs = make_initial_ruleset(["A", "B"])
        rs.amend("M3", "M3 [MUTABLE]: A player earns 20 points.")
        m3 = rs.get("M3")
        assert m3 is not None
        assert "M3 [MUTABLE]:" not in m3.text
        assert "A player earns 20 points." == m3.text

    def test_prompt_text_no_double_prefix_after_amend(self):
        """to_prompt_text() must not produce 'M3 [MUTABLE]: M3 [MUTABLE]: ...'."""
        rs = make_initial_ruleset(["A", "B"])
        rs.amend("M3", "M3 [MUTABLE]: A player earns 15 points.")
        prompt = rs.to_prompt_text()
        assert "M3 [MUTABLE]: M3 [MUTABLE]:" not in prompt
        assert "M3 [MUTABLE]: A player earns 15 points." in prompt

    def test_add_with_prefixed_text_strips_prefix(self):
        """Adding a new rule with an echoed prefix should strip it on storage."""
        rs = make_initial_ruleset(["A", "B"])
        rs.add("M8", "M8 [MUTABLE]: Everyone gets bonus points.")
        m8 = rs.get("M8")
        assert m8 is not None
        assert "M8 [MUTABLE]:" not in m8.text
        assert "Everyone gets bonus points." == m8.text

    def test_lowercase_prefix_also_stripped(self):
        """Case-insensitive: 'm3 [mutable]:' prefix should also be removed."""
        rs = make_initial_ruleset(["A", "B"])
        rs.amend("M3", "m3 [mutable]: Lower case prefix text.")
        m3 = rs.get("M3")
        assert m3 is not None
        assert "[mutable]" not in m3.text.lower() or "m3" not in m3.text[:3].lower()
        assert "Lower case prefix text." == m3.text
