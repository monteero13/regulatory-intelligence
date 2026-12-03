// Regulatory Changes: read-only register of detected changes and their assessments.
// Everything that comes from regulator pages, PDFs or the model is rendered as text, never HTML.

const API = "/api/v1";

const STATUS = {
  RELEVANT: { label: "Relevant", order: 0 },
  PENDING_REVIEW: { label: "Needs review", order: 1 },
  AMBIGUOUS: { label: "Ambiguous", order: 2 },
  ERROR: { label: "Error", order: 3 },
  NOT_RELEVANT: { label: "Not relevant", order: 4 },
  TECHNICAL_NOISE: { label: "Technical noise", order: 5 },
  NONE: { label: "Not assessed yet", order: 6 },
};

const NODES = {
  load_change: { label: "Load change", family: "intake", section: "change" },
  filter_technical_noise: { label: "Noise filter", family: "intake", section: "change" },
  retrieve_regulatory_context: { label: "Department context", family: "intake", section: "decision" },
  classify_relevance: { label: "Initial assessment", family: "classify", section: "conversations" },
  investigate_change: { label: "Browser investigation", family: "investigate", section: "investigation" },
  discover_documents: { label: "Document discovery", family: "documents", section: "documents" },
  screen_documents: { label: "Document screening", family: "documents", section: "documents" },
  reassess_with_evidence: { label: "Final assessment", family: "reassess", section: "conversations" },
  aggregate_findings: { label: "Decision", family: "close", section: "decision" },
  persist_results: { label: "Saved", family: "close", section: "decision" },
};

const FAMILIES = [
  ["intake", "Intake and noise filter"],
  ["classify", "Initial assessment"],
  ["investigate", "Browser investigation"],
  ["documents", "Documents"],
  ["reassess", "Final assessment"],
  ["close", "Decision and save"],
];

const PURPOSE = {
  classify_relevance: "Initial assessment from the change alone",
  reassess_with_evidence: "Final assessment with the investigated evidence",
  screen_document_agent: "Document agent reading the PDF",
  screen_document_agent_verdict: "Document agent verdict",
  screen_document: "Document screening",
  select_candidates: "Browser: choosing what to open",
};

const ROLE = { system: "Instructions", human: "Input", ai: "Model", tool: "Tool result" };

const state = { changes: null, statuses: new Set(Object.keys(STATUS)), site: "", account: "", sort: { key: "detected_at", dir: -1 } };
const app = document.getElementById("app");
const narrow = window.matchMedia("(max-width: 44rem)");
const activeFilters = () => (state.statuses.size < Object.keys(STATUS).length ? 1 : 0) + (state.site ? 1 : 0) + (state.account ? 1 : 0);
const search = document.getElementById("search");

// ---------- helpers ----------
function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue;
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "class") el.className = value;
    else if (key === "dataset") Object.assign(el.dataset, value);
    else el.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : String(child));
  }
  return el;
}

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  return svg;
}

async function api(path, as = "json") {
  const response = await fetch(`${API}${path}`, { headers: { Accept: as === "json" ? "application/json" : "*/*" } });
  if (!response.ok) throw new Error(`${response.status} ${response.statusText}`.trim());
  return as === "json" ? response.json() : response.text();
}

const artifactUrl = (ref) => `${API}/artifacts?ref=${encodeURIComponent(ref)}`;
const statusKey = (s) => (s && STATUS[s] ? s : "NONE");
const hostOf = (url) => { try { return new URL(url).host.replace(/^www\./, ""); } catch { return url || ""; } };
const asDate = (iso) => (iso ? new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`) : null);
const fmtDate = (iso, withTime = false) => {
  const d = asDate(iso);
  if (!d || Number.isNaN(d.getTime())) return "—";
  const opts = { day: "numeric", month: "short", year: "numeric" };
  if (withTime) Object.assign(opts, { hour: "2-digit", minute: "2-digit" });
  return d.toLocaleString("en-GB", opts);
};
function fmtMs(ms) {
  if (ms === null || ms === undefined) return "—";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  const s = ms / 1000;
  if (s < 60) return `${s.toFixed(s < 10 ? 1 : 0)} s`;
  return `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`;
}
// Links from scraped pages or the model: only http(s) becomes a link, anything else stays text.
const safeUrl = (url) => { try { const u = new URL(url); return ["http:", "https:"].includes(u.protocol) ? u.href : null; } catch { return null; } };
const fileName = (url) => { const last = String(url).split("/").pop() || String(url); try { return decodeURIComponent(last); } catch { return last; } };
function extLink(url, ...children) {
  const href = safeUrl(url);
  return href ? h("a", { href, target: "_blank", rel: "noopener noreferrer" }, ...children) : h("span", {}, ...children);
}
const truncate = (text, n) => (text && text.length > n ? `${text.slice(0, n - 1)}…` : text || "");

function latestRun(events) {
  const starts = events.map((e, i) => (e.node === "load_change" ? i : -1)).filter((i) => i >= 0);
  return starts.length ? events.slice(starts.at(-1)) : events;
}

function verdictLabel(status, { reason } = {}) {
  const key = statusKey(status);
  return h("span", { class: "verdict", dataset: { s: key } },
    h("span", { class: "key", dataset: { s: key }, "aria-hidden": "true" }),
    STATUS[key].label,
    reason ? h("span", { class: "visually-hidden" }, `: ${reason}`) : null);
}

function confidence(level) {
  if (!level) return h("span", { class: "muted" }, "—");
  return h("span", { class: "confidence", dataset: { c: level } },
    h("span", { class: "steps", "aria-hidden": "true" }, h("i"), h("i"), h("i")),
    level[0] + level.slice(1).toLowerCase());
}

// ---------- the band ----------
function segmentWidths(steps) {
  // Log scale keeps the 1 ms steps visible next to the 30 s ones.
  return steps.map((s) => Math.log10((s.duration_ms ?? 0) + 10));
}

function segClass(step) {
  const family = (NODES[step.node] || { family: "close" }).family;
  return step.outcome && step.outcome !== "ok" ? "seg-error" : `seg-${family}`;
}

function miniBand(steps) {
  if (!steps.length) return h("div", { class: "band band-none" }, "No trace recorded");
  const widths = segmentWidths(steps);
  const label = steps.map((s) => (NODES[s.node] || { label: s.node }).label).join(", ");
  const band = h("div", { class: "band", role: "img", "aria-label": `Workflow: ${label}` });
  steps.forEach((step, i) => {
    const seg = h("span", { class: segClass(step), title: `${(NODES[step.node] || { label: step.node }).label} · ${fmtMs(step.duration_ms)}` });
    seg.style.flex = `${widths[i]} 1 0`;
    band.append(seg);
  });
  return band;
}

// ---------- register ----------
function filtered() {
  const q = search.value.trim().toLowerCase();
  const rows = state.changes.filter((c) =>
    state.statuses.has(statusKey(c.status)) &&
    (!state.site || hostOf(c.source_url) === state.site) &&
    (!state.account || c.account_id === state.account) &&
    (!q || [c.summary, c.page_name, c.source_url, c.reason].some((v) => v && v.toLowerCase().includes(q))));
  const { key, dir } = state.sort;
  const value = (c) => (key === "status" ? STATUS[statusKey(c.status)].order : key === "site" ? hostOf(c.source_url) : c[key] || "");
  return rows.sort((a, b) => (value(a) > value(b) ? dir : value(a) < value(b) ? -dir : 0));
}

function renderRegister() {
  document.title = "Regulatory Changes";
  if (!state.changes) return;
  const counts = {};
  for (const c of state.changes) counts[statusKey(c.status)] = (counts[statusKey(c.status)] || 0) + 1;
  const sites = [...new Set(state.changes.map((c) => hostOf(c.source_url)))].sort();
  const accounts = [...new Set(state.changes.map((c) => c.account_id).filter(Boolean))].sort();
  const rows = filtered();

  const statusOptions = Object.keys(STATUS).filter((s) => counts[s]).map((s) =>
    h("label", { class: "status-option" },
      h("input", { type: "checkbox", checked: state.statuses.has(s), onchange: (e) => { e.target.checked ? state.statuses.add(s) : state.statuses.delete(s); renderRegister(); } }),
      h("span", { class: "key", dataset: { s }, "aria-hidden": "true" }),
      h("span", {}, STATUS[s].label),
      h("span", { class: "count" }, counts[s])));

  const select = (label, value, options, onChange) =>
    h("label", { class: "select" }, label,
      h("select", { onchange: (e) => { onChange(e.target.value); renderRegister(); } },
        h("option", { value: "" }, `All (${options.length})`),
        options.map((o) => h("option", { value: o, selected: o === value }, o))));

  const header = (key, label, cls) => {
    const active = state.sort.key === key;
    return h("th", { class: cls, scope: "col", "aria-sort": active ? (state.sort.dir > 0 ? "ascending" : "descending") : null },
      h("button", { type: "button", onclick: () => { state.sort = { key, dir: active ? -state.sort.dir : key === "detected_at" ? -1 : 1 }; renderRegister(); } },
        label, icon("sort")));
  };

  const body = rows.map((c) =>
    h("tr", { onclick: (e) => { if (!e.target.closest("a")) location.hash = `#/change/${c.change_id}`; } },
      h("td", { class: "col-date" }, h("time", { datetime: c.detected_at }, fmtDate(c.detected_at))),
      h("td", { class: "col-summary" },
        h("a", { class: "summary-link", href: `#/change/${c.change_id}` }, truncate(c.summary, 220) || c.page_name || c.source_url),
        h("p", { class: "summary-meta" }, c.page_name && c.summary ? truncate(c.page_name, 120) : truncate(c.source_url, 120)),
        miniBand(c.band || [])),
      h("td", { class: "col-site" }, h("span", { class: "host" }, hostOf(c.source_url)), h("br"), h("span", { class: "account" }, c.account_id)),
      h("td", { class: "col-status" }, verdictLabel(c.status), c.reason ? h("span", { class: "reason" }, c.reason) : null),
      h("td", { class: "col-conf" }, confidence(c.confidence))));

  const review = counts.PENDING_REVIEW || 0;
  app.replaceChildren(
    h("div", { class: "register" },
      h("details", { class: "filters-toggle", open: !narrow.matches || state.filtersOpen, ontoggle: (e) => { if (narrow.matches) state.filtersOpen = e.target.open; } },
        h("summary", {}, "Filters and legend", activeFilters() ? h("span", { class: "muted" }, ` · ${activeFilters()} active`) : null),
      h("aside", { class: "filters", "aria-label": "Filters" },
        h("fieldset", { class: "status-filter" }, h("legend", {}, h("h2", {}, "Assessment")), statusOptions),
        select("Site", state.site, sites, (v) => { state.site = v; }),
        select("Account", state.account, accounts, (v) => { state.account = v; }),
        h("div", { class: "legend" }, h("h2", {}, "Workflow band"),
          FAMILIES.map(([f, label]) => h("div", {}, h("span", { class: `swatch seg-${f}` }), label)),
          h("div", {}, h("span", { class: "swatch seg-error" }), "Step failed"),
          h("p", { class: "muted" }, "Each change shows the steps it went through; width follows time spent.")))),
      h("section", { "aria-labelledby": "register-title" },
        h("div", { class: "register-head" },
          h("h1", { id: "register-title" }, "Detected changes"),
          h("p", { "aria-live": "polite" }, `${rows.length} of ${state.changes.length} shown`, review ? ` · ${review} need review` : "")),
        rows.length
          ? h("table", { class: "changes" },
              h("thead", {}, h("tr", {},
                header("detected_at", "Detected", "col-date"),
                h("th", { scope: "col" }, h("span", { class: "static" }, "Change")),
                header("site", "Site", "col-site"),
                header("status", "Assessment", "col-status"),
                h("th", { scope: "col", class: "col-conf" }, h("span", { class: "static" }, "Confidence")))),
              h("tbody", {}, body))
          : h("div", { class: "empty-state" },
              h("h2", {}, state.changes.length ? "No changes match these filters" : "No changes detected yet"),
              h("p", {}, state.changes.length ? "Clear the search or select more assessments." : "Changes appear here as soon as PageCrawl reports them.")))));
}

// ---------- detail ----------
function section(id, title, family, ...content) {
  return h("section", { class: "section", id: `s-${id}`, "aria-labelledby": `h-${id}` },
    h("h2", { id: `h-${id}` }, family ? h("span", { class: `chip seg-${family}`, "aria-hidden": "true" }) : null, title),
    ...content);
}

function tabs(items) {
  const id = Math.random().toString(36).slice(2, 8);
  const buttons = [];
  const panels = [];
  items.forEach(([label, render], i) => {
    const panel = h("div", { role: "tabpanel", id: `p-${id}-${i}`, "aria-labelledby": `t-${id}-${i}`, hidden: i !== 0, tabindex: "0" });
    let rendered = false;
    const show = () => {
      buttons.forEach((b, j) => { b.setAttribute("aria-selected", String(j === i)); b.tabIndex = j === i ? 0 : -1; panels[j].hidden = j !== i; });
      if (!rendered) { rendered = true; Promise.resolve(render()).then((c) => panel.replaceChildren(c)); }
    };
    const button = h("button", { type: "button", role: "tab", id: `t-${id}-${i}`, "aria-controls": panel.id, "aria-selected": String(i === 0), tabindex: i === 0 ? "0" : "-1", onclick: show,
      onkeydown: (e) => {
        const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
        if (step) { const next = buttons[(i + step + buttons.length) % buttons.length]; next.focus(); next.click(); }
      } }, label);
    buttons.push(button);
    panels.push(panel);
    if (i === 0) { rendered = true; Promise.resolve(render()).then((c) => panel.replaceChildren(c)); }
  });
  return h("div", {}, h("div", { class: "tablist", role: "tablist" }, buttons), panels);
}

function textArtifact(ref) {
  const pre = h("pre", { class: "text-block" }, "Loading…");
  api(`/artifacts?ref=${encodeURIComponent(ref)}`, "text")
    .then((t) => { pre.textContent = t.length > 40000 ? `${t.slice(0, 40000)}\n… (truncated)` : t || "(empty)"; })
    .catch(() => { pre.textContent = "This text is no longer available in storage."; });
  return pre;
}

function image(ref, alt, caption) {
  return h("figure", { class: "shot" },
    h("a", { href: artifactUrl(ref), target: "_blank", rel: "noopener" }, h("img", { src: artifactUrl(ref), alt, loading: "lazy" })),
    caption ? h("figcaption", {}, caption) : null);
}

function diffBlock(text) {
  const pre = h("pre", { class: "diff" });
  for (const line of text.split("\n").slice(0, 2000)) {
    const cls = line.startsWith("@@") ? "hunk" : line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : null;
    pre.append(cls ? h("span", { class: cls }, line) : `${line}\n`);
  }
  return pre;
}

function evidenceList(items) {
  if (!items?.length) return h("p", { class: "muted" }, "No quotes were given.");
  return h("ul", { class: "evidence" }, items.map((e) =>
    h("li", {}, h("blockquote", {}, `“${e.quote}”`), h("cite", {}, sourceLabel(e.source)))));
}

function sourceLabel(source) {
  if (!source) return "Source not stated";
  if (source.includes("untrusted_change")) return "From the detected change";
  if (source.includes("knowledge")) return "From the department profile";
  if (source.includes("untrusted_evidence")) return "From the investigated pages and documents";
  return `From ${source}`;
}

function assessmentBlock(title, result) {
  if (!result) return null;
  const terms = [...(result.related_technologies || []), ...(result.related_parameters || [])];
  return h("div", {},
    h("h3", {}, title),
    h("p", { class: "muted" }, verdictLabel(result.status), " · ", confidence(result.confidence)),
    h("p", { class: "prose" }, result.explanation || "No explanation recorded."),
    result.error ? h("p", { class: "notice error" }, result.error) : null,
    terms.length ? h("div", { class: "tags" }, terms.map((t) => h("span", { class: "tag" }, termLabel(t)))) : null,
    h("div", { class: "prose evidence-block" }, h("h3", {}, "Evidence"), evidenceList(result.evidence)));
}

function termLabel(term) {
  const text = String(term).replace(/^(tech|param|other):/i, "").replaceAll("-", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function conversations(calls) {
  // A call that repeats the previous call's messages plus more is the next turn of the same dialogue.
  const groups = [];
  for (const call of calls) {
    const prev = groups.at(-1)?.at(-1);
    const before = prev?.messages || [];
    const after = call.messages || [];
    const continues = prev && prev.service === call.service && after.length > before.length &&
      before.every((m, i) => m.content === after[i].content);
    continues ? groups.at(-1).push(call) : groups.push([call]);
  }
  return groups;
}

function message(m) {
  const role = m.role || "human";
  if (role === "system") {
    return h("details", { class: "msg system" }, h("summary", {}, "Instructions given to the model"), h("pre", {}, m.content || ""));
  }
  return h("div", { class: `msg ${role}` },
    h("span", { class: "who" }, ROLE[role] || role),
    (m.tool_calls || []).map((t) => h("div", { class: "call" }, "Calls ", h("code", {}, t.name), h("pre", {}, JSON.stringify(t.args || {}, null, 2)))),
    m.content ? h("pre", {}, prettyJson(m.content)) : null,
    m.truncated_chars ? h("span", { class: "who" }, `Showing ${m.content?.length || 0} of ${m.truncated_chars} characters`) : null);
}

function prettyJson(text) {
  const t = text.trim();
  if (!t.startsWith("{") && !t.startsWith("[")) return text;
  try { return JSON.stringify(JSON.parse(t), null, 2); } catch { return text; }
}

function conversationView(calls) {
  if (!calls.length) return h("p", { class: "notice" }, "No model conversations were recorded for the latest run of this change.");
  return conversations(calls).map((group) => {
    const first = group[0];
    const tokens = group.reduce((n, c) => n + (c.usage?.total_tokens || 0), 0);
    const time = group.reduce((n, c) => n + (c.duration_ms || 0), 0);
    const thread = h("div", { class: "thread" });
    let shown = 0;
    for (const call of group) {
      const messages = call.messages || [];
      messages.slice(shown).forEach((m) => thread.append(message(m)));
      if (call.response) thread.append(message({ role: "ai", ...call.response }));
      else if (call.error) thread.append(h("div", { class: "msg ai failed" }, h("span", { class: "who" }, "Call failed"), h("pre", {}, call.error)));
      shown = messages.length + 1;
    }
    return h("article", { class: "conversation" },
      h("header", {},
        h("h3", {}, PURPOSE[first.purpose] || first.purpose || "Model call"),
        h("span", { class: "muted" }, [group.length > 1 ? `${group.length} turns` : null, fmtMs(time), tokens ? `${tokens.toLocaleString("en-GB")} tokens` : null, first.model].filter(Boolean).join(" · "))),
      thread);
  });
}

function stepNote(step) {
  const meta = NODES[step.node] || { label: step.node, section: null };
  const entries = Object.entries(step.summary || {}).filter(([, v]) => v !== null && v !== "" && !(Array.isArray(v) && !v.length));
  const value = (v) => (typeof v === "object" ? (v.status ? `${STATUS[v.status]?.label || v.status}${v.explanation ? ` — ${truncate(v.explanation, 220)}` : ""}` : truncate(JSON.stringify(v), 220)) : String(v));
  return h("div", { class: "step-note", role: "region", "aria-label": `${meta.label} details` },
    h("strong", {}, meta.label), ` · ${fmtMs(step.duration_ms)} · `,
    step.outcome === "ok" ? "completed" : h("span", { class: "outcome-error" }, step.outcome),
    step.error ? h("p", { class: "outcome-error" }, step.error) : null,
    entries.length ? h("dl", {}, entries.map(([k, v]) => [h("dt", {}, k.replaceAll("_", " ")), h("dd", {}, value(v))])) : null,
    meta.section ? h("p", {}, h("a", { href: `#s-${meta.section}`, onclick: (e) => { e.preventDefault(); document.getElementById(`s-${meta.section}`)?.scrollIntoView({ behavior: "smooth" }); } }, "Go to the related section")) : null);
}

function traceBand(steps) {
  if (!steps.length) return h("p", { class: "notice" }, "This change has not been processed yet.");
  const widths = segmentWidths(steps);
  const total = steps.reduce((n, s) => n + (s.duration_ms || 0), 0);
  const note = h("div");
  const band = h("div", { class: "band large", role: "group", "aria-label": "Workflow steps" });
  const buttons = steps.map((step, i) => {
    const meta = NODES[step.node] || { label: step.node };
    const button = h("button", { type: "button", class: segClass(step), "aria-pressed": "false",
      onclick: () => {
        const open = button.getAttribute("aria-pressed") !== "true";
        buttons.forEach((b) => b.setAttribute("aria-pressed", "false"));
        button.setAttribute("aria-pressed", String(open));
        note.replaceChildren(open ? stepNote(step) : "");
      } },
      h("span", { class: "seg-name" }, meta.label),
      h("span", { class: "seg-time" }, fmtMs(step.duration_ms)));
    button.style.flex = `${widths[i]} 1 0`;
    return button;
  });
  band.append(...buttons);
  return h("div", {}, band,
    h("div", { class: "band-scale", "aria-hidden": "true" }, h("span", {}, "Detected"), h("span", {}, `Total ${fmtMs(total)} · wider steps took longer`)),
    note);
}

async function renderDetail(changeId) {
  app.replaceChildren(h("p", { class: "loading" }, "Loading change…"));
  let trace;
  try {
    trace = await api(`/traces/${encodeURIComponent(changeId)}`);
  } catch (error) {
    app.replaceChildren(backLink(), h("div", { class: "empty-state" },
      h("h2", {}, error.message.startsWith("404") ? "This change does not exist" : "The change could not be loaded"),
      h("p", {}, error.message.startsWith("404") ? "It may have been removed. Go back to the register." : `The service did not answer (${error.message}). Try again in a moment.`)));
    return;
  }
  const change = trace.change || {};
  const details = change.pagecrawl_details || {};
  const images = details.images || {};
  const final = trace.assessment?.final_result || {};
  const status = statusKey(final.status);
  const steps = latestRun(trace.nodes || []);
  const runStart = steps[0]?.started_at;
  const calls = (trace.llm_interactions || []).filter((c) => !runStart || (asDate(c.created_at) >= asDate(runStart)));
  const reassessment = calls.filter((c) => c.purpose === "reassess_with_evidence").at(-1);
  const finalAssessment = steps.find((s) => s.node === "reassess_with_evidence")?.summary?.reassessment;
  const investigationRecord = (trace.investigations || []).at(-1);
  const investigation = investigationRecord?.response || {};
  const docResults = final.document_results || [];
  const collected = final.document_refs || investigation.document_refs || [];
  const title = shortTitle(change.summary) || change.page_name || change.source_url || changeId;
  document.title = `${truncate(title, 60)} · Regulatory Changes`;

  const decisionResult = reassessment ? parseResult(reassessment) : null;
  const decided = decisionResult || finalAssessment || final.classification;

  app.replaceChildren(
    backLink(),
    h("div", { class: "detail-head" },
      h("aside", { class: "verdict-panel", dataset: { s: status }, "aria-label": "Assessment" },
        verdictLabel(final.status),
        h("p", { class: "reason" }, final.reason ? sentence(final.reason) : "No assessment has been recorded yet."),
        confidence(decided?.confidence),
        (decided?.evidence || []).length ? h("div", { class: "panel-evidence" }, h("h2", {}, "Key evidence"),
          evidenceList(decided.evidence.slice(0, 2)),
          decided.evidence.length > 2 ? h("a", { href: "#s-decision", onclick: (e) => { e.preventDefault(); document.getElementById("s-decision")?.scrollIntoView({ behavior: "smooth" }); } }, `All ${decided.evidence.length} quotes and the full explanation`) : null) : null),
      h("div", {},
        h("h1", {}, title),
        h("div", { class: "detail-meta" },
          h("span", {}, `Detected ${fmtDate(change.detected_at, true)}`),
          h("span", {}, change.account_id ? `Account ${change.account_id}` : null),
          change.source_url ? extLink(change.source_url, hostOf(change.source_url), icon("external")) : null,
          details.app_url ? extLink(details.app_url, "Open in PageCrawl", icon("external")) : null),
        h("div", { class: "trace" },
          h("div", { class: "trace-head" }, h("h2", {}, "How this change was processed"), h("p", {}, "Select a step to see what it did.")),
          traceBand(steps)))),
    h("div", { class: "sections" },
      section("decision", "Decision and evidence", null,
        final.status ? h("div", { class: "two-col" },
          assessmentBlock(finalAssessment || reassessment ? "Final assessment, with the investigated evidence" : "Assessment", decided),
          final.classification && (finalAssessment || reassessment) ? assessmentBlock("Initial assessment, from the change alone", final.classification) : null)
          : h("p", { class: "notice" }, "No assessment yet."),
        (trace.assessment?.errors || []).length ? h("div", { class: "prose" }, h("h3", {}, "Problems during processing"),
          (trace.assessment.errors).map((e) => h("p", { class: "notice error" }, `${(NODES[e.node] || { label: e.node }).label}: ${e.message || e.kind || ""}`))) : null),
      section("change", "What changed on the page", "intake",
        change.summary ? h("p", { class: "prose" }, h("strong", {}, "PageCrawl summary. "), change.summary) : null,
        h("dl", { class: "compare prose" },
          h("dt", {}, "Visual difference"), h("dd", {}, details.visual_diff != null ? `${details.visual_diff} %` : "—"),
          h("dt", {}, "PageCrawl priority"), h("dd", {}, details.priority_score ?? change.pagecrawl_priority_score ?? "—"),
          h("dt", {}, "Changed elements"), h("dd", {}, (details.elements || []).filter((e) => e.changed).length || "—")),
        h("div", { class: "prose" }),
        tabs([
          ["Before and after", () => images.before_after ? image(images.before_after, "The monitored page before (left) and after (right) the change", "Before on the left, after on the right; PageCrawl outlines the change.") : h("p", { class: "muted" }, "PageCrawl has no screenshots for this change.")],
          ["Changed text", () => (details.elements || []).length
            ? h("div", {}, details.elements.map((e) => h("details", { class: "disclosure", open: e.changed && details.elements.length < 4 },
                h("summary", {}, h("strong", {}, e.label || e.element_id), h("span", { class: "muted" }, e.changed ? `Changed${e.difference != null ? ` · ${e.difference} %` : ""}` : "Unchanged")),
                h("div", { class: "body two-col" },
                  h("div", {}, h("h3", {}, "Before"), h("pre", { class: "text-block" }, e.before || "(no earlier reading)")),
                  h("div", {}, h("h3", {}, "After"), h("pre", { class: "text-block" }, e.after || ""))))))
            : h("p", { class: "muted" }, "PageCrawl did not report element-level text for this change.")],
          ["Diff", async () => {
            const raw = await api(`/changes/${encodeURIComponent(changeId)}/diff`, "text").catch(() => "");
            if (raw) return diffBlock(raw);
            return details.diff_markdown ? h("pre", { class: "text-block" }, details.diff_markdown) : h("p", { class: "muted" }, "No diff is stored for this change.");
          }],
          ["Visual diff", () => images.visual_diff || images.diff_card
            ? h("div", { class: "shots" }, images.visual_diff ? image(images.visual_diff, "Visual difference highlighted by PageCrawl", "Visual difference") : null, images.diff_card ? image(images.diff_card, "PageCrawl diff card", "Diff card") : null)
            : h("p", { class: "muted" }, "PageCrawl has no visual diff for this change.")],
        ])),
      section("investigation", "What the browser found", "investigate", investigationView(final.investigation, investigation, investigationRecord)),
      section("documents", "Documents", "documents", documentsView(final.investigation, docResults, collected)),
      section("conversations", "Conversations with the model", "reassess",
        h("p", { class: "prose muted" }, "Each conversation shows what the model received, with every argument filled in, and exactly what it answered. Page and document text inside them is untrusted content and was given to the model as data."),
        h("div", { class: "prose" }),
        conversationView(calls))));
  app.focus({ preventScroll: true });
  window.scrollTo(0, 0);
}

function shortTitle(summary) {
  if (!summary) return "";
  return summary.match(/^.*?[.!?](\s|$)/)?.[0]?.trim() || summary;
}

function parseResult(call) {
  try { return JSON.parse(call.response?.content || ""); } catch { return null; }
}

const sentence = (s) => s.charAt(0).toUpperCase() + s.slice(1) + (/[.!?]$/.test(s) ? "" : ".");

function backLink() {
  return h("a", { class: "back", href: "#/" }, icon("back"), "All changes");
}

function investigationView(summary, response, record) {
  const status = summary?.status || response.status;
  if (!status) return h("p", { class: "notice" }, "No investigation was run for this change.");
  if (status === "DOCUMENT") return h("p", { class: "notice" }, "The monitored page is itself a document, so it was read directly instead of opened in the browser. See Documents.");
  if (status === "UNAVAILABLE") return h("p", { class: "notice error" }, "The browser service was not available, so the detail view could not be checked.");
  const failed = status === "FAILED";
  return h("div", {},
    failed ? h("p", { class: "notice error" }, `The browser could not open the page${response.error ? ` (${response.error})` : ""}. The decision could not use the detail view.`) : null,
    (response.screenshots || []).length ? h("div", { class: "prose" }, h("h3", {}, "Screenshots")) : null,
    (response.screenshots || []).length ? h("div", { class: "shots" }, response.screenshots.map((s) => image(s.storage_ref, `Screenshot of ${s.page_url}`, `${hostOf(s.page_url)} · step ${s.step}`))) : null,
    (response.extracted || []).length ? h("div", { class: "prose" }, h("h3", {}, "Text read from the pages")) : null,
    (response.extracted || []).map((e) => {
      const body = h("div", { class: "body" });
      const box = h("details", { class: "disclosure", ontoggle: () => { if (box.open && !body.childElementCount) body.append(textArtifact(e.content_ref)); } },
        h("summary", {}, h("strong", {}, scenarioLabel(e.scenario)), truncate(e.label, 80), h("span", { class: "muted" }, hostOf(e.page_url))),
        body);
      return box;
    }),
    (response.navigation || []).length ? h("details", { class: "disclosure prose" },
      h("summary", {}, h("strong", {}, "Navigation log"), h("span", { class: "muted" }, `${response.navigation.length} steps${record?.response?.tooling ? ` · ${record.response.tooling.mcp_calls} browser calls` : ""}`)),
      h("div", { class: "body" }, h("table", { class: "steps" },
        h("thead", {}, h("tr", {}, h("th", {}, "#"), h("th", {}, "Action"), h("th", {}, "Target"), h("th", {}, "Result"))),
        h("tbody", {}, response.navigation.map((s) => h("tr", {},
          h("td", {}, s.step), h("td", {}, s.action), h("td", { class: "target" }, truncate(s.target, 140)),
          h("td", { class: s.outcome === "error" ? "outcome-error" : null }, [s.outcome, s.detail].filter(Boolean).join(" · "))))))))
      : null);
}

function scenarioLabel(s) {
  return { PAGE: "Monitored page", DEDICATED_PAGE: "Detail page", MODAL: "Pop-up", DIAGRAM: "Diagram" }[s] || s;
}

function documentsView(summary, results, collected) {
  const detail = results.length
    ? h("div", {}, h("h3", {}, "The change itself is a document"),
        h("p", { class: "prose muted" }, "It was read with the document agent, which opens only the pages it needs."),
        results.map((d) => h("div", { class: "doc-row" }, icon("doc"),
          h("div", {},
            extLink(d.document_ref, fileName(d.document_ref)),
            h("p", { class: "muted" }, d.relevant === true ? "Relevant to the department" : d.relevant === false ? "Not relevant to the department" : `Could not be read${d.error ? ` (${d.error})` : ""}`,
              d.findings_count ? ` · ${d.findings_count} findings` : ""),
            d.explanation ? h("p", { class: "prose" }, d.explanation) : null,
            (d.findings || []).length ? h("ul", { class: "evidence prose" }, d.findings.map((f) => h("li", {}, h("blockquote", {}, typeof f === "string" ? f : `“${f.quote || f.text || JSON.stringify(f)}”`), f.page ? h("cite", {}, `Page ${f.page}`) : null))) : null))))
    : h("p", { class: "muted" }, summary?.status === "DOCUMENT" ? "The document could not be screened." : "The change is not a document, so no document was screened for the decision.");
  return h("div", {}, detail,
    h("div", { class: "prose" }, h("h3", {}, "Documents attached or linked from the detail view")),
    collected.length
      ? [h("p", { class: "prose muted" }, "Collected for the parameter analysis. They did not affect this decision."),
         h("ul", { class: "doc-list" }, collected.map((url) => h("li", {}, icon("doc"), extLink(url, fileName(url)))))]
      : h("p", { class: "muted" }, "None found."));
}

// ---------- routing ----------
async function loadChanges() {
  try {
    state.changes = await api("/changes?limit=500");
  } catch (error) {
    app.replaceChildren(h("div", { class: "empty-state" }, h("h2", {}, "Changes could not be loaded"),
      h("p", {}, `The orchestrator did not answer (${error.message}). Check that the stack is running, then reload.`)));
    return false;
  }
  return true;
}

async function route() {
  const match = location.hash.match(/^#\/change\/(.+)$/);
  if (match) return renderDetail(decodeURIComponent(match[1]));
  if (state.changes) renderRegister(); // cached view first, then refresh
  if (!(await loadChanges())) return;
  renderRegister();
}

search.addEventListener("input", () => {
  if (location.hash.startsWith("#/change/")) location.hash = "#/";
  else renderRegister();
});
window.addEventListener("hashchange", route);
route();
