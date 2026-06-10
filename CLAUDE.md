# CLAUDE.md

## Project purpose

This repo simulates LLM agents playing a simplified version of Nomic, a game where players propose, vote on, and modify the rules of the game itself.

The project goal is not just to crown a winner. The goal is to generate structured logs that help analyze model behavior: cooperation, self-interest, rule-following, strategic voting, attempts to exploit rules, and how agents adapt to changing rules.

## Current architecture

* `src/config.py`

  * Defines `PlayerConfig`, `GameConfig`, model presets, and agent type configuration.

* `src/game.py`

  * Main game loop.
  * Creates agents.
  * Builds game-state snapshots.
  * Handles proposal phase, validation, voting, tallying, applying rule changes, scoring, win checks, and final outcome.

* `src/agents.py`

  * Defines `Agent`, `LLMAgent`, `FakeAgent`/fake-backed flow, JSON parsing helpers, fallback proposal/vote behavior, and `make_agent`.

* `src/llm_client.py`

  * Handles model clients and fake client behavior.

* `src/prompts.py`

  * Builds proposal, voting, and JSON repair prompts.
  * Defines expected proposal/vote JSON schemas.

* `src/moderator.py`

  * Validates proposals, tallies votes, applies passed proposals.
  * Important design constraint: the moderator should be a procedural clerk, not a hidden rule interpreter.

* `src/rules.py`

  * Defines immutable hard constraints and starting mutable rules.
  * Stores and mutates the active ruleset.

* `src/logger.py`

  * Writes structured JSON game logs.

* `analysis/`

  * Reads game logs and creates summaries, notable turns, comparisons, and processed outputs.

* `site/`

  * Static site from earlier version. Do not update or use the site for the current task unless explicitly asked.

## Core design principle

Code should moderate; agents should decide.

The code may enforce explicit mechanical state and procedural checks, but it should not secretly interpret vague rule text. Avoid natural-language inference from rule text unless the rule change includes a structured, machine-readable effect.

Good:

```json
"mechanical_effects": {
  "points_for_pass": 15
}
```

Bad:

```python
if "two thirds" in proposal_text:
    vote_threshold = 0.67
```

## Important current problems to fix

1. Manual mode is missing.

   * Need a `ManualAgent` so the user can copy prompts into ChatGPT/Claude web apps and paste JSON responses back into the terminal.
   * This avoids paid API token usage.

2. The moderator currently interprets rule text.

   * `src/moderator.py` uses regex threshold detection through `_detect_threshold`.
   * Remove/disable this behavior.
   * Do not infer vote threshold changes from English rule text.

3. The game has mechanical rules in text, but code only enforces config values.

   * Example: if a rule changes “passed proposal earns 10 points” to “15 points,” the code may still award `config.points_for_pass`.
   * Add explicit mechanical state or clearly limit which mechanical rules are enforceable.

4. Vote threshold logic should be fixed.

   * Current logic uses `yes / total > threshold`.
   * Use `>=` instead, or better, use explicit required yes counts.
   * For a threshold of `2/3`, two yes votes out of three should pass.

5. Fake/manual/API/local results need to be distinguishable.

   * Logs and outcomes should include `agent_type`.

6. The site should not be part of the current output.

   * Do not copy processed data into `site/data`.
   * Do not update site files unless explicitly requested.

## Desired direction

Build a cleaner prototype focused on:

* manual LLM participation,
* explicit mechanical state,
* procedural moderator behavior,
* reliable JSON logs,
* local text/report outputs,
* plots saved as files,
* no website display for now.

## Testing expectations

Before making broad edits, inspect relevant files first. Avoid rewriting the whole project unless necessary.

After changes, run low-cost tests using fake agents first.

Preferred test commands may include:

```bash
python -m experiments.run_mixed --fake --games 1
python -m analysis.summarize
python -m analysis.compare
python -m analysis.extract_notable
```

Add or update commands if the implementation changes.

## Output expectations

The analysis output should be local files only, not a website.

Create a summarized text or markdown report that includes:

* overall game results,
* final scores,
* pass/fail/rejected proposal counts,
* voting patterns,
* interesting turns,
* criteria used to define “interesting turns,”
* short explanation of why each interesting turn was included,
* plots saved to an output folder,
* any limitations or warnings about the experiment.

Interesting-turn criteria should include at least:

* unanimous votes,
* lone dissent,
* rejected proposals,
* repeal attempts,
* rule additions/amendments that affect game mechanics,
* turning-point score changes,
* final/winning turn,
* proposals with unusual strategic behavior,
* proposals that reveal ambiguity or potential loopholes.
