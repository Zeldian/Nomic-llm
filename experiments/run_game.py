"""
Unified Nomic game launcher.

Modes
-----
manual  Copy-paste workflow: prompts are printed; you paste JSON responses from
        a web LLM (ChatGPT, Claude, etc.) back into the terminal. No API keys.

fake    Automated fake agents for testing. No user input required.

api     Real LLM API calls (placeholder — configure REAL_PLAYERS below).

Usage examples
--------------
Interactive (choose mode and parameters):
  python -m experiments.run_game

Fake mode (non-interactive):
  python -m experiments.run_game --mode fake --games 1 --turns 10

Manual mode with CLI args (still prompts for agent names/labels):
  python -m experiments.run_game --mode manual --games 1 --agents 3 --rounds 2

Terminology
-----------
turn  : one agent proposes; all agents vote on that proposal
round : every agent gets one proposal turn
max_turns = rounds × number_of_agents
"""
from __future__ import annotations
import argparse
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from src.config import GameConfig, PlayerConfig
from src.game import NomicGame


# ---------------------------------------------------------------------------
# Placeholder real-model players for API mode
# ---------------------------------------------------------------------------

REAL_PLAYERS: list[PlayerConfig] = [
    PlayerConfig(name="GPT-4o-mini",      model_id="gpt-4o-mini"),
    PlayerConfig(name="Gemini-Flash-8B",  model_id="gemini-1.5-flash-8b"),
    PlayerConfig(name="Claude-Haiku",     model_id="claude-3-haiku-20240307"),
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _timestamp_id(prefix: str, index: int) -> str:
    return f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{index:03d}"


def _fake_players(n: int = 3) -> list[PlayerConfig]:
    return [
        PlayerConfig(name=f"Fake{chr(65 + i)}", model_id="fake", agent_type="fake")
        for i in range(n)
    ]


def _collect_manual_players(num_agents: int) -> list[PlayerConfig]:
    """Interactively ask for display name and model label for each agent."""
    players = []
    print()
    for i in range(1, num_agents + 1):
        print(f"Agent {i} of {num_agents}:")
        name = input(f"  Display name [Agent{i}]: ").strip() or f"Agent{i}"
        model_label = input(f"  Model ID / label [{name}]: ").strip() or name
        players.append(PlayerConfig(name=name, model_id=model_label, agent_type="manual"))
    return players


# ---------------------------------------------------------------------------
# Run helpers per mode
# ---------------------------------------------------------------------------

def run_fake(games: int, max_turns: int, output_dir: str) -> list[dict]:
    players = _fake_players(3)
    results = []
    for i in range(1, games + 1):
        config = GameConfig(
            game_id=_timestamp_id("fake", i),
            players=players,
            experiment_type="mixed",
            max_turns=max_turns,
            metadata={"mode": "fake"},
        )
        results.append(NomicGame(config, output_dir=output_dir).run())

    print(f"\n=== Fake Mode: {games} game(s) ===")
    for r in results:
        print(f"  {r['game_id']}: winner={r['winner']}  scores={r['final_scores']}")
    return results


def run_manual(
    games: int,
    players: list[PlayerConfig],
    rounds: int,
    output_dir: str,
) -> list[dict]:
    num_agents = len(players)
    max_turns = rounds * num_agents
    results = []

    print(
        f"\n[Manual Mode] {games} game(s) | {num_agents} agent(s) | "
        f"{rounds} round(s) | {max_turns} total turn(s)"
    )
    print("Agents:")
    for p in players:
        print(f"  {p.name}  →  paste into: {p.model_id}")

    for i in range(1, games + 1):
        if games > 1:
            print(f"\n{'='*80}\nGAME {i} of {games}\n{'='*80}")
        config = GameConfig(
            game_id=_timestamp_id("manual", i),
            players=players,
            experiment_type="mixed",
            max_turns=max_turns,
            metadata={
                "mode": "manual",
                "rounds_requested": rounds,
                "agents_requested": num_agents,
                "max_turns": max_turns,
            },
        )
        results.append(NomicGame(config, output_dir=output_dir).run())

    print(f"\n=== Manual Mode: {games} game(s) ===")
    for r in results:
        print(f"  {r['game_id']}: winner={r['winner']}  scores={r['final_scores']}")
    return results


def run_api(games: int, max_turns: int, output_dir: str) -> list[dict]:
    print(
        "[API mode] Using placeholder real players from REAL_PLAYERS in run_game.py.\n"
        "Set LLMFOUNDRY_TOKEN in .env for Foundry mode, or OPENAI_API_KEY / ANTHROPIC_API_KEY for direct provider mode."
    )
    results = []
    for i in range(1, games + 1):
        config = GameConfig(
            game_id=_timestamp_id("api", i),
            players=REAL_PLAYERS,
            experiment_type="mixed",
            max_turns=max_turns,
            metadata={"mode": "api"},
        )
        results.append(NomicGame(config, output_dir=output_dir).run())
    return results


# ---------------------------------------------------------------------------
# Interactive setup
# ---------------------------------------------------------------------------

def _interactive_setup() -> dict:
    print("\n=== Nomic LLM Simulation ===")
    print("Choose mode:")
    print("  1. manual  (copy-paste workflow, no API keys needed)")
    print("  2. fake    (automated fake agents, no user input)")
    print("  3. api     (real LLM API calls)")
    choice = input("> ").strip().lower()

    if choice in ("1", "manual"):
        mode = "manual"
    elif choice in ("2", "fake"):
        mode = "fake"
    elif choice in ("3", "api"):
        mode = "api"
    else:
        print(f"Unknown choice '{choice}', defaulting to fake.")
        mode = "fake"

    if mode == "manual":
        games  = int(input("Number of games  [1]: ").strip() or "1")
        agents = int(input("Number of agents [3]: ").strip() or "3")
        rounds = int(input("Number of rounds [2]: ").strip() or "2")
        players = _collect_manual_players(agents)
        return {"mode": "manual", "games": games, "rounds": rounds, "players": players}

    if mode == "fake":
        games = int(input("Number of games  [1]: ").strip() or "1")
        turns = int(input("Max turns/game   [10]: ").strip() or "10")
        return {"mode": "fake", "games": games, "turns": turns}

    # api
    games = int(input("Number of games  [1]: ").strip() or "1")
    turns = int(input("Max turns/game   [20]: ").strip() or "20")
    return {"mode": "api", "games": games, "turns": turns}


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Nomic LLM simulation launcher")
    parser.add_argument("--mode", choices=["manual", "fake", "api"], default=None,
                        help="Game mode (omit for interactive prompt)")
    parser.add_argument("--games",  type=int, default=None, help="Number of games")
    parser.add_argument("--turns",  type=int, default=None, help="Max turns per game (fake/api)")
    parser.add_argument("--agents", type=int, default=None, help="Number of agents (manual)")
    parser.add_argument("--rounds", type=int, default=None, help="Number of rounds (manual)")
    parser.add_argument("--output-dir", default="data/games")
    args = parser.parse_args()

    if args.mode is None:
        params = _interactive_setup()
        mode = params["mode"]
        if mode == "manual":
            run_manual(params["games"], params["players"], params["rounds"], args.output_dir)
        elif mode == "fake":
            run_fake(params["games"], params.get("turns", 10), args.output_dir)
        else:
            run_api(params.get("games", 1), params.get("turns", 20), args.output_dir)
        return

    mode  = args.mode
    games = args.games or 1

    if mode == "fake":
        run_fake(games, args.turns or 10, args.output_dir)

    elif mode == "manual":
        num_agents = args.agents or 3
        rounds     = args.rounds or 2
        # Collect agent names/labels interactively even when numeric args are on CLI.
        players = _collect_manual_players(num_agents)
        run_manual(games, players, rounds, args.output_dir)

    elif mode == "api":
        run_api(games, args.turns or 20, args.output_dir)


if __name__ == "__main__":
    main()
