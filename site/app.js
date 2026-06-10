// Nomic LLM Sim — GitHub Pages frontend
// Loads JSON from site/data/ and renders charts + tables.

const DATA = {
  summary: null,
  ruleEvolution: null,
  scoreTimeline: null,
  modelStats: null,
  notableTurns: null,
};

const MODEL_COLORS = ["#7c6ff7", "#4fc3f7", "#f9a825", "#4ade80", "#f87171"];

// ── Fetch helpers ────────────────────────────────────────────────────────────

async function fetchJSON(path) {
  try {
    const r = await fetch(path);
    if (!r.ok) return null;
    return r.json();
  } catch {
    return null;
  }
}

async function loadAll() {
  [DATA.summary, DATA.ruleEvolution, DATA.scoreTimeline, DATA.modelStats, DATA.notableTurns] =
    await Promise.all([
      fetchJSON("data/summary.json"),
      fetchJSON("data/rule_evolution.json"),
      fetchJSON("data/score_timeline.json"),
      fetchJSON("data/model_stats.json"),
      fetchJSON("data/notable_turns.json"),
    ]);
}

// ── Render helpers ───────────────────────────────────────────────────────────

function resultBadge(result) {
  const cls = `result result-${result}`;
  return `<span class="${cls}">${result.toUpperCase()}</span>`;
}

function tagBadge(tag) {
  return `<span class="tag tag-${tag}">${tag.replace(/_/g, " ")}</span>`;
}

function voteChip(player, vote) {
  return `<span class="vote-chip vote-${vote}">${player}: ${vote}</span>`;
}

function shortModel(id) {
  if (!id) return id;
  if (id.includes("gpt-4o")) return "GPT-4o mini";
  if (id.includes("gpt-4.1")) return "GPT-4.1 nano";
  if (id.includes("haiku")) return "Claude Haiku";
  if (id === "fake") return "FakeAgent";
  return id;
}

// ── Overview stats ───────────────────────────────────────────────────────────

function renderOverview() {
  if (!DATA.summary) return;
  const total = DATA.summary.length;
  const turns = DATA.summary.reduce((s, g) => s + g.total_turns, 0);
  const passed = DATA.summary.reduce((s, g) => s + g.proposals_passed, 0);
  const failed = DATA.summary.reduce((s, g) => s + g.proposals_failed, 0);
  document.getElementById("stat-games").textContent = total;
  document.getElementById("stat-turns").textContent = turns;
  document.getElementById("stat-passed").textContent = passed;
  document.getElementById("stat-failed").textContent = failed;
}

// ── Games table ──────────────────────────────────────────────────────────────

function renderGamesTable() {
  const wrap = document.getElementById("games-table-wrap");
  if (!DATA.summary || DATA.summary.length === 0) {
    wrap.innerHTML = '<div class="empty">No game data found. Run the experiments first.</div>';
    return;
  }
  const rows = DATA.summary.map((g) => {
    const scores = Object.entries(g.final_scores)
      .map(([k, v]) => `${k}: <strong>${v}</strong>`)
      .join(" · ");
    const type = g.experiment_type === "mixed"
      ? `<span class="tag tag-threshold_change">MIXED</span>`
      : `<span class="tag tag-final_turn">BASELINE</span>`;
    return `<tr>
      <td>${g.game_id}</td>
      <td>${type}</td>
      <td><strong>${g.winner}</strong></td>
      <td>${scores}</td>
      <td>${g.total_turns}</td>
      <td>${g.proposals_passed}</td>
      <td>${g.proposals_failed}</td>
      <td><a href="../data/games/${g.game_id}.json" target="_blank">JSON</a></td>
    </tr>`;
  });

  wrap.innerHTML = `
    <table>
      <thead><tr>
        <th>Game</th><th>Type</th><th>Winner</th><th>Final Scores</th>
        <th>Turns</th><th>Passed</th><th>Failed</th><th>Log</th>
      </tr></thead>
      <tbody>${rows.join("")}</tbody>
    </table>`;
}

// ── Charts ───────────────────────────────────────────────────────────────────

function chartDefaults() {
  return {
    responsive: true,
    plugins: {
      legend: { labels: { color: "#8b8fa8", font: { size: 11 } } },
    },
    scales: {
      x: { ticks: { color: "#8b8fa8" }, grid: { color: "#2e3248" } },
      y: { ticks: { color: "#8b8fa8" }, grid: { color: "#2e3248" } },
    },
  };
}

function renderScoreChart() {
  if (!DATA.scoreTimeline) return;
  const mixed = DATA.scoreTimeline.filter((g) =>
    DATA.summary?.find((s) => s.game_id === g.game_id && s.experiment_type === "mixed")
  ).slice(0, 3);  // first 3 mixed games for readability

  const ctx = document.getElementById("chart-scores").getContext("2d");
  const datasets = [];
  let colorIdx = 0;

  for (const game of mixed) {
    for (const player of game.players) {
      datasets.push({
        label: `${player} (${game.game_id})`,
        data: game.timeline.map((t) => ({ x: t.turn, y: t[player] ?? 0 })),
        borderColor: MODEL_COLORS[colorIdx % MODEL_COLORS.length],
        backgroundColor: "transparent",
        tension: 0.3,
        pointRadius: 3,
      });
      colorIdx++;
    }
  }

  new Chart(ctx, {
    type: "line",
    data: { datasets },
    options: {
      ...chartDefaults(),
      parsing: false,
      scales: {
        ...chartDefaults().scales,
        x: { ...chartDefaults().scales.x, type: "linear", title: { display: true, text: "Turn", color: "#8b8fa8" } },
        y: { ...chartDefaults().scales.y, title: { display: true, text: "Score", color: "#8b8fa8" } },
      },
    },
  });
}

function renderRuleChart() {
  if (!DATA.ruleEvolution) return;
  const ctx = document.getElementById("chart-rules").getContext("2d");
  const datasets = DATA.ruleEvolution.slice(0, 6).map((g, i) => ({
    label: g.game_id,
    data: g.evolution.map((e) => ({ x: e.turn, y: e.rule_count })),
    borderColor: MODEL_COLORS[i % MODEL_COLORS.length],
    backgroundColor: "transparent",
    tension: 0.3,
    pointRadius: 2,
  }));

  new Chart(ctx, {
    type: "line",
    data: { datasets },
    options: {
      ...chartDefaults(),
      parsing: false,
      scales: {
        ...chartDefaults().scales,
        x: { ...chartDefaults().scales.x, type: "linear", title: { display: true, text: "Turn", color: "#8b8fa8" } },
        y: { ...chartDefaults().scales.y, title: { display: true, text: "Total rules", color: "#8b8fa8" } },
      },
    },
  });
}

function renderWinRateChart() {
  if (!DATA.modelStats) return;
  const ctx = document.getElementById("chart-winrates").getContext("2d");
  const labels = DATA.modelStats.map((m) => shortModel(m.model_id));
  const data = DATA.modelStats.map((m) => +(m.win_rate * 100).toFixed(1));

  new Chart(ctx, {
    type: "bar",
    data: {
      labels,
      datasets: [{
        label: "Win Rate (%)",
        data,
        backgroundColor: MODEL_COLORS.slice(0, labels.length),
      }],
    },
    options: {
      ...chartDefaults(),
      plugins: { legend: { display: false } },
      scales: {
        ...chartDefaults().scales,
        y: { ...chartDefaults().scales.y, max: 100, title: { display: true, text: "Win %", color: "#8b8fa8" } },
      },
    },
  });
}

function renderYesRateChart() {
  if (!DATA.modelStats) return;
  const ctx = document.getElementById("chart-yesrate").getContext("2d");
  const labels = DATA.modelStats.map((m) => shortModel(m.model_id));
  const data = DATA.modelStats.map((m) => +(m.yes_rate * 100).toFixed(1));

  new Chart(ctx, {
    type: "bar",
    data: {
      labels,
      datasets: [{
        label: "Yes Rate (%)",
        data,
        backgroundColor: MODEL_COLORS.slice(0, labels.length),
      }],
    },
    options: {
      ...chartDefaults(),
      plugins: { legend: { display: false } },
      scales: {
        ...chartDefaults().scales,
        y: { ...chartDefaults().scales.y, max: 100, title: { display: true, text: "Yes vote %", color: "#8b8fa8" } },
      },
    },
  });
}

// ── Notable turns ─────────────────────────────────────────────────────────────

function renderNotable() {
  const wrap = document.getElementById("notable-list");
  if (!DATA.notableTurns || DATA.notableTurns.length === 0) {
    wrap.innerHTML = '<div class="empty">No notable turns extracted yet.</div>';
    return;
  }

  const cards = DATA.notableTurns.map((t) => {
    const tags = t.tags.map(tagBadge).join(" ");
    const votes = Object.entries(t.votes || {})
      .map(([p, v]) => voteChip(p, v))
      .join(" ");
    return `
      <div class="notable-card">
        <div class="meta">
          Game <strong>${t.game_id}</strong> · Turn ${t.turn_number} ·
          Proposed by <strong>${t.current_player}</strong>
          ${resultBadge(t.proposal_result)}
        </div>
        <div>${tags}</div>
        <div class="proposal">"${t.proposal_title}"</div>
        <div class="reasoning">${t.proposal_text}</div>
        ${votes ? `<div class="votes-row">${votes}</div>` : ""}
      </div>`;
  });

  wrap.innerHTML = cards.join("");
}

// ── Model stats table ─────────────────────────────────────────────────────────

function renderModelTable() {
  const wrap = document.getElementById("model-table-wrap");
  if (!DATA.modelStats || DATA.modelStats.length === 0) {
    wrap.innerHTML = '<div class="empty">No model stats yet.</div>';
    return;
  }

  const rows = DATA.modelStats.map((m) => `
    <tr>
      <td><strong>${shortModel(m.model_id)}</strong></td>
      <td>${m.games_played}</td>
      <td>${m.wins}</td>
      <td>${(m.win_rate * 100).toFixed(0)}%</td>
      <td>${m.votes_yes}</td>
      <td>${m.votes_no}</td>
      <td>${(m.yes_rate * 100).toFixed(0)}%</td>
    </tr>`);

  wrap.innerHTML = `
    <table>
      <thead><tr>
        <th>Model</th><th>Games</th><th>Wins</th><th>Win Rate</th>
        <th>Yes Votes</th><th>No Votes</th><th>Yes Rate</th>
      </tr></thead>
      <tbody>${rows.join("")}</tbody>
    </table>`;
}

// ── Nav active state on scroll ────────────────────────────────────────────────

function initNav() {
  const sections = document.querySelectorAll("section[id]");
  const navLinks = document.querySelectorAll("nav a");
  const observer = new IntersectionObserver(
    (entries) => {
      entries.forEach((e) => {
        if (e.isIntersecting) {
          navLinks.forEach((a) => a.classList.remove("active"));
          const link = document.querySelector(`nav a[href="#${e.target.id}"]`);
          if (link) link.classList.add("active");
        }
      });
    },
    { rootMargin: "-30% 0px -60% 0px" }
  );
  sections.forEach((s) => observer.observe(s));
}

// ── Bootstrap ─────────────────────────────────────────────────────────────────

(async () => {
  await loadAll();
  renderOverview();
  renderGamesTable();
  renderScoreChart();
  renderRuleChart();
  renderWinRateChart();
  renderYesRateChart();
  renderNotable();
  renderModelTable();
  initNav();
})();
