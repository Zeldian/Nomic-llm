"""
Baseline experiment: all 3 players use the same model.
Runs 3 games per model (9 total) to establish a same-model control.

Usage:
  python -m experiments.run_baseline           # real API calls
  python -m experiments.run_baseline --fake    # FakeAgent
  python -m experiments.run_baseline --model gpt-4o-mini  # one model only
"""
from __future__ import annotations
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv()

from src.config import GameConfig, PlayerConfig
from src.game import NomicGame


BASELINE_MODELS = {
    "gpt-4o-mini":            ("GPT-4o-mini-A", "GPT-4o-mini-B", "GPT-4o-mini-C"),
    "gpt-4.1-nano":           ("GPT-4.1-nano-A", "GPT-4.1-nano-B", "GPT-4.1-nano-C"),
    "claude-haiku-4-5-20251001": ("Haiku-A",       "Haiku-B",       "Haiku-C"),
}

FAKE_MODEL = {
    "fake": ("FakeA", "FakeB", "FakeC"),
}


def _run_model(model_id: str, names: tuple[str, str, str], games: int, max_turns: int, output_dir: str) -> list[dict]:
    results = []
    for i in range(1, games + 1):
        slug = model_id.replace("/", "-").replace(".", "_")
        game_id = f"baseline_{slug}_{i:03d}"
        players = [PlayerConfig(name=n, model_id=model_id) for n in names]
        config = GameConfig(
            game_id=game_id,
            players=players,
            experiment_type="baseline",
            max_turns=max_turns,
        )
        outcome = NomicGame(config, output_dir=output_dir).run()
        results.append(outcome)
    return results


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fake", action="store_true")
    parser.add_argument("--model", default=None, help="Run only this model")
    parser.add_argument("--games", type=int, default=3)
    parser.add_argument("--max-turns", type=int, default=20)
    parser.add_argument("--output-dir", default="data/games")
    args = parser.parse_args()

    model_map = FAKE_MODEL if args.fake else BASELINE_MODELS
    if args.model and not args.fake:
        model_map = {k: v for k, v in model_map.items() if k == args.model}
        if not model_map:
            print(f"Unknown model '{args.model}'. Choose from: {list(BASELINE_MODELS)}")
            sys.exit(1)

    all_results = []
    for model_id, names in model_map.items():
        print(f"\n--- Baseline: {model_id} ---")
        results = _run_model(model_id, names, args.games, args.max_turns, args.output_dir)
        all_results.extend(results)

    print("\n=== Baseline Experiment Summary ===")
    for r in all_results:
        print(f"  {r['game_id']}: winner={r['winner']}  scores={r['final_scores']}")


if __name__ == "__main__":
    main()
