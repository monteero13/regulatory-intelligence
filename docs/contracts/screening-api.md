# Screening API v1 (orchestrator → documents)

Source of truth: `packages/contracts/src/contracts/screening.py`. Decisions: [ADR 0010](../decisions/0010-document-screening.md).

`POST /v1/screenings` — one document per request, synchronous. Orchestrator client timeout: `DOCUMENTS_TIMEOUT_SECONDS` (180). `X-Correlation-ID` is propagated.

## Request

| Field | Type | Rules |
|---|---|---|
| `execution_id`, `correlation_id`, `change_id`, `account_id` | string | 1–128 chars |
| `document_url` | URL | document discovered by the browser |
| `technologies`, `parameters` | list[string] | ≤ 50 each, from the retrieved regulatory context |

## Response

| Field | Description |
|---|---|
| `status` | `SCREENED`, `UNSUPPORTED`, `NO_TEXT`, `FAILED` |
| `relevant` | `true`, `false`, or `null` = undecided (always `null` unless `SCREENED`) |
| `explanation` | model explanation plus verification notes |
| `findings[]` | `kind`, `value`, verbatim `quote` (≤ 500), `page` (1-based); verified against the page text |
| `document_sha256`, `storage_ref`, `page_count` | document identity and stored copy |
| `pages_screened`, `coverage_complete` | what the LLM saw; incomplete coverage never yields `false` |
| `screening_id`, `reused` | reuse of an identical screening (same content, terms, prompt, model) |
| `classifier`, `prompt_version` | traceability |
| `error` | reason when not `SCREENED` |
| `method` | (v1.1, optional) `fast` or `agent` (ADR 0013) |

## Errors

| HTTP | Orchestrator handling |
|---|---|
| 200 + `status` | business outcome; `relevant=null` → `PENDING_REVIEW` |
| 422 | contract bug: not retried (`ServiceRejected`) |
| 5xx / network error | dependency unavailable → `relevant=null` for that document |

Document text is untrusted data; it is never treated as instructions.
