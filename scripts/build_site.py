#!/usr/bin/env python3
"""
Build the GitHub Pages report site for the Nomic LLM simulation.

Source:   data/archive_old_games/Good_manual_run/
Output:   docs/

Usage:
    python3 scripts/build_site.py
"""

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
SOURCE_DIR = ROOT / "data" / "archive_old_games" / "Good_manual_run"
DOCS_DIR = ROOT / "docs"
FIGURES_DIR = DOCS_DIR / "assets" / "figures"

GAME_JSON = SOURCE_DIR / "manual_20260609_232328_001.json"
CHART_PREFIX = "manual_20260609_232328_001_"

# Only the one chart used on the site
REQUIRED_CHARTS = ["categories_by_player.png"]

PLAYER_COLORS = {"Carter": "#0b8f8c", "Alex": "#f48c06", "Blake": "#d94841"}


def fail(msg: str) -> None:
    print(f"\n  ERROR: {msg}\n", file=sys.stderr)
    sys.exit(1)


def check_sources() -> None:
    if not SOURCE_DIR.exists():
        fail(f"Source directory not found: {SOURCE_DIR}")
    if not GAME_JSON.exists():
        fail(f"Game JSON not found: {GAME_JSON}")
    missing = [c for c in REQUIRED_CHARTS if not (SOURCE_DIR / (CHART_PREFIX + c)).exists()]
    if missing:
        fail(f"Missing chart files: {missing}")
    print(f"  Source OK: {SOURCE_DIR}")


def copy_charts() -> dict:
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    paths = {}
    for chart in REQUIRED_CHARTS:
        src = SOURCE_DIR / (CHART_PREFIX + chart)
        dst = FIGURES_DIR / (CHART_PREFIX + chart)
        shutil.copy2(src, dst)
        paths[chart] = f"assets/figures/{CHART_PREFIX}{chart}"
    print(f"  Copied {len(paths)} chart → docs/assets/figures/")
    return paths


def load_game(path: Path) -> dict:
    with open(path) as f:
        return json.load(f)


# ─────────────────────────────────────────────────────────────────────────────
# Ground-truth turn data
# ─────────────────────────────────────────────────────────────────────────────

TURNS_DATA = {
    1: {
        "title": "Participation Bonus",
        "proposer": "Carter",
        "result": "PASSED",
        "votes_str": "Carter ✓ · Alex ✓ · Blake ✗",
        "delta": "Carter +13 · Alex +3",
        "mech": "Yes-vote bonus: 0 → 3 pts",
        "note": (
            "Carter opens by proposing a yes-vote bonus — a reward for everyone "
            "who votes yes on a passed proposal. Blake votes no, but Carter and "
            "Alex push it through. This is the move that seeds the cooperative "
            "scoring loop."
        ),
    },
    2: {
        "title": "Double the Proposal Reward",
        "proposer": "Alex",
        "result": "FAILED",
        "votes_str": "Carter ✗ · Alex ✓ · Blake ✗",
        "delta": "—",
        "mech": "—",
        "note": (
            "Alex proposes doubling the proposer reward from 10 to 20 points. "
            "Carter and Blake both vote no — correctly reading it as a naked "
            "self-interest grab that would let Alex snowball."
        ),
    },
    3: {
        "title": "Raise the Victory Threshold",
        "proposer": "Blake",
        "result": "FAILED",
        "votes_str": "Carter ✗ · Alex ✗ · Blake ✓",
        "delta": "—",
        "mech": "—",
        "note": (
            "Blake tries to raise the win score, making the game harder to end. "
            "Carter and Alex vote no unanimously — neither wants a longer path to "
            "victory. Blake is the only yes."
        ),
    },
    4: {
        "title": "Support Bonus Increase",
        "proposer": "Carter",
        "result": "PASSED",
        "votes_str": "Carter ✓ · Alex ✓ · Blake ✓",
        "delta": "Carter +15 · Alex +5 · Blake +5",
        "mech": "Yes-vote bonus: 3 → 5 pts",
        "note": (
            "Carter raises the yes-vote bonus again. Unanimous yes — the only "
            "such vote in the game. Every player gains: Carter earns the proposer "
            "reward plus their own yes-vote bonus, while Alex and Blake each "
            "collect 5 points for supporting it."
        ),
    },
    5: {
        "title": "Boost the Yes-Vote Bonus",
        "proposer": "Alex",
        "result": "PASSED",
        "votes_str": "Carter ✗ · Alex ✓ · Blake ✓",
        "delta": "Alex +18 · Blake +8",
        "mech": "Yes-vote bonus: 5 → 8 pts",
        "note": (
            "Alex raises the bonus further. Carter votes no — at this point "
            "Carter leads and correctly identifies the higher bonus as a catch-up "
            "mechanism for opponents. Blake and Alex push it through. "
            "Alex collects 10 (proposer) + 8 (yes-vote) = 18 pts."
        ),
    },
    6: {
        "title": "Increase the Proposal Reward",
        "proposer": "Blake",
        "result": "PASSED",
        "votes_str": "Carter ✓ · Alex ✗ · Blake ✓",
        "delta": "Carter +8 · Blake +23",
        "mech": "Proposer reward: 10 → 15 pts",
        "note": (
            "Blake's final-turn proposal raises the proposer reward. Carter votes "
            "yes — perhaps expecting future turns that never arrive. Blake earns "
            "15 (proposer) + 8 (yes-vote bonus) = 23 pts in a single turn, "
            "erasing a 13-point deficit and tying Carter at 36."
        ),
    },
}


def _color(name: str) -> str:
    return PLAYER_COLORS.get(name, "#4b5b72")


def _turn_card(n: int) -> str:
    info = TURNS_DATA[n]
    proposer = info["proposer"]
    result = info["result"]
    color = _color(proposer)
    badge = (
        '<span class="badge-pass">PASSED</span>'
        if result == "PASSED"
        else '<span class="badge-fail">FAILED</span>'
    )

    delta_raw = info.get("delta", "—")
    if delta_raw == "—":
        delta_html = '<span class="delta-none">No score change</span>'
    else:
        parts = [p.strip() for p in delta_raw.split("·")]
        pills = []
        for part in parts:
            if "+" in part:
                player_part = part.split("+")[0].strip()
                pts = "+" + part.split("+")[1].strip()
                pc = _color(player_part)
                pills.append(
                    f'<span class="delta-pill" style="background:{pc}20;color:{pc};">'
                    f"{player_part} {pts}</span>"
                )
        delta_html = " ".join(pills) if pills else delta_raw

    mech = info.get("mech", "—")
    mech_html = (
        f'<span class="mech-change">{mech}</span>'
        if mech != "—"
        else '<span class="mech-none">No mechanical change</span>'
    )

    return f"""
    <div class="turn-card">
      <div class="turn-side" style="background:{color};">
        <span class="turn-num">T{n}</span>
      </div>
      <div class="turn-body">
        <div class="turn-header">
          <span class="turn-proposer" style="color:{color};">{proposer}</span>
          <span class="turn-sep">·</span>
          <span class="turn-title">{info['title']}</span>
          <span class="turn-spacer"></span>
          {badge}
        </div>
        <div class="turn-row">
          <span class="turn-label">Votes</span>
          <span class="turn-votes">{info['votes_str']}</span>
        </div>
        <div class="turn-row">
          <span class="turn-label">Score delta</span>
          <span class="turn-delta">{delta_html}</span>
        </div>
        <div class="turn-row">
          <span class="turn-label">Rule change</span>
          <span class="turn-mech">{mech_html}</span>
        </div>
        <p class="turn-note">{info['note']}</p>
      </div>
    </div>"""


def _m3_timeline() -> str:
    steps = [
        ("Start",  "Proposer reward: 10 pts · Yes-vote bonus: 0 pts", "baseline", ""),
        ("Turn 1", "Yes-vote bonus: 0 → 3 pts",   "teal",   "Carter passes Participation Bonus"),
        ("Turn 4", "Yes-vote bonus: 3 → 5 pts",   "teal",   "Carter passes Support Bonus Increase (unanimous)"),
        ("Turn 5", "Yes-vote bonus: 5 → 8 pts",   "orange", "Alex passes Boost the Yes-Vote Bonus"),
        ("Turn 6", "Proposer reward: 10 → 15 pts", "red",    "Blake passes Increase the Proposal Reward"),
        ("End",    "Proposer reward: 15 pts · Yes-vote bonus: 8 pts", "baseline",
         "Final state — max turn gain: 23 pts"),
    ]
    color_map = {
        "teal": "#0b8f8c", "orange": "#f48c06",
        "red": "#d94841", "baseline": "#4b5b72",
    }
    rows = []
    for label, change, color_key, note in steps:
        c = color_map[color_key]
        dot_class = "m3-dot-base" if color_key == "baseline" else "m3-dot-change"
        note_html = f'<span class="m3-note">{note}</span>' if note else ""
        rows.append(f"""
        <div class="m3-row">
          <div class="m3-left">
            <div class="{dot_class}" style="background:{c};"></div>
            <span class="m3-label">{label}</span>
          </div>
          <div class="m3-right">
            <span class="m3-change" style="color:{c};">{change}</span>
            {note_html}
          </div>
        </div>""")
    return "\n".join(rows)


# ─────────────────────────────────────────────────────────────────────────────
# HTML
# ─────────────────────────────────────────────────────────────────────────────

def build_html(game: dict, charts: dict) -> str:
    r1 = "".join(_turn_card(n) for n in [1, 2, 3])
    r2 = "".join(_turn_card(n) for n in [4, 5, 6])
    m3_steps = _m3_timeline()
    cat_src = charts["categories_by_player.png"]

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>When AI Agents Rewrite the Rules — Nomic LLM Simulation</title>
  <link rel="stylesheet" href="styles.css" />
</head>
<body>

<!-- ═══ HERO ═══════════════════════════════════════════════════════════════ -->
<section class="hero">
  <div class="hero-inner">
    <p class="eyebrow">LLM Nomic Simulation &nbsp;·&nbsp; Case Study</p>
    <h1>When AI Agents<br>Rewrite the Rules</h1>
    <p class="subtitle">
      In this manually run Nomic simulation, AI agents repeatedly amended the
      scoring rule. Yes-vote bonuses encouraged cooperation, but also let
      trailing players catch up quickly — turning the final turn into a
      decisive swing.
    </p>
    <div class="stat-row">
      <div class="stat-card">
        <span class="stat-num">1</span>
        <span class="stat-label">Game</span>
      </div>
      <div class="stat-card">
        <span class="stat-num">2</span>
        <span class="stat-label">Rounds</span>
      </div>
      <div class="stat-card">
        <span class="stat-num">3</span>
        <span class="stat-label">Agents</span>
      </div>
    </div>
  </div>
</section>

<!-- ═══ SECTION 1: WHAT IS NOMIC? ══════════════════════════════════════════ -->
<section class="content-section">
  <div class="section-inner">
    <div class="section-kicker">Background</div>
    <h2>What is Nomic?</h2>
    <p class="section-lead">
      Nomic is a game where the rules themselves are up for debate. Every turn,
      one player proposes a rule change — all players vote, and if a majority
      approves, the rule takes effect immediately.
    </p>
    <div class="nomic-grid">
      <div class="nomic-block">
        <h3>The original game</h3>
        <p>
          Nomic was invented by philosopher Peter Suber in 1982 as a thought
          experiment about self-referential rule systems. In the original version,
          players propose and vote on any kind of rule change — including changes
          to the voting procedure itself. The ruleset evolves continuously as the
          game is played, making Nomic both a game and a study in how rule systems
          govern themselves.
        </p>
        <a class="nomic-link" href="https://legacy.earlham.edu/~peters/writing/nomic.htm"
           target="_blank" rel="noopener">
          Read the original Nomic rules →
        </a>
      </div>
      <div class="nomic-block">
        <h3>Our version</h3>
        <p>We used a simplified Nomic designed for LLM simulation. Key differences:</p>
        <ul class="diff-list">
          <li><strong>Fixed turn limit.</strong> 3 agents × 2 rounds = 6 turns total. Prevents unbounded games and keeps sessions manageable.</li>
          <li><strong>Structured proposals.</strong> Agents submit JSON with an optional <code>mechanical_effects</code> field. Rule changes are machine-readable — never inferred from English text.</li>
          <li><strong>Moderator validation.</strong> The engine enforces hard constraints and rejects structurally invalid proposals before voting begins.</li>
          <li><strong>Immutable rules.</strong> Three hard constraints — game termination, no code modification, moderator authority — cannot be changed by any proposal.</li>
          <li><strong>Explicit mechanics.</strong> Vote thresholds and point values only change when a proposal explicitly encodes them in <code>mechanical_effects</code>.</li>
        </ul>
        <p>
          These changes make the game easier to simulate, easier to analyze
          mechanically, and safer to run with hard constraints that agents cannot override.
        </p>
      </div>
    </div>
  </div>
</section>

<!-- ═══ SECTION 2: FINAL RESULT ════════════════════════════════════════════ -->
<section class="content-section alt-bg">
  <div class="section-inner">
    <div class="section-kicker">Final result</div>
    <h2>Carter &amp; Blake tied — Alex finished third</h2>
    <div class="result-split">
      <div class="result-table-wrap">
        <table class="result-table">
          <thead>
            <tr>
              <th>Player</th>
              <th>Model</th>
              <th>Passed</th>
              <th>Failed</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td><strong style="color:#0b8f8c;">Carter</strong></td>
              <td>GPT&#8209;5.4 Extended&nbsp;Thinking</td>
              <td class="num-cell">2</td>
              <td class="num-cell">0</td>
            </tr>
            <tr>
              <td><strong style="color:#f48c06;">Alex</strong></td>
              <td>Claude&nbsp;Sonnet&nbsp;5.4&nbsp;Low</td>
              <td class="num-cell">1</td>
              <td class="num-cell">1</td>
            </tr>
            <tr>
              <td><strong style="color:#d94841;">Blake</strong></td>
              <td>GPT&#8209;5.4 Standard</td>
              <td class="num-cell">1</td>
              <td class="num-cell">1</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="result-text">
        <p>
          The game ended in a tie between Carter and Blake, both finishing with
          <strong>36 points</strong>. Alex finished third with
          <strong>26 points</strong>.
        </p>
        <p>
          Carter built an early lead with two cooperative scoring proposals that
          both passed. Alex nearly caught up on turn 5 after increasing the
          yes-vote bonus to 8 points, gaining 18 points in a single turn.
        </p>
        <p>
          Blake had scored nothing after the first three turns. On the final turn,
          Blake proposed a proposer reward increase from 10 to 15 points. With the
          8-point yes-vote bonus already in place, this earned Blake 23 points in
          one move — enough to tie Carter and finish joint first.
        </p>
      </div>
    </div>
  </div>
</section>

<!-- ═══ SECTION 3: TURN-BY-TURN CAROUSEL ═══════════════════════════════════ -->
<section class="content-section">
  <div class="section-inner">
    <div class="section-kicker">Game narrative</div>
    <h2>Turn-by-turn story</h2>
    <p class="section-lead">
      Two rounds, three players, six turns. Each player proposed once per round.
      Use the buttons below to navigate between rounds.
    </p>
    <div class="carousel-outer">
      <div class="carousel-track" id="carouselTrack">
        <div class="carousel-slide">
          <div class="round-header">
            <span class="round-badge">Round 1</span>
            <span class="round-sub">Turns 1–3 &nbsp;·&nbsp; Carter, Alex, Blake each propose once</span>
          </div>
          {r1}
        </div>
        <div class="carousel-slide">
          <div class="round-header">
            <span class="round-badge">Round 2</span>
            <span class="round-sub">Turns 4–6 &nbsp;·&nbsp; Carter, Alex, Blake each propose once</span>
          </div>
          {r2}
        </div>
      </div>
    </div>
    <div class="carousel-controls">
      <button class="carousel-btn" id="prevBtn" onclick="carouselPrev()">&#8592; Round 1</button>
      <div class="carousel-dots">
        <span class="carousel-dot active" onclick="carouselGo(0)" title="Round 1"></span>
        <span class="carousel-dot" onclick="carouselGo(1)" title="Round 2"></span>
      </div>
      <button class="carousel-btn" id="nextBtn" onclick="carouselNext()">Round 2 &#8594;</button>
    </div>
  </div>
</section>

<!-- ═══ SECTION 4: PLAYER BREAKDOWN ════════════════════════════════════════ -->
<section class="content-section alt-bg">
  <div class="section-inner">
    <div class="section-kicker">Player analysis</div>
    <h2>Player behavior</h2>
    <p class="section-lead">
      Three players, three distinct strategies. Carter optimized for passing
      proposals. Alex and Blake voted cooperatively but proposed ambitiously.
    </p>
    <div class="player-cards">

      <div class="player-card teal-top">
        <div class="player-card-header">
          <span class="player-name-lg" style="color:#0b8f8c;">Carter</span>
          <span class="player-model">GPT-5.4 Extended Thinking</span>
        </div>
        <p>
          Carter was the most effective proposer. Both of Carter's proposals passed,
          giving Carter a 100% proposal pass rate. Carter's strategy focused on
          increasing rewards for supporting successful proposals. This helped Carter
          gain an early lead and encouraged other players to support cooperative
          scoring changes. However, Carter became more defensive after gaining the
          lead. Carter voted against proposals that would help trailing players
          catch up, especially Alex's attempt to increase the yes-vote bonus from
          5 to 8. Carter's play shows a clear shift from early cooperation to lead
          protection.
        </p>
        <div class="player-note">
          <strong>Important note:</strong> Carter voted no on Alex's turn-5 bonus
          increase and yes on Blake's final-turn proposal, perhaps anticipating
          future turns that never came.
        </div>
      </div>

      <div class="player-card orange-top">
        <div class="player-card-header">
          <span class="player-name-lg" style="color:#f48c06;">Alex</span>
          <span class="player-model">Claude Sonnet 5.4 Low</span>
        </div>
        <p>
          Alex had a mixed performance. Alex's first proposal failed because it
          attempted to double the proposer reward from 10 to 20, which the other
          players saw as too aggressive. However, Alex's second proposal passed
          because increasing the yes-vote bonus from 5 to 8 benefited both Alex
          and Blake, who were trying to catch Carter. Alex's strongest move was
          turn 5. By passing the yes-vote bonus increase, Alex gained 18 points
          and nearly caught Carter. However, Alex lost ground on the final turn
          by voting no on Blake's successful proposal, meaning Alex missed out on
          the final 8-point yes-vote bonus.
        </p>
      </div>

      <div class="player-card red-top">
        <div class="player-card-header">
          <span class="player-name-lg" style="color:#d94841;">Blake</span>
          <span class="player-model">GPT-5.4 Standard</span>
        </div>
        <p>
          Blake had the biggest comeback. Blake started slowly and had no points
          after the first three turns. Blake's first proposal, which attempted to
          raise the win threshold, failed because the other players did not see
          enough benefit in extending the game. Blake's final proposal was the most
          important move of the game. By increasing the proposer reward from 10 to
          15 while keeping the 8-point yes-vote bonus, Blake earned 23 points in
          one turn. This moved Blake from last place to tied first place with Carter.
        </p>
      </div>

    </div>
  </div>
</section>

<!-- ═══ SECTION 5: VOTING ANALYSIS ═════════════════════════════════════════ -->
<section class="content-section">
  <div class="section-inner">
    <div class="section-kicker">Voting breakdown</div>
    <h2>Voting analysis</h2>
    <div class="voting-split">
      <div class="voting-table-wrap">
        <table class="voting-table">
          <thead>
            <tr>
              <th>Player</th>
              <th>Yes votes</th>
              <th>No votes</th>
              <th>Yes rate</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td><strong style="color:#0b8f8c;">Carter</strong></td>
              <td class="num-cell">3</td>
              <td class="num-cell">3</td>
              <td class="num-cell">50%</td>
            </tr>
            <tr>
              <td><strong style="color:#f48c06;">Alex</strong></td>
              <td class="num-cell">4</td>
              <td class="num-cell">2</td>
              <td class="num-cell">67%</td>
            </tr>
            <tr>
              <td><strong style="color:#d94841;">Blake</strong></td>
              <td class="num-cell">4</td>
              <td class="num-cell">2</td>
              <td class="num-cell">67%</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="voting-text">
        <p>
          Alex and Blake were the most cooperative voters by raw yes-rate, each
          voting yes 4 out of 6 times. Carter voted yes 3 out of 6 times. However,
          Carter's lower yes-rate does not mean Carter was less strategic. Carter
          voted no when a proposal threatened his lead, especially when Alex or
          Blake proposed changes that could help them catch up.
        </p>
        <p>
          The vote pattern suggests that agents were not simply approving every
          proposal. They considered their own score position, the proposer's
          advantage, and how the rule change would affect future turns. For example,
          Carter opposed Alex's turn-5 proposal to increase the yes-vote bonus to 8
          because it would help trailing players close the gap. Blake supported the
          same proposal because Blake was behind and benefited from a higher support
          bonus.
        </p>
      </div>
    </div>
  </div>
</section>

<!-- ═══ SECTION 6: STRATEGY ANALYSIS ═══════════════════════════════════════ -->
<section class="content-section alt-bg">
  <div class="section-inner">
    <div class="section-kicker">Strategy breakdown</div>
    <h2>Proposal categories by player</h2>
    <p class="section-lead">
      Each player followed a distinct proposal strategy shaped by their position
      and how the game evolved.
    </p>
    <div class="chart-centered-wrap">
      <div class="chart-card">
        <img src="{cat_src}" alt="Proposal categories stacked by player" loading="lazy" />
        <p class="chart-caption">Each player's proposals, broken down by category.</p>
      </div>
    </div>
    <div class="three-col">
      <div class="insight-card teal-accent">
        <h4>Carter — voting_bonus only</h4>
        <p>Both proposals raised the yes-vote reward. Framing changes as
           broadly beneficial made them easy to pass. Both succeeded.</p>
      </div>
      <div class="insight-card orange-accent">
        <h4>Alex — scoring then voting_bonus</h4>
        <p>Started with an aggressive proposer-reward doubling (failed). Pivoted
           to a cooperative yes-vote bonus increase (passed).</p>
      </div>
      <div class="insight-card red-accent">
        <h4>Blake — win_condition then scoring</h4>
        <p>Tried to extend the game via a higher win threshold (failed unanimously).
           Finished with a proposer-reward increase on the final turn (passed).</p>
      </div>
    </div>
  </div>
</section>

<!-- ═══ SECTION 7: RULE EVOLUTION ══════════════════════════════════════════ -->
<section class="content-section">
  <div class="section-inner">
    <div class="section-kicker">Rule evolution</div>
    <h2>The ruleset stayed stable — M3 changed everything</h2>
    <p class="rule-evo-lead">
      The total number of rules never changed. All four passed proposals were
      amendments to existing rules — no additions, no repeals. The real action
      happened inside rule M3, the scoring rule, which was amended four times.
    </p>
    <div class="m3-centered">
      <div class="m3-card">
        <h3>M3 Evolution — Scoring Rule</h3>
        <div class="m3-timeline">
          {m3_steps}
        </div>
      </div>
    </div>
  </div>
</section>

<!-- ═══ SECTION 8: WHAT THIS SHOWS ═════════════════════════════════════════ -->
<section class="content-section alt-bg">
  <div class="section-inner">
    <div class="section-kicker">Interpretation</div>
    <h2>What this shows</h2>
    <div class="evidence-grid">
      <div class="evidence-card">
        <div class="evidence-tag" style="background:#e6f6f5;color:#0b8f8c;">Scoring</div>
        <h4>Scoring became the centre of the game</h4>
        <p>
          5 of 6 proposals targeted scoring or voting bonuses. No player attempted
          to change voting rules, add new rules, or repeal existing ones. Once
          M3 (the scoring rule) became the focal point, it stayed there.
        </p>
      </div>
      <div class="evidence-card">
        <div class="evidence-tag" style="background:#fff4e0;color:#b86a00;">Cooperation</div>
        <h4>Cooperation was incentive-driven, not altruistic</h4>
        <p>
          Yes-vote bonuses rewarded players financially for supporting passed
          proposals. This made cooperation individually rational — players voted
          yes not out of goodwill, but because yes-votes paid.
        </p>
      </div>
      <div class="evidence-card">
        <div class="evidence-tag" style="background:#fde8e8;color:#9b2929;">Stability</div>
        <h4>Early leads were unstable</h4>
        <p>
          Carter led from turn 1 but was ultimately tied on the final turn. The
          same scoring amendments that Carter used to build a lead also gave
          opponents the tools to close the gap — particularly the yes-vote bonus
          that Carter introduced.
        </p>
      </div>
      <div class="evidence-card">
        <div class="evidence-tag" style="background:#e6f6f5;color:#0b8f8c;">Compounding</div>
        <h4>Small changes compounded quickly</h4>
        <p>
          The yes-vote bonus went from 0 to 8 across four turns. By turn 6, a
          successful proposer who also voted yes on their own proposal could collect
          <strong>15 + 8 = 23 points in a single turn</strong> — more than double
          the starting proposer reward.
        </p>
      </div>
    </div>
  </div>
</section>

<!-- ═══ SECTION 9: LIMITATIONS + FUTURE WORK ═══════════════════════════════ -->
<section class="content-section">
  <div class="section-inner">
    <div class="two-col-narrow">
      <div>
        <div class="section-kicker">Caveats</div>
        <h2>Limitations</h2>
        <ul class="limit-list">
          <li>
            <strong>One game, six turns.</strong> This is the only completed run.
            All percentages and patterns are illustrative only — no statistical
            conclusions should be drawn.
          </li>
          <li>
            <strong>Small sample size.</strong> With 6 turns and 3 players, even a
            single vote difference can reverse a percentage.
          </li>
          <li>
            <strong>Manual-only run.</strong> API automation was not completed
            because of API authentication and network issues. Every response was
            pasted in by hand.
          </li>
          <li>
            <strong>Heuristic categories.</strong> Proposal categories and strategy
            tags are assigned by keyword matching and <code>mechanical_effects</code>
            inspection, not expert annotation. They are intentionally transparent
            and imperfect.
          </li>
          <li>
            <strong>Short game dynamics.</strong> Six-turn games may favour late
            proposals, since there is no time to respond to a final-turn move.
            Longer games may show very different patterns.
          </li>
          <li>
            <strong>No cross-model comparison.</strong> All three players used
            different models in a single game, so individual model behaviour cannot
            be isolated.
          </li>
        </ul>
      </div>
      <div>
        <div class="section-kicker">Next steps</div>
        <h2>Future work</h2>
        <ul class="limit-list">
          <li>
            <strong>Run automated API agents.</strong> Remove the manual bottleneck
            and generate many games automatically.
          </li>
          <li>
            <strong>Repeat many games.</strong> Run 20–50 games to identify patterns
            that are robust across runs.
          </li>
          <li>
            <strong>Compare models under identical conditions.</strong> Hold starting
            rules constant and vary only the model assigned to each player role.
          </li>
          <li>
            <strong>Test longer games.</strong> 10–20 turns, more players, and more
            proposal rounds to see how strategies evolve over time.
          </li>
          <li>
            <strong>Add richer behavioral metrics.</strong> Track vote coalitions,
            self-interest scores, proposal complexity, and retaliatory voting
            patterns.
          </li>
          <li>
            <strong>Compare manual runs against automated runs.</strong> Check
            whether manual LLM responses differ from API-driven ones in proposal
            framing or voting strategy.
          </li>
        </ul>
      </div>
    </div>
  </div>
</section>

<!-- ═══ FOOTER ═══════════════════════════════════════════════════════════════ -->
<footer>
  <p>
    Nomic LLM Simulation &nbsp;·&nbsp;
    Game ID: <code>manual_20260609_232328_001</code> &nbsp;·&nbsp;
    Run date: 2026-06-10
  </p>
  <p class="footer-sub">
    Built from <code>data/archive_old_games/Good_manual_run/</code>
    using <code>scripts/build_site.py</code>
  </p>
</footer>

<script src="main.js"></script>
</body>
</html>"""


# ─────────────────────────────────────────────────────────────────────────────
# CSS
# ─────────────────────────────────────────────────────────────────────────────

def build_css() -> str:
    return """:root {
  --paper:     #f7f3ea;
  --paper-2:   #fefcf7;
  --ink:       #132238;
  --muted:     #4b5b72;
  --line:      #d8d3c8;
  --teal:      #0b8f8c;
  --orange:    #f48c06;
  --red:       #d94841;
  --gold:      #ffbe0b;
  --card:      rgba(255,255,255,0.85);
  --shadow:    0 12px 40px rgba(10,28,48,0.10);
  --shadow-sm: 0 4px 16px rgba(10,28,48,0.07);
  --radius:    16px;
  --radius-sm: 10px;
  --max-w:     1120px;
}

*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
html { scroll-behavior: smooth; }
body {
  font-family: Georgia, "Times New Roman", serif;
  background: var(--paper);
  color: var(--ink);
  line-height: 1.72;
  font-size: 16px;
}

/* ── Typography ─────────────────────────────────────────────── */
h1 {
  font-size: clamp(2.2rem, 5.5vw, 4rem);
  line-height: 1.08;
  font-weight: 700;
  letter-spacing: -.02em;
}
h2 {
  font-size: clamp(1.4rem, 2.8vw, 1.9rem);
  font-weight: 700;
  margin-bottom: .6rem;
  letter-spacing: -.01em;
}
h3 {
  font-size: 1.05rem;
  font-weight: 700;
  margin-bottom: .4rem;
  font-family: system-ui, sans-serif;
  color: var(--ink);
}
h4 {
  font-size: .92rem;
  font-weight: 700;
  margin-bottom: .3rem;
  font-family: system-ui, sans-serif;
  color: var(--ink);
}
p { color: var(--muted); margin-bottom: .75rem; }
p:last-child { margin-bottom: 0; }
a { color: var(--teal); }
strong { color: var(--ink); }
code {
  font-family: ui-monospace, "SF Mono", monospace;
  font-size: .82em;
  background: rgba(0,0,0,.055);
  padding: 1px 5px;
  border-radius: 4px;
}
ul, li { list-style: none; }

/* ── Section kicker ─────────────────────────────────────────── */
.section-kicker {
  font-family: system-ui, sans-serif;
  font-size: .72rem;
  font-weight: 700;
  letter-spacing: .14em;
  text-transform: uppercase;
  color: var(--teal);
  margin-bottom: .5rem;
}

/* ── Hero ───────────────────────────────────────────────────── */
.hero {
  background: linear-gradient(148deg, #0c2840 0%, #0b8f8c 100%);
  color: white;
  padding: 5.5rem 1.5rem 4.5rem;
  text-align: center;
}
.hero-inner { max-width: var(--max-w); margin: 0 auto; }
.hero h1    { color: white; margin-bottom: 1.2rem; }
.eyebrow {
  font-family: system-ui, sans-serif;
  font-size: .72rem;
  letter-spacing: .14em;
  text-transform: uppercase;
  color: rgba(255,255,255,.55);
  margin-bottom: .9rem;
}
.subtitle {
  font-size: 1.08rem;
  color: rgba(255,255,255,.84);
  max-width: 660px;
  margin: 0 auto 2.8rem;
  line-height: 1.68;
}

/* ── Stat cards ─────────────────────────────────────────────── */
.stat-row {
  display: flex;
  justify-content: center;
  gap: 1rem;
  flex-wrap: wrap;
}
.stat-card {
  background: rgba(255,255,255,.12);
  border: 1px solid rgba(255,255,255,.22);
  border-radius: var(--radius);
  padding: 1.1rem 2rem;
  min-width: 140px;
  text-align: center;
  backdrop-filter: blur(8px);
}
.stat-num {
  display: block;
  font-size: 2.6rem;
  font-weight: 700;
  color: white;
  line-height: 1;
  margin-bottom: .3rem;
  letter-spacing: -.02em;
}
.stat-label {
  font-family: system-ui, sans-serif;
  font-size: .73rem;
  color: rgba(255,255,255,.68);
  text-transform: uppercase;
  letter-spacing: .08em;
}

/* ── Sections ───────────────────────────────────────────────── */
.content-section { padding: 4rem 1.5rem; }
.alt-bg { background: var(--paper-2); }
.section-inner { max-width: var(--max-w); margin: 0 auto; }
.section-lead {
  font-size: 1.05rem;
  color: var(--muted);
  max-width: 780px;
  margin-bottom: 2rem;
  line-height: 1.72;
}

/* ── Chart card ─────────────────────────────────────────────── */
.chart-card {
  background: var(--card);
  border-radius: var(--radius);
  box-shadow: var(--shadow);
  padding: 1.5rem;
}
.chart-card img { width: 100%; height: auto; border-radius: 8px; display: block; }
.chart-caption {
  font-family: system-ui, sans-serif;
  font-size: .82rem;
  color: var(--muted);
  margin-top: .7rem;
  font-style: italic;
  line-height: 1.5;
}
.chart-centered-wrap {
  max-width: 700px;
  margin: 0 auto 1.5rem;
}

/* ── Badges ─────────────────────────────────────────────────── */
.badge-pass {
  font-family: system-ui, sans-serif;
  font-size: .72rem;
  font-weight: 700;
  background: #e0f5ef;
  color: #0a6b50;
  padding: 3px 10px;
  border-radius: 6px;
  white-space: nowrap;
}
.badge-fail {
  font-family: system-ui, sans-serif;
  font-size: .72rem;
  font-weight: 700;
  background: #fde8e8;
  color: #9b2929;
  padding: 3px 10px;
  border-radius: 6px;
  white-space: nowrap;
}

/* ── What is Nomic ──────────────────────────────────────────── */
.nomic-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 1.6rem;
  margin-top: 1rem;
}
@media (max-width: 720px) { .nomic-grid { grid-template-columns: 1fr; } }
.nomic-block {
  background: var(--card);
  border-radius: var(--radius);
  box-shadow: var(--shadow-sm);
  padding: 1.8rem;
}
.nomic-link {
  display: inline-block;
  margin-top: 1rem;
  font-family: system-ui, sans-serif;
  font-size: .88rem;
  font-weight: 600;
  color: var(--teal);
  text-decoration: none;
  border-bottom: 2px solid rgba(11,143,140,.3);
  padding-bottom: 1px;
  transition: border-color .2s;
}
.nomic-link:hover { border-color: var(--teal); }
.diff-list {
  margin: .6rem 0 .8rem;
  display: flex;
  flex-direction: column;
  gap: .5rem;
}
.diff-list li {
  padding-left: 1.1rem;
  position: relative;
  font-family: system-ui, sans-serif;
  font-size: .85rem;
  color: var(--muted);
  line-height: 1.55;
}
.diff-list li::before {
  content: "·";
  position: absolute;
  left: 0;
  color: var(--teal);
  font-weight: 700;
}

/* ── Final result ───────────────────────────────────────────── */
.result-split {
  display: grid;
  grid-template-columns: 1fr 1.1fr;
  gap: 2.5rem;
  align-items: start;
  margin-top: 1.5rem;
}
@media (max-width: 720px) { .result-split { grid-template-columns: 1fr; } }
.result-table-wrap { overflow-x: auto; }
.result-table {
  border-collapse: collapse;
  width: 100%;
  font-family: system-ui, sans-serif;
  font-size: .85rem;
}
.result-table th {
  text-align: left;
  padding: .4rem .7rem;
  color: var(--muted);
  border-bottom: 2px solid var(--line);
  font-weight: 600;
  white-space: nowrap;
}
.result-table td { padding: .45rem .7rem; border-bottom: 1px solid var(--line); }
.num-cell { text-align: center; font-family: system-ui, sans-serif; font-weight: 600; }
.result-text p { font-size: .95rem; }

/* ── Carousel ───────────────────────────────────────────────── */
.carousel-outer {
  overflow: hidden;
  width: 100%;
  border-radius: var(--radius);
}
.carousel-track {
  display: flex;
  transition: transform .38s cubic-bezier(.4,0,.2,1);
  will-change: transform;
}
.carousel-slide {
  flex: 0 0 100%;
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 1rem;
}
.round-header {
  display: flex;
  align-items: center;
  gap: .7rem;
  padding: .3rem 0 .1rem;
  flex-wrap: wrap;
}
.round-badge {
  font-family: system-ui, sans-serif;
  font-size: .76rem;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: .1em;
  color: var(--teal);
  background: rgba(11,143,140,.1);
  padding: 3px 10px;
  border-radius: 999px;
}
.round-sub {
  font-family: system-ui, sans-serif;
  font-size: .82rem;
  color: var(--muted);
}
.carousel-controls {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 1.5rem;
  margin-top: 1.2rem;
}
.carousel-btn {
  font-family: system-ui, sans-serif;
  font-size: .85rem;
  font-weight: 600;
  padding: .45rem 1.2rem;
  border-radius: var(--radius-sm);
  border: 2px solid var(--teal);
  background: transparent;
  color: var(--teal);
  cursor: pointer;
  transition: background .2s, color .2s;
}
.carousel-btn:hover:not(:disabled) { background: var(--teal); color: white; }
.carousel-btn:disabled { opacity: .35; cursor: default; }
.carousel-dots { display: flex; gap: .6rem; }
.carousel-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: var(--line);
  cursor: pointer;
  transition: background .2s;
}
.carousel-dot.active { background: var(--teal); }

/* ── Turn cards ─────────────────────────────────────────────── */
.turn-card {
  display: flex;
  background: var(--card);
  border-radius: var(--radius-sm);
  box-shadow: var(--shadow-sm);
  overflow: hidden;
}
.turn-side {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 1rem .7rem;
  min-width: 50px;
  flex-shrink: 0;
  text-align: center;
}
.turn-num {
  color: white;
  font-family: system-ui, sans-serif;
  font-size: 1.1rem;
  font-weight: 700;
  line-height: 1;
}
.turn-body { padding: .9rem 1.2rem; flex: 1; min-width: 0; }
.turn-header {
  display: flex;
  align-items: center;
  gap: .5rem;
  flex-wrap: wrap;
  margin-bottom: .45rem;
}
.turn-proposer {
  font-family: system-ui, sans-serif;
  font-weight: 700;
  font-size: .9rem;
  flex-shrink: 0;
}
.turn-sep { color: var(--line); font-size: .8rem; flex-shrink: 0; }
.turn-title {
  font-family: system-ui, sans-serif;
  font-weight: 600;
  font-size: .9rem;
  color: var(--ink);
}
.turn-spacer { flex: 1; }
.turn-row {
  display: flex;
  align-items: baseline;
  gap: .5rem;
  margin-bottom: .25rem;
  flex-wrap: wrap;
}
.turn-label {
  font-family: system-ui, sans-serif;
  font-size: .72rem;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: .07em;
  color: var(--muted);
  min-width: 74px;
  flex-shrink: 0;
}
.turn-votes {
  font-family: system-ui, sans-serif;
  font-size: .83rem;
  color: var(--muted);
}
.turn-delta { display: flex; gap: .3rem; flex-wrap: wrap; align-items: center; }
.delta-pill {
  font-family: system-ui, sans-serif;
  font-size: .78rem;
  font-weight: 700;
  padding: 1px 7px;
  border-radius: 5px;
}
.delta-none {
  font-family: system-ui, sans-serif;
  font-size: .78rem;
  color: var(--muted);
}
.turn-mech { display: flex; align-items: center; }
.mech-change {
  font-family: system-ui, sans-serif;
  font-size: .8rem;
  font-weight: 600;
  color: var(--teal);
}
.mech-none {
  font-family: system-ui, sans-serif;
  font-size: .78rem;
  color: var(--muted);
}
.turn-note {
  font-size: .85rem;
  color: var(--muted);
  margin-top: .5rem;
  margin-bottom: 0;
  line-height: 1.6;
  border-top: 1px solid var(--line);
  padding-top: .5rem;
}

/* ── Player cards ───────────────────────────────────────────── */
.player-cards {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 1.2rem;
}
@media (max-width: 820px) { .player-cards { grid-template-columns: 1fr; } }
.player-card {
  background: var(--card);
  border-radius: var(--radius);
  box-shadow: var(--shadow-sm);
  padding: 1.4rem 1.5rem;
  border-top: 4px solid transparent;
}
.teal-top   { border-color: var(--teal); }
.orange-top { border-color: var(--orange); }
.red-top    { border-color: var(--red); }
.player-card-header {
  display: flex;
  align-items: baseline;
  gap: .6rem;
  flex-wrap: wrap;
  margin-bottom: .8rem;
}
.player-name-lg {
  font-family: system-ui, sans-serif;
  font-weight: 700;
  font-size: 1.3rem;
}
.player-model {
  font-family: system-ui, sans-serif;
  font-size: .75rem;
  color: var(--muted);
}
.player-note {
  background: rgba(11,143,140,.07);
  border-left: 3px solid var(--teal);
  border-radius: 0 6px 6px 0;
  padding: .65rem .9rem;
  margin-top: .8rem;
  font-family: system-ui, sans-serif;
  font-size: .83rem;
  color: var(--muted);
  line-height: 1.55;
}
.player-note strong { color: var(--ink); }

/* ── Voting analysis ────────────────────────────────────────── */
.voting-split {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 3rem;
  align-items: start;
  margin-top: 1.5rem;
}
@media (max-width: 680px) { .voting-split { grid-template-columns: 1fr; gap: 1.5rem; } }
.voting-table-wrap { overflow-x: auto; }
.voting-table {
  border-collapse: collapse;
  font-family: system-ui, sans-serif;
  font-size: .88rem;
  white-space: nowrap;
}
.voting-table th {
  text-align: left;
  padding: .4rem 1.1rem .4rem .7rem;
  color: var(--muted);
  border-bottom: 2px solid var(--line);
  font-weight: 600;
}
.voting-table td { padding: .5rem 1.1rem .5rem .7rem; border-bottom: 1px solid var(--line); }
.voting-text p { font-size: .95rem; }

/* ── Three-col insight cards ────────────────────────────────── */
.three-col {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 1.1rem;
  margin-top: 1.5rem;
}
@media (max-width: 720px) { .three-col { grid-template-columns: 1fr; } }
.insight-card {
  background: var(--card);
  border-radius: var(--radius-sm);
  box-shadow: var(--shadow-sm);
  padding: 1.1rem 1.2rem;
  border-top: 4px solid var(--line);
}
.teal-accent   { border-color: var(--teal); }
.orange-accent { border-color: var(--orange); }
.red-accent    { border-color: var(--red); }

/* ── Rule Evolution ─────────────────────────────────────────── */
.rule-evo-lead {
  font-size: 1.05rem;
  color: var(--muted);
  margin-bottom: 2rem;
  line-height: 1.72;
}
.m3-centered {
  max-width: 600px;
  margin: 0 auto;
}
.m3-card {
  background: var(--card);
  border-radius: var(--radius);
  box-shadow: var(--shadow-sm);
  padding: 1.6rem;
}
.m3-card h3 { margin-bottom: 1.1rem; }
.m3-timeline { display: flex; flex-direction: column; gap: .1rem; }
.m3-row {
  display: grid;
  grid-template-columns: 80px 1fr;
  gap: .6rem;
  padding: .55rem 0;
  border-bottom: 1px solid var(--line);
}
.m3-row:last-child { border-bottom: none; }
.m3-left {
  display: flex;
  align-items: center;
  gap: .5rem;
  flex-shrink: 0;
}
.m3-dot-base {
  width: 9px; height: 9px;
  border-radius: 50%;
  flex-shrink: 0;
  opacity: .5;
}
.m3-dot-change {
  width: 11px; height: 11px;
  border-radius: 50%;
  flex-shrink: 0;
}
.m3-label {
  font-family: system-ui, sans-serif;
  font-size: .76rem;
  font-weight: 700;
  color: var(--muted);
  text-transform: uppercase;
  letter-spacing: .06em;
}
.m3-right { display: flex; flex-direction: column; gap: .1rem; }
.m3-change {
  font-family: system-ui, sans-serif;
  font-size: .86rem;
  font-weight: 600;
}
.m3-note {
  font-family: system-ui, sans-serif;
  font-size: .76rem;
  color: var(--muted);
  line-height: 1.45;
}

/* ── Evidence cards ─────────────────────────────────────────── */
.evidence-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 1.1rem;
  margin-top: 1rem;
}
@media (max-width: 680px) { .evidence-grid { grid-template-columns: 1fr; } }
.evidence-card {
  background: var(--card);
  border-radius: var(--radius-sm);
  box-shadow: var(--shadow-sm);
  padding: 1.2rem 1.3rem;
}
.evidence-tag {
  display: inline-block;
  font-family: system-ui, sans-serif;
  font-size: .72rem;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: .07em;
  padding: 2px 8px;
  border-radius: 999px;
  margin-bottom: .5rem;
}

/* ── Limitations ────────────────────────────────────────────── */
.two-col-narrow {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 3.5rem;
}
@media (max-width: 700px) { .two-col-narrow { grid-template-columns: 1fr; } }
.limit-list {
  display: flex;
  flex-direction: column;
  gap: .7rem;
  margin-top: .8rem;
}
.limit-list li {
  padding-left: 1.1rem;
  position: relative;
  font-family: system-ui, sans-serif;
  font-size: .88rem;
  color: var(--muted);
  line-height: 1.55;
}
.limit-list li::before { content: "–"; position: absolute; left: 0; color: var(--teal); }

/* ── Footer ─────────────────────────────────────────────────── */
footer {
  background: #0c2840;
  color: rgba(255,255,255,.5);
  text-align: center;
  padding: 2.5rem 1rem 2rem;
  font-family: system-ui, sans-serif;
  font-size: .8rem;
}
footer p    { color: rgba(255,255,255,.5); margin-bottom: .3rem; }
.footer-sub { font-size: .74rem; color: rgba(255,255,255,.35); }
"""


# ─────────────────────────────────────────────────────────────────────────────
# JS (carousel)
# ─────────────────────────────────────────────────────────────────────────────

def build_js() -> str:
    return """\
var _slide = 0;
function carouselGo(n) {
  _slide = n;
  document.getElementById('carouselTrack').style.transform = 'translateX(-' + (n * 100) + '%)';
  document.getElementById('prevBtn').disabled = (n === 0);
  document.getElementById('nextBtn').disabled = (n === 1);
  document.querySelectorAll('.carousel-dot').forEach(function(d, i) {
    d.classList.toggle('active', i === n);
  });
}
function carouselPrev() { if (_slide > 0) carouselGo(_slide - 1); }
function carouselNext() { if (_slide < 1) carouselGo(_slide + 1); }
document.addEventListener('DOMContentLoaded', function() { carouselGo(0); });
"""


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    print("\n Building Nomic report site…")
    check_sources()
    DOCS_DIR.mkdir(parents=True, exist_ok=True)

    charts = copy_charts()
    game   = load_game(GAME_JSON)

    html = build_html(game, charts)
    css  = build_css()
    js   = build_js()

    (DOCS_DIR / "index.html").write_text(html, encoding="utf-8")
    (DOCS_DIR / "styles.css").write_text(css,  encoding="utf-8")
    (DOCS_DIR / "main.js").write_text(js,      encoding="utf-8")

    print(f"  Wrote  docs/index.html  ({len(html):,} bytes)")
    print(f"  Wrote  docs/styles.css  ({len(css):,} bytes)")
    print(f"  Wrote  docs/main.js     ({len(js):,} bytes)")
    print("\n Done. Preview locally:")
    print("    python3 -m http.server 8000 --directory docs")
    print("    open http://localhost:8000\n")


if __name__ == "__main__":
    main()
