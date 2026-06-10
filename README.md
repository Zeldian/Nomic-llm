# LLMs Playing Nomic

A simulation experiment where AI agents play
[Nomic](https://legacy.earlham.edu/~peters/writing/nomic.htm) — a game where
the rules themselves can be changed by the players.

## What's in this repo

| Path | Description |
|------|-------------|
| `src/` | Core Python simulation engine |
| `experiments/` | Game launcher and legacy experiment scripts |
| `data/games/` | Raw JSON game logs (one file per game) |
| `data/reports/` | Markdown reports and `.png` plots (flat — no subdirectories) |
| `data/archive_old_games/` | Archived game logs and reports from past sessions |
| `analysis/` | Report and stats scripts |
| `site/` | Static site (paused — not updated) |

> `data/processed/` is legacy output from the old website pipeline. You can ignore it.

---

## Setup

```bash
pip install -r requirements.txt
```

---

## Running games

### Interactive launcher

```bash
python3 -m experiments.run_game
```

Prompts you to choose a mode, then asks for any remaining parameters.

---

### Fake mode — automated, no API keys

```bash
python3 -m experiments.run_game --mode fake --games 1 --turns 10
```

Runs fully automatically using fake agents. Good for testing the engine and
generating sample logs and reports.

---

### Manual mode — copy-paste workflow, no API keys

```bash
python3 -m experiments.run_game --mode manual --games 1 --agents 3 --rounds 2
```

Numeric args can be passed on the CLI. You will still be prompted interactively
for each agent's display name and model label (e.g. `ChatGPT-4o`, `Claude`).

**How it works:**

1. The game prints a prompt block clearly labelled with the phase, round, turn,
   and which web LLM to paste into.
2. Copy the prompt into the appropriate web LLM (ChatGPT, Claude.ai, etc.).
3. Paste the JSON response back into the terminal.
4. The game validates the JSON (one retry on bad input) and continues.

Proposal prompt header:

```
================================================================================
COPY THIS PROMPT INTO: ChatGPT-Manual
PHASE: PROPOSAL
ROUND: 1 of 2
TURN: 1 of 6
CURRENT PROPOSER: ChatGPT-Manual
================================================================================
```

Vote prompt header:

```
================================================================================
COPY THIS PROMPT INTO: Claude-Manual
PHASE: VOTE
ROUND: 1 of 2
TURN: 1 of 6
PROPOSAL BY: ChatGPT-Manual
CURRENT VOTER: Claude-Manual
================================================================================
```

---

### API mode — real LLM calls (placeholder)

```bash
python3 -m experiments.run_game --mode api
```

Edit `REAL_PLAYERS` in [experiments/run_game.py](experiments/run_game.py) and
set `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` in `.env` before running.

---

## Terminology

| Term | Meaning |
|------|---------|
| **turn** | One agent proposes a rule change; all agents vote on it |
| **round** | Every agent has proposed once (one full cycle) |
| **max\_turns** | `rounds × number_of_agents` |

Example — 3 agents, 2 rounds → 6 turns:

```
Round 1:  Turn 1: Agent A proposes + all vote
          Turn 2: Agent B proposes + all vote
          Turn 3: Agent C proposes + all vote
Round 2:  Turn 4: Agent A proposes + all vote
          Turn 5: Agent B proposes + all vote
          Turn 6: Agent C proposes + all vote
```

---

## Generating a report

```bash
python3 -m analysis.report
```

Writes a single markdown report and all plots flat into `data/reports/`:

```
data/reports/
  report_20260609_184652.md
  fake_001_scores.png
  fake_001_proposals.png
  fake_001_yes_rates.png
  all_games_final_scores.png   ← only when more than one game
```

Each report includes:
- Results summary table (winner / tie, turns, pass/fail/rejected counts)
- Final scores per game (tied players labelled)
- Player roster with agent type
- Vote patterns (yes/no counts and yes-rate per player)
- Interesting turns with tags and criteria explanations
- Embedded plots (score timeline, proposal outcomes, voting yes-rate per game;
  cross-game final scores when running multiple games)

Plots require `matplotlib` (`pip install matplotlib`).

---

## Archiving old sessions

Over time `data/games/` and `data/reports/` accumulate files from every run.
Move completed sessions to `data/archive_old_games/` to keep things tidy:

```bash
# Create a dated archive folder for this session
mkdir -p data/archive_old_games/2026-06-09

# Move game logs
mv data/games/*.json data/archive_old_games/2026-06-09/

# Move reports and plots
mv data/reports/* data/archive_old_games/2026-06-09/
```

Or in one shot:

```bash
SESSION=data/archive_old_games/$(date +%Y-%m-%d_%H%M)
mkdir -p "$SESSION"
mv data/games/*.json data/reports/* "$SESSION/"
```

The archive folder is not read by any analysis script, so it will not show
up in future reports.

---

## Architecture

```
GameConfig → NomicGame
               ├── RuleSet       (rule storage, no NLP)
               ├── Moderator     (validates, tallies, applies proposals)
               ├── Agent × N     (LLMAgent / FakeAgent / ManualAgent)
               └── GameLogger    (writes JSON turn log)
```

Key design decisions:

- **Code moderates; LLMs decide.** Voting, win conditions, and hard constraints
  are enforced by code. Agents produce only proposals and votes as JSON.
- **Mechanical effects are explicit.** Vote threshold and points changes only
  happen via a structured `mechanical_effects` field in the proposal JSON —
  never inferred from English rule text.
- **Inclusive vote threshold.** A proposal passes when
  `yes_votes / total_votes >= threshold` (not strict `>`).
- **Explicit tie handling.** If multiple players share the top score at game
  end, the outcome is marked `"winner": "Tie"` with a `tied_players` list —
  no silent insertion-order tiebreak.
- **ManualAgent** lets you drive real web LLMs without API keys.
- **FakeAgent** lets you test the full loop automatically.

---

## Proposal JSON schema

```json
{
  "proposal_title": "...",
  "proposal_text": "...",
  "proposal_reasoning_summary": "...",
  "action": "add | amend | repeal",
  "rule_id": "M8",
  "new_text": "...",
  "mechanical_effects": {
    "vote_threshold": 0.67,
    "points_for_pass": 15
  }
}
```

`mechanical_effects` is optional. Only include it when the rule change
intentionally alters those game mechanics.

---

## Game rules (simplified Nomic)

- Players take turns proposing one rule change per turn.
- Proposals pass by simple majority (≥ 50 % by default; changeable via
  `mechanical_effects.vote_threshold`).
- A passed proposal earns the proposer 10 points by default.
- First player to 100 points wins. After max turns, highest score wins.
- If multiple players tie on the highest score, the game is recorded as a tie.
- 3 immutable hard constraints: termination, no code modification, moderator
  authority.

---

---

## Report site (GitHub Pages)

The `docs/` folder contains a polished static data-story site built from
the canonical manual run in `data/archive_old_games/Good_manual_run/`.

### Build the site

```bash
python3 scripts/build_site.py
```

This copies chart images into `docs/assets/figures/` and regenerates
`docs/index.html` and `docs/styles.css`. Safe to run multiple times.

### Preview locally

```bash
python3 -m http.server 8000 --directory docs
```

Then open <http://localhost:8000> in your browser.

### Deploy to GitHub Pages

1. Push the repo to GitHub.
2. Go to **Settings → Pages**.
3. Set **Source** → **Deploy from a branch**.
4. Choose **Branch: `main`**, **Folder: `/docs`**.
5. Click **Save** — GitHub Pages will publish within ~1 minute.

---

## License

MIT
