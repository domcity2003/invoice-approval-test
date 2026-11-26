"use strict";

const $ = (s) => document.querySelector(s);
const state = { cases: [], selected: null, detail: null, tab: "match", action: null, request: 0 };
const money = (cents) =>
  new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(cents / 100);
const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
const badge = (action, label) =>
  `<span class="badge ${esc(action.toLowerCase())}">${esc(label || { APPROVE: "Ready", HOLD: "Hold", ESCALATE: "Escalate", VOID: "Voided" }[action] || action)}</span>`;

function evidenceLabel(id) {
  const field = id.split(".").pop();
  const labels = {
    billed: "Billed",
    received: "Received",
    previously_approved: "Prior approvals",
    available: "Available",
    ordered: "Ordered",
    vendor_id: "Vendor reference",
    po_id: "PO reference",
    date: "Invoice date",
    number: "Invoice number",
    status: "Prior status",
    total_cents: "Invoice total",
    calculated_total_cents: "Line total",
    unit_price_cents: id.startsWith("po.") ? "PO unit price" : "Billed unit price",
    item: "Item",
    unit: "Unit",
    po_line_id: "PO line",
    currency: "Currency",
    other_charges_cents: "Other charges",
  };
  return labels[field] || "Source record";
}

async function api(path, body) {
  if (window.INVOICE_PREVIEW) {
    if (body !== undefined)
      throw new Error(
        "This preview is read-only. Start the local app to record decisions or import evidence.",
      );
    if (path === "/api/cases") return window.INVOICE_PREVIEW.cases;
    if (path === "/api/evaluation") return window.INVOICE_PREVIEW.evaluation;
    const id = decodeURIComponent(path.split("/")[3] || "");
    const selected = window.INVOICE_PREVIEW.cases.find((c) => c.case.id === id);
    if (!selected) throw new Error("Case not found in preview.");
    return selected;
  }
  const response = await fetch(
    path,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
  );
  const data = await response.json();
  if (!response.ok) {
    const detail =
      typeof data.detail === "string"
        ? data.detail
        : (data.detail || [])
            .map((e) => `${e.loc?.slice(1).join(".") || "Input"}: ${e.msg}`)
            .join("; ");
    throw new Error(detail || "The request could not be completed.");
  }
  return data;
}

function notice(message) {
  $("#notice").textContent = message;
  $("#notice").hidden = !message;
}

function renderSummary() {
  const open = state.cases.filter((c) => !["APPROVE", "VOID"].includes(c.status));
  const ready = open.filter((c) => c.result.action === "APPROVE");
  const exposure = open
    .filter((c) => c.case.invoice.currency === "USD")
    .reduce((a, c) => a + c.case.invoice.total_cents, 0);
  const shortfall = open.reduce((a, c) => a + c.result.unsupported_cents, 0);
  $("#summary").innerHTML = [
    ["Open invoices", open.length, "Awaiting a final decision"],
    ["Ready to approve", ready.length, "No blocking rule findings"],
    ["Open invoice value", money(exposure), "USD invoices in this queue"],
    ["Receipt shortfall", money(shortfall), "At PO prices · not savings"],
  ]
    .map(
      ([label, value, context]) =>
        `<div class="summary-item"><div class="label">${esc(label)}</div><div class="value">${esc(value)}</div><div class="context">${esc(context)}</div></div>`,
    )
    .join("");
}

function renderQueue() {
  const term = $("#search").value.toLowerCase().trim();
  const filter = $("#filter").value;
  const visible = state.cases.filter((row) => {
    const inv = row.case.invoice;
    if (term && !`${inv.vendor_name} ${inv.number} ${row.case.title}`.toLowerCase().includes(term))
      return false;
    if (filter === "open" && ["APPROVE", "VOID"].includes(row.status)) return false;
    if (
      filter === "ready" &&
      (row.result.action !== "APPROVE" || ["APPROVE", "VOID"].includes(row.status))
    )
      return false;
    if (
      filter === "blocked" &&
      (row.result.action === "APPROVE" || ["APPROVE", "VOID"].includes(row.status))
    )
      return false;
    if (filter === "reviewed" && row.status === "REVIEW") return false;
    return true;
  });
  $("#queue-count").textContent = visible.length;
  $("#queue-list").innerHTML = visible.length
    ? visible
        .map((row) => {
          const inv = row.case.invoice;
          const action = row.status === "REVIEW" ? row.result.action : row.status;
          const label = row.status === "APPROVE" ? "Approved" : undefined;
          return `<button class="case-row ${state.selected === row.case.id ? "selected" : ""}" data-case="${esc(row.case.id)}" aria-pressed="${state.selected === row.case.id}">
      <span class="row-top"><span>${esc(inv.vendor_name)}</span><span class="amount">${inv.currency === "USD" ? esc(money(inv.total_cents)) : `${esc(inv.currency)} ${esc((inv.total_cents / 100).toFixed(2))}`}</span></span>
      <span class="row-bottom"><span>${esc(inv.number)}</span>${badge(action, label)}</span><span class="row-title">${esc(row.case.title)}</span></button>`;
        })
        .join("")
    : '<div class="empty">No invoices match this view.<br>Try another filter or search.</div>';
}

async function refresh(selected = state.selected) {
  state.cases = await api("/api/cases");
  renderSummary();
  renderQueue();
  await selectCase(selected || state.cases[0]?.case.id);
}

async function selectCase(id) {
  if (!id) {
    $("#case-detail").innerHTML =
      '<div class="empty">Import a synthetic invoice case to begin.</div>';
    return;
  }
  const requestId = ++state.request;
  state.selected = id;
  renderQueue();
  try {
    const detail = await api(`/api/cases/${encodeURIComponent(id)}`);
    if (requestId !== state.request) return;
    state.detail = detail;
    renderDetail();
  } catch (error) {
    if (requestId === state.request) notice(error.message);
  }
}

function matchView(data) {
  const { case: c, result: r } = data;
  const received = r.balances.reduce((a, b) => a + b.received, 0);
  const ordered = r.balances.reduce((a, b) => a + b.ordered, 0);
  const poTotal = c.po.lines.reduce((a, b) => a + b.quantity * b.unit_price_cents, 0);
  const e = data.explanation.displayed;
  return `<div class="source-cards">
    <div class="source-card"><div class="label">01 / Purchase order</div><div class="value">${esc(money(poTotal))}</div><div class="context">${c.po.lines.length} line${c.po.lines.length === 1 ? "" : "s"} · order value</div></div>
    <div class="source-card"><div class="label">02 / Goods received</div><div class="value">${received} <span class="muted">/ ${ordered}</span></div><div class="context">Units on matched PO lines</div></div>
    <div class="source-card"><div class="label">03 / Invoice</div><div class="value">${c.invoice.currency === "USD" ? esc(money(c.invoice.total_cents)) : esc(c.invoice.currency)}</div><div class="context">${esc(c.invoice.date)} · ${c.invoice.lines.length} line${c.invoice.lines.length === 1 ? "" : "s"}</div></div>
  </div>
  <div class="section-caption"><span>Quantity reconciliation</span><span>After prior approvals</span></div>
  <div class="table-scroll"><table class="match-table"><thead><tr><th>Item</th><th>Ordered</th><th>Received</th><th>Prior</th><th>Available</th><th>Billed</th></tr></thead><tbody>${r.balances.map((b) => `<tr><td>${esc(b.item)}</td><td>${b.ordered}</td><td>${b.received}</td><td>${b.previously_approved}</td><td>${b.available}</td><td class="${b.billed > b.available ? "cell-warning" : ""}">${b.billed}</td></tr>`).join("") || '<tr><td colspan="6">No PO line could be matched.</td></tr>'}</tbody></table></div>
  ${r.unsupported_cents ? `<div class="shortfall"><span>Amount without receipt support</span><strong>${esc(money(r.unsupported_cents))}</strong></div>` : ""}
  <p class="calculation-note">Available = the lower of ordered or received units, less prior approved units. Shortfalls use PO prices and exclude price differences.</p>
  <div class="explanation"><div class="explanation-head"><h3>Review explanation</h3><span>RULE TEMPLATE</span></div><p class="small">${esc(e.summary)}</p><ul>${e.claims.map((claim) => `<li>${esc(claim.text)}<div>${claim.evidence_ids.map((id) => `<button class="evidence-ref" data-evidence="${esc(id)}" title="View ${esc(id)}">${esc(evidenceLabel(id))}</button>`).join("")}</div></li>`).join("")}</ul><p class="next-step">${esc(e.next_step)}</p></div>`;
}

function recordsView(data) {
  const c = data.case;
  return `<div class="records-section"><div class="section-caption"><span>Evidence available at review</span></div><p class="small muted">Cutoff: ${esc(c.as_of)}. Later receipts are shown below but excluded from the calculation.</p></div>
    <div class="records-section"><h3>Matched evidence &amp; calculations</h3><table class="record-table"><tbody>${Object.entries(
      data.result.evidence,
    )
      .map(
        ([id, value]) =>
          `<tr id="ev-${esc(id)}"><th scope="row">${esc(id)}</th><td>${esc(value)}</td></tr>`,
      )
      .join("")}</tbody></table></div>
    <div class="records-section"><h3>Receipt records</h3>${c.receipts.length ? c.receipts.map((r) => `<div class="history-entry"><span class="mono">${esc(r.id)}</span><p>${r.quantity} ${esc(r.unit)} · ${esc(r.item)} · ${esc(r.vendor_id)}</p><small>Recorded ${esc(r.recorded_at)} ${r.recorded_at > c.as_of ? "· After cutoff; excluded" : "· Included if references match"}</small></div>`).join("") : '<p class="small muted">No receipt records are available.</p>'}</div>
    <div class="records-section"><h3>Prior invoices</h3>${c.prior_invoices.length ? c.prior_invoices.map((p) => `<div class="history-entry"><span class="mono">${esc(p.invoice.number)}</span><p>${esc(money(p.invoice.total_cents))} · ${esc(p.status)} · ${esc(p.invoice.date)}</p><small>Recorded ${esc(p.recorded_at)}</small></div>`).join("") : '<p class="small muted">No prior invoice records are available.</p>'}</div>
    ${c.invoice.note ? `<div class="records-section"><h3>Vendor note · untrusted document text</h3><p class="document-note">${esc(c.invoice.note)}</p></div>` : ""}
    <button class="text-link" id="receipt-open" ${["APPROVE", "VOID"].includes(data.status) ? "disabled" : ""}>Add receipt evidence</button>`;
}

function historyView(data) {
  if (!data.history.length)
    return '<div class="empty">No decisions recorded yet.<br>The first decision will appear here with its evidence snapshot.</div>';
  return data.history
    .map(
      (e) =>
        `<article class="history-entry"><div class="history-meta">${badge(e.action, e.action === "APPROVE" ? "Approved" : e.action.replaceAll("_", " "))}<small>${esc(new Date(e.created_at).toLocaleString())}</small></div><p>${esc(e.rationale)}</p><small>${esc(e.reviewer)} · Event ${e.id}</small><details><summary>Saved evidence and explanation</summary><pre>${esc(JSON.stringify({ snapshot: e.snapshot, explanation: e.explanation }, null, 2))}</pre></details></article>`,
    )
    .join("");
}

function renderDetail() {
  const d = state.detail;
  if (!d) return;
  const { invoice } = d.case;
  const closed = ["APPROVE", "VOID"].includes(d.status);
  const allowed = d.result.permitted_actions;
  $("#case-detail").innerHTML =
    `<div class="detail-header"><div class="detail-meta"><span class="mono">${esc(invoice.number)}</span>${badge(d.status === "REVIEW" ? d.result.action : d.status, d.status === "APPROVE" ? "Approved" : undefined)}</div><h2>${esc(invoice.vendor_name)}</h2><p class="detail-subtitle">${esc(d.case.title)}</p></div>
    <div class="detail-tabs" role="tablist" aria-label="Invoice detail">${[
      ["match", "Match review"],
      ["records", "Source records"],
      ["history", `History (${d.history.length})`],
    ]
      .map(
        ([id, text]) =>
          `<button class="detail-tab ${state.tab === id ? "active" : ""}" role="tab" id="tab-${id}" aria-controls="tab-content" aria-selected="${state.tab === id}" tabindex="${state.tab === id ? 0 : -1}" data-tab="${id}">${text}</button>`,
      )
      .join("")}</div>
    <div class="detail-body" id="tab-content" role="tabpanel" aria-labelledby="tab-${state.tab}">${state.tab === "records" ? recordsView(d) : state.tab === "history" ? historyView(d) : matchView(d)}</div>
    <div class="detail-bottom"><p>${closed ? (d.status === "APPROVE" ? "Approval recorded. Void this invoice before correcting it." : "This invoice has been voided and no longer consumes received units.") : "Your decision is recorded with the current source evidence."}</p><div class="decision-buttons">
    ${closed ? (d.status === "APPROVE" ? '<button class="button danger" data-action="VOID">Void approval</button>' : "") : `<button class="button hold-button" data-action="HOLD">Record hold</button><button class="button secondary" data-action="ESCALATE">Escalate</button><button class="button primary" data-action="APPROVE" ${!allowed.includes("APPROVE") ? 'disabled title="Resolve blocking findings before approval"' : ""}>Approve invoice</button>`}
    </div></div><div class="detail-foot"><span>Policy receipt-backed-v1 · ${esc(d.snapshot_hash.slice(0, 8))}</span><a href="/api/cases/${encodeURIComponent(d.case.id)}/export" class="text-link" download>Export review ↗</a></div>`;
  if (window.INVOICE_PREVIEW) {
    document.querySelectorAll("[data-action], #receipt-open").forEach((button) => {
      button.disabled = true;
      button.title = "Read-only preview. Start the local app to record decisions.";
    });
    const link = $(".detail-foot a");
    if (state.exportURL) URL.revokeObjectURL(state.exportURL);
    state.exportURL = URL.createObjectURL(
      new Blob([JSON.stringify(d, null, 2)], { type: "application/json" }),
    );
    link.href = state.exportURL;
    link.download = "invoice-review.json";
  }
}

function openDecision(action) {
  state.action = action;
  $("#decision-title").textContent = {
    APPROVE: "Approve invoice",
    HOLD: "Record a hold",
    ESCALATE: "Escalate for review",
    VOID: "Void this approval",
  }[action];
  $("#decision-context").textContent =
    `${state.detail.case.invoice.number} · ${state.detail.case.invoice.vendor_name}`;
  $("#rationale").value = "";
  $("#decision-error").textContent = "";
  $("#decision-dialog").showModal();
}

async function resultsView() {
  $("#results-view").innerHTML = '<div class="empty">Loading evaluation…</div>';
  try {
    const r = await api("/api/evaluation");
    $("#results-view").innerHTML =
      `<div class="results-top"><div><div class="eyebrow">METHOD &amp; RESULTS</div><h2 id="results-heading">What has actually been checked.</h2><p>Frozen synthetic cases test the matching rules and template output. A live AI comparison is a separate experiment.</p></div></div>
    <div class="results-grid"><div class="panel results-block"><div class="section-caption">Matching against specified answers</div><div class="results-number">${r.correct}<small> / ${r.case_count}</small></div><p>Correct action and finding set. ${r.approve_cases} ordinary cases and ${r.exception_cases} exceptions.</p><div class="family-list">${Object.entries(
      r.families,
    )
      .map(
        ([name, v]) =>
          `<div class="family-row"><span>${esc(name.replaceAll("_", " "))}</span><progress max="${v.cases}" value="${v.correct}" aria-label="${esc(name.replaceAll("_", " "))}: ${v.correct} of ${v.cases} correct"></progress><span class="mono">${v.correct}/${v.cases}</span></div>`,
      )
      .join("")}</div></div>
    <div><div class="panel results-block"><h3>AI comparison: not run</h3><p>No live model reliability score is claimed. The provider adapter is tested with controlled responses, including wrong actions, invalid citations, and service failures.</p><ol class="method-list"><li>Freeze the policy, prompt, templates, and case manifest.</li><li>Give each explanation method the same evidence packet.</li><li>Score raw model responses separately from displayed fallbacks.</li><li>Review factual claims against the cited evidence.</li></ol><div class="status-note">Human review time has not been measured. No time-saving or money-saving claim.</div></div><div class="panel results-block results-method"><h3>What this score means</h3><p>The engine follows this project's simplified policy on its synthetic test cases. It does not establish performance on a real AP workload.</p><p>Template structural/numeric validation failures: <strong>${r.template_validation_failures}</strong>. This is not a semantic accuracy score.</p><p class="mono">Manifest ${esc(r.manifest_hash.slice(0, 12))}</p></div></div></div>
    <div class="panel results-method"><h3>The approval policy</h3><ul class="policy-list"><li>Received units support approval only after earlier approved quantities are deducted.</li><li>Price, quantity, vendor, item, PO references, and invoice totals must reconcile.</li><li>A blocker on one line blocks the whole invoice.</li><li>Approval rechecks shared PO balances inside the database transaction.</li><li>Additional charges, currencies other than USD, and policy exceptions require escalation.</li></ul><p>All records are synthetic. The application records review decisions; it does not execute payments.</p></div>`;
  } catch (error) {
    $("#results-view").innerHTML = `<div class="empty">${esc(error.message)}</div>`;
  }
}

function showView(name) {
  const desk = name === "desk";
  $("#desk-view").hidden = !desk;
  $("#results-view").hidden = desk;
  for (const id of ["desk", "results"]) {
    $(`#nav-${id}`).classList.toggle("active", id === name);
    if (id === name) $(`#nav-${id}`).setAttribute("aria-current", "page");
    else $(`#nav-${id}`).removeAttribute("aria-current");
  }
  $("h1").textContent = desk ? "Invoice review" : "Method & results";
  if (!desk) resultsView();
}

$("#nav-desk").addEventListener("click", () => showView("desk"));
$("#nav-results").addEventListener("click", () => showView("results"));
$("#search").addEventListener("input", renderQueue);
$("#filter").addEventListener("change", renderQueue);
$("#queue-list").addEventListener("click", (event) => {
  const row = event.target.closest("[data-case]");
  if (row) {
    state.tab = "match";
    selectCase(row.dataset.case);
  }
});
$("#case-detail").addEventListener("click", (event) => {
  const tab = event.target.closest("[data-tab]");
  if (tab) {
    state.tab = tab.dataset.tab;
    renderDetail();
    $(`#tab-${state.tab}`).focus();
  }
  const action = event.target.closest("[data-action]");
  if (action) openDecision(action.dataset.action);
  const reference = event.target.closest("[data-evidence]");
  if (reference) {
    state.tab = "records";
    renderDetail();
    const target = document.getElementById(`ev-${reference.dataset.evidence}`);
    if (target) {
      target.tabIndex = -1;
      target.focus();
      target.scrollIntoView({ block: "center" });
    }
  }
  if (event.target.closest("#receipt-open")) {
    $("#receipt-form").reset();
    $("#receipt-error").textContent = "";
    $("#receipt-line").innerHTML = state.detail.case.po.lines
      .map((l) => `<option value="${esc(l.id)}">${esc(l.item)} · line ${esc(l.id)}</option>`)
      .join("");
    $("#receipt-time").value = state.detail.case.as_of.replace("Z", "");
    $("#receipt-dialog").showModal();
  }
});
$("#case-detail").addEventListener("keydown", (event) => {
  const tab = event.target.closest("[data-tab]");
  if (!tab || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  const tabs = ["match", "records", "history"];
  state.tab =
    tabs[
      event.key === "Home"
        ? 0
        : event.key === "End"
          ? 2
          : (tabs.indexOf(state.tab) + (event.key === "ArrowRight" ? 1 : 2)) % 3
    ];
  renderDetail();
  $(`#tab-${state.tab}`).focus();
});
document
  .querySelectorAll(".close-dialog")
  .forEach((button) => button.addEventListener("click", () => button.closest("dialog").close()));
$("#import-open").addEventListener("click", () => {
  $("#import-form").reset();
  $("#import-error").textContent = "";
  $("#import-dialog").showModal();
});
$("#decision-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("#decision-submit").disabled = true;
  try {
    await api(`/api/cases/${encodeURIComponent(state.selected)}/decisions`, {
      snapshot_hash: state.detail.snapshot_hash,
      action: state.action,
      reviewer: $("#reviewer").value,
      rationale: $("#rationale").value,
    });
    $("#decision-dialog").close();
    state.tab = "history";
    await refresh();
    notice("Decision saved with its evidence snapshot.");
  } catch (error) {
    $("#decision-error").textContent = error.message;
  } finally {
    $("#decision-submit").disabled = false;
  }
});
$("#import-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.submitter;
  button.disabled = true;
  try {
    const file = $("#case-file").files[0];
    if (file.size > 500000) throw new Error("Use a case file smaller than 500 KB.");
    const imported = await api("/api/cases", JSON.parse(await file.text()));
    $("#import-dialog").close();
    showView("desk");
    state.tab = "match";
    await refresh(imported.case_id);
    notice(
      imported.created
        ? "Synthetic case imported."
        : "This exact case is already imported. Nothing was added twice.",
    );
  } catch (error) {
    $("#import-error").textContent = error.message;
  } finally {
    button.disabled = false;
  }
});
$("#receipt-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.submitter;
  button.disabled = true;
  try {
    const c = state.detail.case;
    const line = c.po.lines.find((l) => l.id === $("#receipt-line").value);
    const local = $("#receipt-time").value;
    const recorded = local.length === 16 ? `${local}:00Z` : `${local}Z`;
    await api(`/api/cases/${encodeURIComponent(state.selected)}/receipts`, {
      snapshot_hash: state.detail.snapshot_hash,
      receipt: {
        id: $("#receipt-id").value,
        po_id: c.po.id,
        po_line_id: line.id,
        vendor_id: c.po.vendor_id,
        item: line.item,
        unit: line.unit,
        quantity: Number($("#receipt-quantity").value),
        recorded_at: recorded,
      },
    });
    $("#receipt-dialog").close();
    state.tab = "match";
    await refresh();
    notice("Receipt added. The invoice has been matched again against the updated evidence.");
  } catch (error) {
    $("#receipt-error").textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

if (window.INVOICE_PREVIEW) {
  $("#import-open").disabled = true;
  $("#import-open").title = "Start the local application to import cases.";
  $(".rail-foot").innerHTML =
    '<span class="dot"></span> Read-only preview<br><small>No server required</small>';
  notice(
    "Read-only preview · Browse the cases and results. Start the local app to record decisions.",
  );
}
refresh().catch((error) => {
  notice(error.message);
  $("#case-detail").innerHTML =
    '<div class="empty">The review desk could not load. Check that the local server is running, then reload.</div>';
});
