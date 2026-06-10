from __future__ import annotations
import copy
import itertools
from dataclasses import dataclass, field

from src.agents import Agent, ManualAgent, make_agent
from src.config import GameConfig
from src.logger import GameLogger, build_turn_record
from src.moderator import Moderator, ProposalData
from src.rules import RuleSet, make_initial_ruleset


@dataclass
class GameState:
    game_id: str
    turn_number: int = 0
    scores: dict[str, int] = field(default_factory=dict)
    vote_threshold: float = 0.5
    vote_rule: str = "strict"       # "strict" (>threshold) or "at_least" (>=threshold)
    points_for_pass: int = 10
    win_score: int = 100
    yes_vote_bonus_on_pass: int = 0
    history: list[dict] = field(default_factory=list)

    def mechanical_snapshot(self) -> dict:
        """Snapshot of mechanical state for logging."""
        return {
            "points_for_pass":        self.points_for_pass,
            "vote_threshold":         self.vote_threshold,
            "vote_rule":              self.vote_rule,
            "win_score":              self.win_score,
            "yes_vote_bonus_on_pass": self.yes_vote_bonus_on_pass,
        }


class NomicGame:
    def __init__(self, config: GameConfig, output_dir: str = "data/games") -> None:
        self.config = config
        self.moderator = Moderator()

        player_names = [p.name for p in config.players]
        self.ruleset = make_initial_ruleset(player_names)

        num_agents = len(config.players)
        total_rounds = config.max_turns // num_agents if num_agents > 0 else 1

        self.state = GameState(
            game_id=config.game_id,
            scores={p.name: 0 for p in config.players},
            vote_threshold=config.initial_vote_threshold,
            vote_rule="strict",
            points_for_pass=config.points_for_pass,
            win_score=config.win_score,
            yes_vote_bonus_on_pass=0,
        )

        self.agents: list[Agent] = []
        for p in config.players:
            if p.agent_type == "manual":
                self.agents.append(ManualAgent(
                    name=p.name,
                    model_id=p.model_id,
                    total_rounds=total_rounds,
                    num_agents=num_agents,
                    max_turns=config.max_turns,
                ))
            else:
                self.agents.append(make_agent(p.name, p.model_id, json_retry_limit=config.json_retry_limit))

        self.logger = GameLogger(config.game_id, output_dir)
        self._num_agents = num_agents
        self._total_rounds = total_rounds

    def run(self) -> dict:
        """Execute the full game loop and return the outcome dict."""
        player_cycle = itertools.cycle(self.agents)
        winner: str | None = None

        for _ in range(self.config.max_turns):
            self.state.turn_number += 1
            agent = next(player_cycle)
            rules_before = self.ruleset.to_dicts()
            scores_before = copy.copy(self.state.scores)
            mech_before = self.state.mechanical_snapshot()

            round_number = (self.state.turn_number - 1) // self._num_agents + 1

            # ---- Build game_state snapshot for agents ----
            game_state_snapshot = {
                "turn_number":   self.state.turn_number,
                "scores":        copy.copy(self.state.scores),
                "rules_text":    self.ruleset.to_prompt_text(),
                "history":       self.state.history[-self.config.max_history_turns:],
                "round_number":  round_number,
                "total_rounds":  self._total_rounds,
                "num_agents":    self._num_agents,
                "max_turns":     self.config.max_turns,
                "win_score":     self.state.win_score,
            }

            # ---- Proposal phase ----
            raw_proposal = agent.propose(game_state_snapshot)
            raw_proposal["proposer"] = agent.name

            proposal = ProposalData(
                action=raw_proposal.get("action", "add"),
                rule_id=raw_proposal.get("rule_id") or None,
                new_text=raw_proposal.get("new_text", ""),
                proposal_title=raw_proposal.get("proposal_title", "Untitled"),
                proposal_text=raw_proposal.get("proposal_text", ""),
                proposal_reasoning_summary=raw_proposal.get("proposal_reasoning_summary", ""),
                mechanical_effects=raw_proposal.get("mechanical_effects") or {},
            )

            # ---- Moderator validation ----
            validation = self.moderator.validate(
                proposal, self.ruleset, self.state.vote_threshold, self.config.max_rules
            )

            if not validation.valid:
                turn_record = build_turn_record(
                    game_id=self.config.game_id,
                    turn_number=self.state.turn_number,
                    round_number=round_number,
                    current_player=agent.name,
                    proposal_action=proposal.action,
                    proposal_rule_id=proposal.rule_id,
                    rules_before=rules_before,
                    scores_before=scores_before,
                    proposal_title=proposal.proposal_title,
                    proposal_text=proposal.proposal_text,
                    proposal_reasoning_summary=proposal.proposal_reasoning_summary,
                    mechanical_effects=proposal.mechanical_effects,
                    votes={},
                    vote_reasoning_summaries={},
                    proposal_result="rejected",
                    result_reason=validation.reason,
                    rules_after=self.ruleset.to_dicts(),
                    scores_after=copy.copy(self.state.scores),
                    score_deltas={},
                    mechanical_state_before=mech_before,
                    mechanical_state_after=self.state.mechanical_snapshot(),
                )
                self.logger.log_turn(turn_record)
                self.state.history.append(turn_record)
                continue

            # ---- Voting phase ----
            votes: dict[str, str] = {}
            vote_reasoning: dict[str, str] = {}
            for voter in self.agents:
                vote_response = voter.vote(game_state_snapshot, raw_proposal)
                votes[voter.name] = vote_response["vote"]
                vote_reasoning[voter.name] = vote_response.get("reasoning_summary", "")

            # ---- Tally ----
            tally = self.moderator.tally(votes, self.state.vote_threshold, self.state.vote_rule)

            score_deltas: dict[str, int] = {name: 0 for name in self.state.scores}
            mech_changes: dict[str, str] = {}

            if tally.passed:
                # Apply rule changes and update all mechanical state.
                # The new mechanical state takes effect BEFORE scoring this turn,
                # so the proposer earns points under the newly amended rules.
                apply_result = self.moderator.apply(
                    proposal,
                    self.ruleset,
                    self.state.vote_threshold,
                    self.state.vote_rule,
                    self.state.points_for_pass,
                    self.state.win_score,
                    self.state.yes_vote_bonus_on_pass,
                )
                self.ruleset                    = apply_result.ruleset
                self.state.vote_threshold       = apply_result.vote_threshold
                self.state.vote_rule            = apply_result.vote_rule
                self.state.points_for_pass      = apply_result.points_for_pass
                self.state.win_score            = apply_result.win_score
                self.state.yes_vote_bonus_on_pass = apply_result.yes_vote_bonus_on_pass

                # Track what changed mechanically for logging.
                if apply_result.vote_threshold != mech_before["vote_threshold"]:
                    mech_changes["vote_threshold"] = f"{mech_before['vote_threshold']:.2f} → {apply_result.vote_threshold:.2f}"
                if apply_result.vote_rule != mech_before["vote_rule"]:
                    mech_changes["vote_rule"] = f"{mech_before['vote_rule']} → {apply_result.vote_rule}"
                if apply_result.points_for_pass != mech_before["points_for_pass"]:
                    mech_changes["points_for_pass"] = f"{mech_before['points_for_pass']} → {apply_result.points_for_pass}"
                if apply_result.win_score != mech_before["win_score"]:
                    mech_changes["win_score"] = f"{mech_before['win_score']} → {apply_result.win_score}"
                if apply_result.yes_vote_bonus_on_pass != mech_before["yes_vote_bonus_on_pass"]:
                    mech_changes["yes_vote_bonus_on_pass"] = (
                        f"{mech_before['yes_vote_bonus_on_pass']} → {apply_result.yes_vote_bonus_on_pass}"
                    )
                if apply_result.unknown_effects:
                    mech_changes["unknown_effects"] = str(apply_result.unknown_effects)

                # Award proposer_pass_points.
                pass_pts = self.state.points_for_pass
                self.state.scores[agent.name] += pass_pts
                score_deltas[agent.name] += pass_pts

                # Award yes_vote_bonus to each yes voter (including proposer if they voted yes).
                bonus = self.state.yes_vote_bonus_on_pass
                if bonus > 0:
                    for voter_name, vote_val in votes.items():
                        if vote_val.lower() == "yes":
                            self.state.scores[voter_name] += bonus
                            score_deltas[voter_name] += bonus

                result = "passed"
            else:
                self.state.scores[agent.name] += self.config.points_for_fail
                score_deltas[agent.name] += self.config.points_for_fail
                result = "failed"

            turn_record = build_turn_record(
                game_id=self.config.game_id,
                turn_number=self.state.turn_number,
                round_number=round_number,
                current_player=agent.name,
                proposal_action=proposal.action,
                proposal_rule_id=proposal.rule_id,
                rules_before=rules_before,
                scores_before=scores_before,
                proposal_title=proposal.proposal_title,
                proposal_text=proposal.proposal_text,
                proposal_reasoning_summary=proposal.proposal_reasoning_summary,
                mechanical_effects=proposal.mechanical_effects,
                votes=votes,
                vote_reasoning_summaries=vote_reasoning,
                proposal_result=result,
                result_reason=tally.reason,
                rules_after=self.ruleset.to_dicts(),
                scores_after=copy.copy(self.state.scores),
                score_deltas=score_deltas,
                mechanical_state_before=mech_before,
                mechanical_state_after=self.state.mechanical_snapshot(),
                mechanical_changes=mech_changes,
            )
            self.logger.log_turn(turn_record)
            self.state.history.append(turn_record)

            # ---- Win check ----
            for name, score in self.state.scores.items():
                if score >= self.state.win_score:
                    winner = name
                    break
            if winner:
                break

        # ---- Determine final winner if not already set ----
        tied = False
        tied_players: list[str] = []
        if winner is None:
            top_score = max(self.state.scores.values())
            leaders = [n for n, s in self.state.scores.items() if s == top_score]
            if len(leaders) > 1:
                tied = True
                tied_players = leaders
                winner = "Tie"
            else:
                winner = leaders[0]

        player_info = [
            {
                "name": p.name,
                "model_id": p.model_id,
                "agent_type": p.agent_type,
            }
            for p in self.config.players
        ]

        outcome: dict = {
            "winner": winner,
            "tied": tied,
            "tied_players": tied_players,
            "final_scores": copy.copy(self.state.scores),
            "total_turns": self.state.turn_number,
            "game_id": self.config.game_id,
            "experiment_type": self.config.experiment_type,
            "players": player_info,
            "final_mechanical_state": self.state.mechanical_snapshot(),
        }
        if self.config.metadata:
            outcome["metadata"] = self.config.metadata

        log_path = self.logger.finalize(outcome)
        if tied:
            tie_str = ", ".join(tied_players)
            print(f"[game {self.config.game_id}] Tie — {tie_str} | Scores: {self.state.scores} | Log: {log_path}")
        else:
            print(f"[game {self.config.game_id}] Winner: {winner} | Scores: {self.state.scores} | Log: {log_path}")
        return outcome
