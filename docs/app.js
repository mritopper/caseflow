"use strict";
(function () {
  const LOB = { online_store: "Online Store", digital_purchases: "Digital",
                repair_claims: "Repair claims", cross_lob: "Cross-LOB" };
  const QUEUES = {
    status_quo_rules: "Static rules, one ticket per alert",
    ml_tickets: "ML score, one ticket per alert",
    ml_plus_cases: "ML score + linked cases",
  };
  const STORE = "caseflow.decisions.v1";
  const state = { cases: [], metrics: null, lobs: [], uat: [], selected: null,
                  decisions: JSON.parse(localStorage.getItem(STORE) || "{}") };

  const $ = (s, el = document) => el.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const money = (n) => "$" + Math.round(n).toLocaleString("en-US");
  const pct = (n) => Math.round(n * 100) + "%";

  function saveDecisions() { localStorage.setItem(STORE, JSON.stringify(state.decisions)); }

  // ---------- tabs ----------
  document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll(".tabs button").forEach((x) => x.setAttribute("aria-selected", x === b));
    document.querySelectorAll(".view").forEach((v) => { v.hidden = v.id !== "view-" + b.dataset.view; });
  }));

  // ---------- queue ----------
  function filtered() {
    const q = $("#f-queue").value, p = $("#f-priority").value, st = $("#f-status").value;
    return state.cases.filter((c) => {
      if (q && c.queue !== q) return false;
      if (p && c.priority !== p) return false;
      const decided = !!state.decisions[c.id];
      if (st === "open" && decided) return false;
      if (st === "decided" && !decided) return false;
      return true;
    });
  }

  function renderList() {
    const list = filtered();
    const showTruth = $("#f-truth").checked;
    $("#queue-count").textContent = `${list.length} of ${state.cases.length} cases shown`;
    $("#case-list").innerHTML = list.map((c) => {
      const d = state.decisions[c.id];
      const truth = showTruth ? `<span class="badge ${c.truth.has_fraud ? "fraud" : "legit"}">${c.truth.has_fraud ? "fraud" : "legit"}</span>` : "";
      return `<li data-id="${c.id}" aria-current="${c.id === state.selected}" tabindex="0">
        <div class="row1"><span class="badge ${c.priority}">${c.priority}</span>
          <span class="id">${c.id}</span>${d ? `<span class="badge decided">${esc(d.decision)}</span>` : ""}${truth}
          <span class="amt">${money(c.exposure)}</span></div>
        <div class="row2">${esc(LOB[c.queue])} · ${c.alerts.length} alert${c.alerts.length > 1 ? "s" : ""} · ${c.accounts} account${c.accounts > 1 ? "s" : ""} · due ${esc(c.due.slice(5, 16))}</div>
      </li>`;
    }).join("");
    if (!list.some((c) => c.id === state.selected)) {
      state.selected = list.length ? list[0].id : null;
      if (state.selected) $(`#case-list li[data-id="${state.selected}"]`).setAttribute("aria-current", "true");
    }
    renderDetail();
  }

  function renderDetail() {
    const c = state.cases.find((x) => x.id === state.selected);
    const el = $("#case-detail");
    if (!c) { el.innerHTML = `<p class="muted">No cases match these filters.</p>`; return; }
    const d = state.decisions[c.id] || {};
    const showTruth = $("#f-truth").checked;
    const shared = Object.entries(c.shared).map(([k, v]) => `${v.length} shared ${k}${v.length > 1 ? "s" : ""} (${v.map(esc).join(", ")})`).join("; ");
    const rows = c.alerts.map((a) => `<tr>
        <td>${esc(a.when.slice(5, 16))}</td><td>${esc(LOB[a.lob])}</td>
        <td>${esc(a.account)}<div class="muted">${esc(a.device)}</div></td>
        <td class="num">${money(a.amount)}</td><td class="num">${a.score.toFixed(2)}</td>
        <td>${a.reasons.length ? `<ul class="reasons">${a.reasons.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>` : `<span class="muted">no strong signal</span>`}</td>
        ${showTruth ? `<td>${esc(a.truth)}</td>` : ""}
      </tr>`).join("");
    el.innerHTML = `
      <h2>${c.id} <span class="badge ${c.priority}">${c.priority}</span></h2>
      <div class="meta">
        <span>Queue: ${esc(LOB[c.queue])}</span><span>Opened ${esc(c.opened)}</span>
        <span>SLA ${c.sla_hours}h, due ${esc(c.due)}</span>
        <span>At risk ${money(c.exposure)}</span><span>Expected loss ${money(c.expected_loss)}</span>
        <span>~${c.review_minutes} min to review</span>
      </div>
      <div class="callout"><b>Summary</b>${esc(c.narrative)}</div>
      <div class="callout"><b>Suggested next step</b>${esc(c.playbook)}</div>
      ${shared ? `<p><span class="muted">Linked by:</span> ${shared}</p>` : ""}
      ${showTruth ? `<p><span class="muted">Simulated ground truth:</span> ${esc(c.truth.patterns.join(", "))}</p>` : ""}
      <div class="decide" role="group" aria-label="Decision">
        ${["Confirmed fraud", "Not fraud", "Needs info"].map((x) => `<button data-decision="${x}" aria-pressed="${d.decision === x}">${x}</button>`).join("")}
        <input id="note" placeholder="Note for the record (optional)" value="${esc(d.note || "")}">
        <button id="export" title="Download your decisions as labels for retraining">Export labels</button>
      </div>
      <div class="scroll-x"><table>
        <thead><tr><th>When</th><th>LOB</th><th>Account / device</th><th class="num">Amount</th><th class="num">Score</th><th>Reasons</th>${showTruth ? "<th>Truth</th>" : ""}</tr></thead>
        <tbody>${rows}</tbody></table></div>`;
    el.querySelectorAll("[data-decision]").forEach((b) => b.addEventListener("click", () => {
      state.decisions[c.id] = { decision: b.dataset.decision, note: $("#note").value,
                                at: new Date().toISOString() };
      saveDecisions(); renderList();
    }));
    $("#note").addEventListener("change", (e) => {
      if (state.decisions[c.id]) { state.decisions[c.id].note = e.target.value; saveDecisions(); }
    });
    $("#export").addEventListener("click", exportLabels);
  }

  function exportLabels() {
    const blob = new Blob([JSON.stringify(state.decisions, null, 1)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = "caseflow-labels.json"; a.click();
    URL.revokeObjectURL(a.href);
  }

  $("#case-list").addEventListener("click", (e) => {
    const li = e.target.closest("li[data-id]"); if (!li) return;
    state.selected = li.dataset.id; renderList();
  });
  $("#case-list").addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    const li = e.target.closest("li[data-id]"); if (li) { state.selected = li.dataset.id; renderList(); }
  });
  ["#f-queue", "#f-priority", "#f-status", "#f-truth"].forEach((s) => $(s).addEventListener("change", renderList));

  // ---------- impact ----------
  const tip = $("#tip");
  function showTip(e, text) { tip.textContent = text; tip.hidden = false;
    tip.style.left = Math.min(e.clientX + 12, innerWidth - 270) + "px"; tip.style.top = (e.clientY + 12) + "px"; }

  function panel(title, note, key, fmt, max) {
    const rows = Object.entries(QUEUES).map(([k, name]) => {
      const v = state.metrics.queues[k][key];
      const w = max ? Math.max(0.5, (v / max) * 100) : 0;
      const q = state.metrics.queues[k];
      const detail = `${name}: ${fmt(v)}. ${q.alerts_reviewed} alerts reviewed in ${q.units_reviewed} ${k === "ml_plus_cases" ? "cases" : "tickets"}.`;
      return `<div class="bar-row"><div class="label">${esc(name)}</div>
        <div class="bar-track"><div class="bar-hit" data-tip="${esc(detail)}">
          <div class="bar" style="width:calc((100% - 64px) * ${(w / 100).toFixed(4)})"></div><span class="bar-val">${fmt(v)}</span></div></div></div>`;
    }).join("");
    return `<div class="panel"><h3>${title}</h3><p class="note">${note}</p><div class="bars">${rows}</div></div>`;
  }

  function renderImpact() {
    const m = state.metrics, q = m.queues;
    const base = q.status_quo_rules, best = q.ml_plus_cases;
    const goodMax = Math.max(...Object.keys(QUEUES).map((k) => q[k].good_accounts_touched));
    const tableRows = Object.entries(QUEUES).map(([k, name]) => { const r = q[k]; return `<tr>
      <td>${esc(name)}</td><td class="num">${r.units_reviewed}</td><td class="num">${r.alerts_reviewed}</td>
      <td class="num">${pct(r.fraud_event_recall)}</td><td class="num">${pct(r.fraud_dollar_recall)}</td>
      <td class="num">${money(r.fraud_dollars_per_review_hour)}</td><td class="num">${pct(r.ring_coverage)}</td>
      <td class="num">${r.good_accounts_touched}</td></tr>`; }).join("");
    const lobRows = Object.entries(m.per_lob).map(([k, r]) => `<tr><td>${esc(LOB[k])}</td>
      <td class="num">${r.events.toLocaleString()}</td><td class="num">${(r.fraud_rate * 100).toFixed(1)}%</td>
      <td class="num">${r.pr_auc_champion.toFixed(3)}</td><td class="num">${r.pr_auc_challenger.toFixed(3)}</td>
      <td class="num">${pct(r.precision_at_alert_rate_champion)}</td><td class="num">${pct(r.precision_at_alert_rate_rules)}</td></tr>`).join("");
    $("#view-impact").innerHTML = `
      <h2>Same investigator time, three setups</h2>
      <p class="muted">Each setup gets ${m.review_minutes_per_day} review minutes a day for the ${m.test_days}-day evaluation window. A ticket, or the first alert in a case, takes 15 minutes; each extra linked alert takes 5. Synthetic data, seed ${m.seed}.</p>
      <div class="headline">
        <div><div class="big">${pct(base.fraud_event_recall)} → ${pct(best.fraud_event_recall)}</div><div class="cap">fraud events caught, rules vs ML + cases</div></div>
        <div><div class="big">${m.alerts} → ${m.cases}</div><div class="cap">alerts linked into cases (${pct(m.alert_to_case_compression)} fewer items to open)</div></div>
        <div><div class="big">${base.good_accounts_touched} → ${best.good_accounts_touched}</div><div class="cap">good customers touched by reviews</div></div>
      </div>
      <div class="panels">
        ${panel("Fraud events caught", "Share of all fraud events in the window", "fraud_event_recall", pct, 1)}
        ${panel("Fraud dollars caught", "Share of fraud value in the window", "fraud_dollar_recall", pct, 1)}
        ${panel("Good customers touched", "Legitimate accounts pulled into a review (lower is better)", "good_accounts_touched", (v) => String(v), goodMax)}
      </div>
      <h3>Table view</h3>
      <div class="scroll-x"><table><thead><tr><th>Setup</th><th class="num">Units worked</th><th class="num">Alerts reviewed</th>
        <th class="num">Fraud events caught</th><th class="num">Fraud $ caught</th><th class="num">$ caught per review hour</th>
        <th class="num">Fraud rings touched</th><th class="num">Good customers touched</th></tr></thead><tbody>${tableRows}</tbody></table></div>
      <p class="muted">Trade-off: linked cases review more alerts in the same time, so they catch more fraud but also touch more good customers than ML tickets alone (still fewer than static rules).</p>
      <h3>Model quality by line of business</h3>
      <div class="scroll-x"><table><thead><tr><th>Line of business</th><th class="num">Test events</th><th class="num">Fraud rate</th>
        <th class="num">PR-AUC, explainable champion</th><th class="num">PR-AUC, GBM challenger</th>
        <th class="num">Precision at alert volume, model</th><th class="num">Same, static rules</th></tr></thead><tbody>${lobRows}</tbody></table></div>
      <p class="muted">The gradient-boosted challenger scores higher. The logistic-regression champion stays in production for now because each score breaks down into the reason codes investigators see on every alert.</p>`;
    $("#view-impact").querySelectorAll("[data-tip]").forEach((el) => {
      el.addEventListener("mousemove", (e) => showTip(e, el.dataset.tip));
      el.addEventListener("mouseleave", () => { tip.hidden = true; });
    });
  }

  // ---------- lines of business ----------
  function renderLobs() {
    $("#view-lobs").innerHTML = `<p class="muted">Each line of business is one config file that maps its raw fields onto the shared schema. A line goes live only when every acceptance check passes; the checks re-run on every build.</p>` +
      state.uat.map((u) => {
        const cfg = state.lobs.find((l) => l.lob === u.lob);
        const map = Object.entries(cfg.mapping).map(([k, v]) => `<tr><td>${esc(k)}</td><td>${typeof v === "string" ? esc(v) : `<span class="muted">default ${esc(v.default)}</span>`}</td></tr>`).join("");
        const checks = u.checks.map((c) => `<tr><td>${esc(c.check)}</td><td class="${c.passed ? "pass" : "fail"}">${c.passed ? "pass" : "FAIL"}</td><td>${esc(c.detail)}</td></tr>`).join("");
        return `<div class="lob-card">
          <h3>${esc(u.display_name)} <span class="badge ${u.status === "live" ? "legit" : "P2"}">${esc(u.status)}</span></h3>
          <div class="meta"><span>Owner: ${esc(cfg.owner)}</span><span>SLA: P1 ${cfg.sla_hours.P1}h · P2 ${cfg.sla_hours.P2}h · P3 ${cfg.sla_hours.P3}h</span>
            <span class="${u.ready ? "pass" : "fail"}">Acceptance: ${u.passed}/${u.total} ${u.ready ? "passed, ready" : "blocked"}</span></div>
          <div class="lob-grid">
            <div><h4>Field mapping (shared schema ← raw feed)</h4><table><tbody>${map}</tbody></table></div>
            <div><h4>Acceptance checks</h4><div class="scroll-x"><table><tbody>${checks}</tbody></table></div></div>
          </div></div>`;
      }).join("");
  }

  // ---------- load ----------
  Promise.all(["cases", "metrics", "lobs", "uat"].map((n) => fetch(`data/${n}.json`).then((r) => r.json())))
    .then(([cases, metrics, lobs, uat]) => {
      state.cases = cases.cases; state.metrics = metrics; state.lobs = lobs; state.uat = uat;
      renderList(); renderImpact(); renderLobs();
    })
    .catch((err) => { $("#case-detail").innerHTML = `<p>Could not load data: ${esc(err.message)}. Serve this folder over HTTP.</p>`; });
})();
