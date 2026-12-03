# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Static HTML/CSS/JS (no framework, no build step) in `services/web`, served by nginx, which also proxies the orchestrator's read-only API. Local deployment only (bound to 127.0.0.1) until authentication exists. Streamlit (`services/dashboard`) stays as the internal technical console.

## Users

Compliance analysts in a product-certification department (radio equipment, non-radio equipment, certification procedures). They review regulatory changes detected on regulator websites (e.g. MCMC, SIRIM, Austelco), check why each change was assessed as relevant or not, and act on the ones that need human review.

## Product Purpose

Monitors regulatory websites (via PageCrawl), filters technical noise, investigates each substantive change (browser detail view, documents) and assesses its relevance to the department with an LLM, backed by verbatim evidence. Success: an analyst can trust or overturn a verdict quickly because the evidence and the path that led to it are visible.

## Positioning

Every verdict is traceable: the detected change, the investigated detail view, the screened document, the workflow steps and the exact model conversations are all inspectable per change. Technical failures are never shown as "not relevant".

## Operating Context

- Statuses: RELEVANT, NOT_RELEVANT, AMBIGUOUS, TECHNICAL_NOISE, PENDING_REVIEW, ERROR. PENDING_REVIEW is the analyst's work queue.
- Per change: PageCrawl data (AI summary, diff, before/after screenshots, changed elements), workflow nodes in order, browser investigation (screenshots, extracted text), the screened detail document, collected documents (kept for later parameter identification), final decision with explanation and evidence, model conversations.
- Content from regulator websites is in English, Spanish, French and Malay.

## Capabilities and Constraints

- Read-only for now: no actions (approve/override) are implemented yet.
- No authentication yet; must not be exposed beyond localhost.
- Retrieved web and PDF content is untrusted data: render as text, never as HTML.
- UI language: English.

## Evidence on Hand

Real assessed changes from MCMC, SIRIM and Austelco in the local MongoDB (`ri_business`), fixture regulator site under `tests/fixtures/sites/regulator`. No customers, testimonials or metrics exist; do not fabricate them.

## Product Principles

1. Evidence before verdict: never show a decision without what supports it.
2. Honest uncertainty: pending review and errors are first-class, not hidden.
3. Traceability over summarisation: every step can be opened, nothing is invented.
4. Calm, precise tool for daily work, not a marketing surface.

## Accessibility & Inclusion

No product-specific requirement established; WCAG 2.2 AA as baseline.
