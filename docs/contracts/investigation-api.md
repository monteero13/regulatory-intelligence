# Investigation API v1 (orchestrator → browser)

Source of truth: `packages/contracts/src/contracts/investigation.py`. Decisions: [ADR 0009](../decisions/0009-browser-investigation.md).

`POST /v1/investigations` — synchronous; the orchestrator's client timeout (`BROWSER_TIMEOUT_SECONDS`, 240) is above the browser's own budget (`INVESTIGATION_TIMEOUT_SECONDS`, 180). `X-Correlation-ID` is propagated.

## Request

| Field | Type | Rules |
|---|---|---|
| `execution_id`, `correlation_id`, `change_id`, `account_id` | string | 1–128 chars, traceability |
| `source_url` | URL | page where the change was detected |
| `hints` | list[string] | ≤ 20 items, ≤ 500 chars each: changed text fragments + summary |
| `max_depth` | int | 0–3, default 3 |
| `max_resources` | int | 1–10, default 10, shared by the whole execution |

Unknown fields are rejected.

## Response

| Field | Description |
|---|---|
| `status` | `COMPLETED` (findings may be empty) or `FAILED` (source page not investigable) |
| `screenshots[]` | `screenshot_id`, `storage_ref` (`artifact://screenshots/<execution_id>/…`), `page_url`, `depth`, `step`, `captured_at` |
| `extracted[]` | `scenario` (`PAGE`, `MODAL`, `DIAGRAM`, `DEDICATED_PAGE`), `page_url`, `depth`, `step`, `label`, `excerpt` (≤ 2000 chars), `content_ref` (full text) |
| `discovered_urls[]` | same-site and external URLs seen (external ones are never visited) |
| `document_refs[]` | ≤ 10 document URLs (pdf, doc, xls…), canonical, never opened by the browser |
| `navigation[]` | `step`, `action`, `target`, `depth`, `outcome` (`ok`/`error`/`skipped`), `detail` |
| `selection` | `deterministic`, `llm` or `none` |
| `error` | reason when `FAILED` |
| `investigation_id` | (v1.1, optional) id of the persisted record in `investigations` |
| `tooling` | (v1.1, optional) `mcp_server` (name + version), `adapter_contract`, `mcp_calls`, `selector_model`, `selector_prompt_version` |

## Errors

| HTTP | Orchestrator handling |
|---|---|
| 422 | contract bug: not retried (`InvestigationRejected`) |
| 503 / 504 / network error | dependency unavailable → `PENDING_REVIEW` |

Extracted page content is untrusted data: consumers must never treat it as instructions.
