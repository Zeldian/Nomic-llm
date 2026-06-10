"""
Reads all game JSON files and produces:
  data/processed/summary.json          — one record per game
  data/processed/rule_evolution.json   — rule count over time per game
  data/processed/score_timeline.json   — scores per player per turn per game

Usage:
  python -m analysis.summarize
  python -m analysis.summarize --games-dir data/games --out-dir data/processed
"""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _load_games(games_dir: Path) -> list[dict]:
    games = []
    for path in sorted(games_dir.glob("*.json")):
        games.append(json.loads(path.read_text()))
    return games


def summarize_game(game: dict) -> dict:
    turns = game["turns"]
    outcome = game["outcome"]
    passed = sum(1 for t in turns if t["proposal_result"] == "passed")
    failed = sum(1 for t in turns if t["proposal_result"] == "failed")
    rejected = sum(1 for t in turns if t["proposal_result"] == "rejected")

    # Vote patterns per player
    vote_yes: dict[str, int] = {}
    vote_no: dict[str, int] = {}
    for t in turns:
        for player, vote in t.get("votes", {}).items():
            if vote == "yes":
                vote_yes[player] = vote_yes.get(player, 0) + 1
            else:
                vote_no[player] = vote_no.get(player, 0) + 1

    player_models = {p["name"]: p["model_id"] for p in outcome.get("players", [])}

    return {
        "game_id": game["game_id"],
        "experiment_type": outcome.get("experiment_type", "unknown"),
        "winner": outcome["winner"],
        "final_scores": outcome["final_scores"],
        "total_turns": outcome["total_turns"],
        "proposals_passed": passed,
        "proposals_failed": failed,
        "proposals_rejected": rejected,
        "vote_yes_counts": vote_yes,
        "vote_no_counts": vote_no,
        "player_models": player_models,
        "started_at": game.get("started_at", ""),
        "finished_at": game.get("finished_at", ""),
    }


def rule_evolution(game: dict) -> dict:
    points = []
    for t in game["turns"]:
        points.append({
            "turn": t["turn_number"],
            "rule_count": len(t["rules_after"]),
            "mutable_count": sum(1 for r in t["rules_after"] if not r["is_immutable"]),
        })
    return {"game_id": game["game_id"], "evolution": points}


def score_timeline(game: dict) -> dict:
    timeline = []
    players = list(game["turns"][0]["scores_before"].keys()) if game["turns"] else []
    for t in game["turns"]:
        entry = {"turn": t["turn_number"]}
        entry.update(t["scores_after"])
        timeline.append(entry)
    return {"game_id": game["game_id"], "players": players, "timeline": timeline}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--games-dir", default="data/games")
    parser.add_argument("--out-dir", default="data/processed")
    args = parser.parse_args()

    games_dir = Path(args.games_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    games = _load_games(games_dir)
    if not games:
        print(f"No game files found in {games_dir}")
        return

    summaries = [summarize_game(g) for g in games]
    evolutions = [rule_evolution(g) for g in games]
    timelines = [score_timeline(g) for g in games]

    (out_dir / "summary.json").write_text(json.dumps(summaries, indent=2))
    (out_dir / "rule_evolution.json").write_text(json.dumps(evolutions, indent=2))
    (out_dir / "score_timeline.json").write_text(json.dumps(timelines, indent=2))

    print(f"Wrote {len(games)} game summaries to {out_dir}")
    for s in summaries:
        print(f"  {s['game_id']}: winner={s['winner']} turns={s['total_turns']} passed={s['proposals_passed']}")


if __name__ == "__main__":
    main()
