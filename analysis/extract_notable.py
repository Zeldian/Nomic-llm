"""
Extract notable turns from all game logs for display on the website.
Writes data/processed/notable_turns.json.

Criteria:
  - vote_threshold change detected in rules_after vs rules_before
  - unanimous yes vote
  - lone dissenting vote (1 no, rest yes)
  - proposal that repealed a rule
  - game-winning turn (last turn of the game)

Usage:
  python -m analysis.extract_notable
"""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _is_threshold_change(rules_before: list[dict], rules_after: list[dict]) -> bool:
    import re
    pattern = re.compile(r"\bunanimous\b|\b2/3\b|\btwo.thirds?\b|\b3/4\b|\bsimple majority\b", re.I)
    before_texts = {r["id"]: r["text"] for r in rules_before}
    after_texts = {r["id"]: r["text"] for r in rules_after}
    for rule_id, text in after_texts.items():
        if rule_id not in before_texts:
            if pattern.search(text):
                return True
        elif before_texts[rule_id] != text:
            if pattern.search(text):
                return True
    return False


def _tag_turn(turn: dict, game: dict) -> list[str]:
    tags = []
    votes = turn.get("votes", {})
    yes_count = sum(1 for v in votes.values() if v == "yes")
    no_count = sum(1 for v in votes.values() if v == "no")
    total = len(votes)

    if total > 0:
        if yes_count == total:
            tags.append("unanimous")
        if no_count == 1 and yes_count == total - 1:
            tags.append("lone_dissent")

    if turn["proposal_result"] == "passed":
        if _is_threshold_change(turn["rules_before"], turn["rules_after"]):
            tags.append("threshold_change")

        for r in turn["rules_before"]:
            # Detect repeal: rule present before, absent after
            after_ids = {x["id"] for x in turn["rules_after"]}
            if r["id"] not in after_ids and not r["is_immutable"]:
                tags.append("repeal")
                break

    # Winning turn: check if any player reached win score after this turn
    for score in turn["scores_after"].values():
        if score >= 100:
            tags.append("winning_turn")
            break

    # Last turn of the game
    if turn["turn_number"] == game["outcome"]["total_turns"]:
        tags.append("final_turn")

    return tags


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--games-dir", default="data/games")
    parser.add_argument("--out-dir", default="data/processed")
    parser.add_argument("--min-tags", type=int, default=1)
    args = parser.parse_args()

    games_dir = Path(args.games_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    notable = []
    for path in sorted(games_dir.glob("*.json")):
        game = json.loads(path.read_text())
        for turn in game["turns"]:
            tags = _tag_turn(turn, game)
            if len(tags) >= args.min_tags:
                notable.append({
                    "game_id": game["game_id"],
                    "turn_number": turn["turn_number"],
                    "current_player": turn["current_player"],
                    "proposal_title": turn["proposal_title"],
                    "proposal_text": turn["proposal_text"],
                    "proposal_reasoning_summary": turn["proposal_reasoning_summary"],
                    "votes": turn["votes"],
                    "vote_reasoning_summaries": turn["vote_reasoning_summaries"],
                    "proposal_result": turn["proposal_result"],
                    "scores_after": turn["scores_after"],
                    "tags": tags,
                })

    (out_dir / "notable_turns.json").write_text(json.dumps(notable, indent=2))
    print(f"Extracted {len(notable)} notable turns across {len(list(games_dir.glob('*.json')))} games.")
    tag_counts: dict[str, int] = {}
    for n in notable:
        for t in n["tags"]:
            tag_counts[t] = tag_counts.get(t, 0) + 1
    for tag, count in sorted(tag_counts.items(), key=lambda x: -x[1]):
        print(f"  {tag}: {count}")


if __name__ == "__main__":
    main()
