"""
Mixed-model experiment: 3 different models play against each other.
Run 6 games with rotated turn order to reduce first-player bias.

Usage:
  python -m experiments.run_mixed           # real API calls
  python -m experiments.run_mixed --fake    # FakeAgent (no API keys needed)
  python -m experiments.run_mixed --games 2 # run only 2 games
"""
from __future__ import annotations
import argparse
import copy
import sys
from pathlib import Path

# Allow running from project root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv()

from src.config import GameConfig, PlayerConfig
from src.game import NomicGame


REAL_PLAYERS = [
    PlayerConfig(name="GPT-4o-mini", model_id="gpt-4o-mini"),
    PlayerConfig(name="GPT-4.1-nano", model_id="gpt-4.1-nano"),
    PlayerConfig(name="Claude-Haiku",  model_id="claude-haiku-4-5-20251001"),
]

FAKE_PLAYERS = [
    PlayerConfig(name="FakeA", model_id="fake", agent_type="fake"),
    PlayerConfig(name="FakeB", model_id="fake", agent_type="fake"),
    PlayerConfig(name="FakeC", model_id="fake", agent_type="fake"),
]


def _rotations(players: list[PlayerConfig], n: int) -> list[list[PlayerConfig]]:
    """Return n round-robin rotations of the player list."""
    rotations = []
    for i in range(n):
        rotations.append(players[i % len(players):] + players[: i % len(players)])
    return rotations


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fake", action="store_true", help="Use fake agents (no API keys)")
    parser.add_argument("--games", type=int, default=6, help="Number of games to run")
    parser.add_argument("--max-turns", type=int, default=20)
    parser.add_argument("--output-dir", default="data/games")
    args = parser.parse_args()

    players = FAKE_PLAYERS if args.fake else REAL_PLAYERS
    rotations = _rotations(players, args.games)

    results = []
    for i, player_order in enumerate(rotations, start=1):
        game_id = f"mixed_{i:03d}"
        config = GameConfig(
            game_id=game_id,
            players=player_order,
            experiment_type="mixed",
            max_turns=args.max_turns,
        )
        outcome = NomicGame(config, output_dir=args.output_dir).run()
        results.append(outcome)

    print("\n=== Mixed Experiment Summary ===")
    for r in results:
        print(f"  {r['game_id']}: winner={r['winner']}  scores={r['final_scores']}")


if __name__ == "__main__":
    main()
