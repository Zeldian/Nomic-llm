"""
Cross-game comparison: per-model win rates, pass rates, vote tendencies.
Reads data/processed/summary.json and writes data/processed/model_stats.json.

Usage:
  python -m analysis.compare
"""
from __future__ import annotations
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--processed-dir", default="data/processed")
    args = parser.parse_args()

    processed = Path(args.processed_dir)
    summary_path = processed / "summary.json"
    if not summary_path.exists():
        print("Run analysis/summarize.py first.")
        sys.exit(1)

    summaries = json.loads(summary_path.read_text())

    # Per-model aggregation
    wins: dict[str, int] = defaultdict(int)
    games_played: dict[str, int] = defaultdict(int)
    proposals_made: dict[str, int] = defaultdict(int)
    proposals_passed: dict[str, int] = defaultdict(int)
    votes_yes: dict[str, int] = defaultdict(int)
    votes_no: dict[str, int] = defaultdict(int)

    for s in summaries:
        player_models = s.get("player_models", {})

        for player_name, model_id in player_models.items():
            games_played[model_id] += 1
            if s["winner"] == player_name:
                wins[model_id] += 1

        # We don't have per-player proposal data in summary.json, but we can
        # approximate from vote counts and final scores.
        for player_name, yes in s.get("vote_yes_counts", {}).items():
            model_id = player_models.get(player_name, player_name)
            votes_yes[model_id] += yes
        for player_name, no in s.get("vote_no_counts", {}).items():
            model_id = player_models.get(player_name, player_name)
            votes_no[model_id] += no

    all_models = set(games_played.keys())
    model_stats = []
    for model_id in sorted(all_models):
        gp = games_played[model_id]
        total_votes = votes_yes[model_id] + votes_no[model_id]
        model_stats.append({
            "model_id": model_id,
            "games_played": gp,
            "wins": wins[model_id],
            "win_rate": round(wins[model_id] / gp, 3) if gp else 0,
            "votes_yes": votes_yes[model_id],
            "votes_no": votes_no[model_id],
            "yes_rate": round(votes_yes[model_id] / total_votes, 3) if total_votes else 0,
        })

    (processed / "model_stats.json").write_text(json.dumps(model_stats, indent=2))

    print("=== Model Stats ===")
    for m in model_stats:
        print(
            f"  {m['model_id']}: wins={m['wins']}/{m['games_played']} "
            f"({m['win_rate']:.0%})  yes_rate={m['yes_rate']:.0%}"
        )


if __name__ == "__main__":
    main()
