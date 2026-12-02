# Regulatory Intelligence Platform
# Technical Roadmap

**Version:** 0.1.0  
**Status:** Initial architecture  
**Language:** Python  
**Deployment:** Docker / Microservices  
**Orchestration:** LangGraph

---

## 1. Project Vision

Build a modular regulatory intelligence platform capable of monitoring regulatory websites across multiple countries, detecting changes, evaluating their relevance to a research department and analyzing associated regulatory documents.

The platform must transform web changes into structured, explainable and traceable regulatory intelligence.

### Main capabilities

1. Monitor multiple URLs associated with different analysts and accounts.
2. Retrieve detected changes through the PageCrawl API.
3. Identify and discard technical or visual noise.
4. Evaluate regulatory relevance using LLMs and department-specific knowledge.
5. Investigate ambiguous changes using browser automation.
6. Navigate modals, diagrams and dedicated detail pages.
7. Capture screenshots and discover associated documents.
8. Screen PDF documents using PyMuPDF.
9. Extract structured information using Docling in a later phase.
10. Maintain complete execution history and evidence traceability.

### Architectural principles

- Microservices must have clear business responsibilities.
- Each service must be independently deployable.
- LangGraph coordinates the research workflow; it does not replace the service architecture.
- External integrations must be encapsulated behind adapters.
- MongoDB stores business and regulatory knowledge.
- PostgreSQL stores LangGraph checkpoints.
- Messaging must be asynchronous where appropriate.
- All processing must be idempotent and traceable.
- LLM decisions must be structured and supported by evidence.
- Browser navigation and document processing must have explicit resource limits.

---

## 2. Target Architecture

### 2.1 Logical services

| Service | Responsibility |
|---|---|
| Ingestion Service | Poll PageCrawl and normalize detected changes |
| Regulatory Orchestrator | Execute LangGraph workflows |
| Browser Investigation Service | Investigate websites through Playwright MCP |
| Document Processing Service | Download, extract and screen documents |
| Knowledge Integration | Access regulatory knowledge through MongoDB MCP |
| Persistence / Data Layer | Store business entities, results and execution metadata |

Knowledge Integration may initially be a module inside the orchestrator rather than a separately deployed service. It must remain isolated behind an adapter.

Likewise, persistence is a logical responsibility, not necessarily a standalone microservice.

### 2.2 Infrastructure components

- MongoDB: business data, regulatory knowledge and results.
- PostgreSQL: LangGraph checkpoint storage.
- RabbitMQ: asynchronous event communication (initial proposal).
- Docker: service packaging and local orchestration.
- Object storage abstraction: screenshots, PDFs and extracted artifacts. Use a local Docker volume initially; support S3-compatible storage later.
- Centralized structured logging.

### 2.3 Service communication

Prefer asynchronous communication for long-running tasks.

Recommended initial event types:

- `change.detected`
- `change.normalized`
- `change.classification.requested`
- `change.classification.completed`
- `investigation.requested`
- `investigation.completed`
- `document.discovered`
- `document.screening.requested`
- `document.screening.completed`
- `workflow.completed`
- `workflow.failed`

Events must include:

- `event_id`
- `event_type`
- `event_version`
- `occurred_at`
- `execution_id`
- `correlation_id`
- `account_id`
- `payload`

Consumers must be idempotent.

Use retry policies and dead-letter queues. Do not rely on exactly-once message delivery.

---

## 3. Development Phases

# Phase 0 — Architecture and Repository Foundation

**Priority:** Critical  
**Scope:** MVP foundation

### Objective

Create the repository structure, service boundaries and development infrastructure.

### Deliverables

- Python monorepo.
- Independently deployable service directories.
- Dockerfiles for each service.
- Docker Compose development environment.
- Shared configuration conventions.
- Pydantic contracts.
- Logging and correlation IDs.
- Environment configuration.
- Health and readiness endpoints.
- Unit and integration test infrastructure.
- Ruff and mypy/pyright configuration.
- Architecture decision records (ADRs).

### Initial service structure

- `services/ingestion`
- `services/orchestrator`
- `services/browser`
- `services/documents`

### Definition of Done

- All services can be built independently.
- All services can start using Docker Compose.
- MongoDB and PostgreSQL are accessible.
- Services expose health endpoints.
- Configuration is loaded from environment variables.
- No credentials are committed.
- Tests and linting run successfully.
- Service contracts are documented.

---

# Phase 1 — PageCrawl Ingestion Service

**Priority:** MVP

### Objective

Retrieve changes from PageCrawl and publish normalized events.

### Deliverables

- PageCrawl API client.
- Polling worker.
- Account and analyst association.
- Monitored URL configuration.
- Incremental change retrieval.
- Payload normalization.
- Duplicate detection.
- Change persistence.
- Event publishing.
- Retry and failure handling.

### Change data model

```python
class DetectedChange:
    change_id: str
    account_id: str
    analyst_id: str
    source_url: str
    country: str
    detected_at: datetime
    summary: str
    diff: str
    pagecrawl_reference: str
    status: str
```

The implementation must use validated Pydantic models rather than relying on this conceptual example as a final database schema.

### Operational requirements

- Polling intervals must be configurable.
- API rate limits must be respected.
- Failed requests must be retried with bounded backoff.
- Duplicate events must not trigger duplicate workflows.
- The worker must support graceful shutdown.

### Definition of Done

- Changes can be retrieved through the real PageCrawl API.
- Payloads are normalized.
- Changes are associated with the correct account and analyst.
- Duplicate changes are handled idempotently.
- Events are published successfully.
- API failures do not crash the worker permanently.
- Integration tests cover the PageCrawl adapter.

---

# Phase 2 — Regulatory Knowledge and Relevance Classification

**Priority:** MVP

### Objective

Evaluate whether a detected change is relevant to the research department.

### Deliverables

- MongoDB MCP adapter.
- MCP transport abstraction for stdio and HTTP.
- Regulatory knowledge retrieval.
- Department technology lookup.
- Associated parameter lookup.
- Historical relevant/irrelevant element lookup.
- Deterministic noise filtering.
- LLM classification service.
- Structured classification schemas.
- Classification persistence.

### Classification statuses

- `RELEVANT`
- `NOT_RELEVANT`
- `AMBIGUOUS`
- `TECHNICAL_NOISE`
- `PENDING_REVIEW`
- `ERROR`

### Processing strategy

**Step 1 — Deterministic filtering**

Identify common technical noise:

- Visitor counters.
- Cookie banners.
- Footer changes.
- Navigation changes.
- Tracking elements.
- Repeated visual components.
- Non-substantive dynamic content.

**Step 2 — Knowledge retrieval**

Query MongoDB MCP for:

- Department technologies.
- Associated regulatory parameters.
- Relevant historical elements.
- Irrelevant historical elements.
- Relevant contextual information.

**Step 3 — Semantic classification**

Evaluate the normalized change using a configurable LLM.

The response must include:

- Classification.
- Explanation.
- Evidence.
- Related technologies.
- Related parameters.
- Confidence indicator.
- Recommended next action.

### Definition of Done

- MongoDB MCP queries work through the adapter.
- Both stdio and HTTP transports are supported where required by the actual MCP servers.
- Noise filtering is independently testable.
- LLM output is validated.
- Irrelevant changes receive an explicit status.
- Ambiguous changes can be routed to investigation.
- Errors are not silently classified as irrelevant.

---

# Phase 3 — LangGraph Regulatory Orchestrator

**Priority:** MVP

### Objective

Implement the central regulatory investigation workflow.

### Deliverables

- LangGraph state definition.
- Graph builder.
- Specialized graph nodes.
- Conditional routing.
- PostgreSQL checkpointer.
- Execution identifiers.
- Retry and timeout policies.
- Error recovery.
- Workflow event integration.
- Model configuration by node.

### Initial graph nodes

1. `load_change`
2. `retrieve_regulatory_context`
3. `filter_technical_noise`
4. `classify_relevance`
5. `route_classification`
6. `investigate_change`
7. `discover_documents`
8. `screen_documents`
9. `aggregate_findings`
10. `persist_results`
11. `finalize_execution`

### Conditional transitions

- Technical noise → persist and finish.
- Not relevant → persist and finish.
- Relevant and sufficiently understood → persist or investigate associated documents.
- Ambiguous → browser investigation.
- Browser failure → retry or pending review.
- Document discovered → document screening.
- Processing failure → error state and recovery policy.

### State design

The graph state should contain references and structured metadata, not large binary resources.

Suggested fields:

```python
class RegulatoryWorkflowState(TypedDict):
    execution_id: str
    correlation_id: str
    change_id: str
    account_id: str

    source_url: str
    change_summary: str
    change_diff: str

    classification: dict | None
    regulatory_context: dict | None

    investigation_required: bool
    investigation_result: dict | None

    discovered_documents: list
    document_results: list

    errors: list
    final_result: dict | None
```

The final implementation must validate state inputs and outputs using appropriate domain schemas.

### Definition of Done

- Main workflow executes end to end using test fixtures.
- Conditional branches work correctly.
- PostgreSQL checkpointing is functional.
- Workflow execution can resume after interruption.
- Each execution is independently identifiable.
- Graph nodes have unit tests.
- Failures and retries are observable.

---

# Phase 4 — Browser Investigation Service

**Priority:** MVP

### Objective

Resolve ambiguous changes by investigating the corresponding regulatory website.

### Deliverables

- Browser service.
- Playwright MCP integration.
- MCP client adapter.
- Navigation strategy.
- Page and element identification.
- Modal handling.
- Diagram exploration.
- Dedicated detail-page navigation.
- Screenshot capture.
- Visible content extraction.
- Document link discovery.
- URL deduplication.
- Exploration depth management.

### Supported scenarios

**1. Modal**

- Locate the relevant modal.
- Open it.
- Capture screenshot.
- Extract visible content.
- Discover document links.

**2. Diagram**

- Locate the relevant diagram.
- Interact with its elements when necessary.
- Capture relevant screenshots.
- Extract available descriptions and labels.
- Discover associated references.

**3. Dedicated page**

- Navigate to the detail page.
- Capture screenshot.
- Extract content.
- Identify associated documents and additional references.

**4. Documents and viewers**

- Identify the document URL or viewer URL.
- Register its origin and metadata.
- Pass supported PDF resources to the document service.
- Do not perform unrestricted recursive document exploration.

### Navigation limits

Initial MVP defaults:

- Maximum depth: 3 levels.
- Maximum discovered resources: 10 per execution.
- Configurable navigation timeout.
- Configurable retry count.
- Visited URL registry.
- URL canonicalization and deduplication.

Depth and resource limits must be shared across the execution, not independently reset by each navigation node.

### Screenshot metadata

- Screenshot identifier.
- Execution identifier.
- Source URL.
- Page URL.
- Capture timestamp.
- Navigation depth.
- Associated investigation step.
- Storage reference.

### Definition of Done

- Playwright MCP can navigate to the three supported scenarios.
- Screenshots are stored and referenced.
- Content extraction is structured.
- Associated document URLs are returned.
- Navigation limits are enforced.
- Duplicate URLs are ignored.
- Browser errors are recoverable.
- Browser actions are traceable.

---

# Phase 5 — Document Processing and PyMuPDF Screening

**Priority:** MVP

### Objective

Determine whether discovered PDF documents contain regulatory information relevant to the department.

### Deliverables

- Document Processing Service.
- Document download and validation.
- File metadata extraction.
- PyMuPDF integration.
- Page-level text extraction.
- Text segmentation.
- LLM screening.
- Structured screening results.
- Document-to-change relationship persistence.

### Screening information

- Technologies identified.
- Regulatory parameters.
- Regulatory requirements.
- Relevant dates.
- Thresholds and limits.
- Technical specifications.
- References and annexes.
- Supporting text excerpts.
- Page numbers.

### Processing rules

- PDFs must be validated before processing.
- Maximum file size must be configurable.
- Large documents must be segmented.
- Page references must be preserved.
- Extracted content must be treated as untrusted input.
- Failed documents must not stop unrelated document processing.
- Repeated document URLs or hashes should not be processed unnecessarily.

### Definition of Done

- The service downloads and processes test PDFs.
- PyMuPDF extracts text by page.
- Large documents are handled using chunking.
- LLM screening returns validated structured data.
- Relevant and irrelevant documents are explicitly distinguished.
- Errors and extraction limitations are recorded.
- Results are associated with their originating change.

---

# Phase 6 — Business Persistence and End-to-End Traceability

**Priority:** MVP foundation / continuous development

### Objective

Make every regulatory decision reproducible and auditable.

### Deliverables

- MongoDB business repositories.
- PostgreSQL LangGraph checkpoint persistence.
- Execution history.
- Correlation IDs across services.
- Structured logging.
- Event history.
- Prompt version tracking.
- Model identification.
- MCP invocation metadata.
- Screenshot and document references.
- Error and retry history.

### Important architectural distinction

MongoDB stores business entities and regulatory results.

PostgreSQL stores LangGraph execution checkpoints.

Checkpoints are not the business source of truth. Final business results must be explicitly persisted.

### Definition of Done

- Every change has an execution identifier.
- Every execution can be correlated across services.
- Classification decisions have supporting evidence.
- Checkpoints can be restored.
- Final results are persisted independently.
- Failed executions can be diagnosed.
- Model, prompt and tool versions are recorded.

---

# Phase 7 — Advanced Document Processing with Docling

**Priority:** Post-MVP

### Objective

Implement high-fidelity document digitization and structured regulatory extraction.

### Deliverables

- Docling MCP adapter.
- Document conversion and layout processing.
- OCR where necessary.
- Table extraction.
- Layout preservation.
- Page-level provenance.
- Parameter extraction.
- Technology extraction.
- Structured relationships.
- Unit normalization.
- Extraction validation.

### Advanced capabilities

- Extract regulatory tables.
- Identify parameter thresholds.
- Associate values with technologies.
- Identify units and conditions.
- Extract cross-page relationships.
- Compare extracted data with MongoDB knowledge.
- Support detailed document queries.

### Definition of Done

- Docling processes representative regulatory documents.
- Tables are extracted with structural relationships.
- Page provenance is preserved.
- Parameters and technologies are normalized.
- Outputs conform to validated schemas.
- Extracted data can be traced to source evidence.

---

# Phase 8 — Observability and Production Readiness

**Priority:** MVP foundation / advanced capabilities post-MVP

### Objective

Prepare the distributed platform for reliable continuous operation.

### Deliverables

- Centralized logs.
- Distributed tracing.
- Service metrics.
- Workflow execution metrics.
- Queue monitoring.
- Dead-letter queue handling.
- Alerting.
- LLM token and cost metrics.
- MCP call latency and error metrics.
- Browser execution metrics.
- Document processing metrics.
- Service-level health checks.

### Recommended metrics

- Changes detected per account.
- Changes classified as relevant.
- Technical noise percentage.
- Ambiguous classification percentage.
- Browser investigation success rate.
- Average browser execution time.
- Documents discovered.
- PDF screening success rate.
- Average processing time per document.
- LLM token consumption.
- Failed workflows.
- Queue processing delay.

### Definition of Done

- Every service exposes operational health.
- Workflow executions can be traced across services.
- Errors can be identified by service and execution.
- Queue backlogs are observable.
- Processing metrics are available.
- Critical failures can generate alerts.

---

# Phase 9 — Scaling and Intelligence Improvements

**Priority:** Post-MVP

### Objective

Improve accuracy, throughput and operational efficiency.

### Deliverables

- Per-account concurrency limits.
- Horizontal worker scaling.
- Rate-limit management.
- Human-in-the-loop review.
- Classification quality evaluation.
- Golden datasets.
- Prompt regression testing.
- Model selection by task.
- Cost optimization.
- Regulatory change deduplication across sources.
- Advanced version comparison.
- Dashboard and reporting.

### Definition of Done

- Services scale independently.
- Processing quotas are enforced.
- Classification quality is measurable.
- Model and prompt changes are regression-tested.
- Human review can resolve uncertain cases.
- Operational costs can be measured by account and workflow.

---

## 4. MVP Scope

The MVP is complete when the platform supports this end-to-end scenario:

1. PageCrawl detects a change.
2. Ingestion Service retrieves and normalizes it.
3. The change is persisted and published.
4. Regulatory Orchestrator starts a LangGraph execution.
5. Technical noise is filtered.
6. MongoDB MCP provides departmental regulatory context.
7. The LLM classifies the change.
8. Irrelevant changes are explicitly marked.
9. Ambiguous changes are sent to Browser Investigation Service.
10. Playwright MCP explores the relevant modal, diagram or detail page.
11. Screenshots and discovered document references are stored.
12. The Document Processing Service screens associated PDFs using PyMuPDF.
13. Results are aggregated and persisted.
14. The workflow is traceable and recoverable through PostgreSQL checkpoints.

### MVP exclusions

The following capabilities are explicitly postponed:

- Docling-based deep extraction.
- Full dashboard.
- Advanced OCR optimization.
- Automatic regulatory version comparison.
- Autonomous multi-agent collaboration.
- Complex knowledge graph construction.
- Model fine-tuning.
- Advanced cross-country regulatory analytics.
- Sophisticated predictive relevance models.

---

## 5. MVP Acceptance Criteria

The MVP must pass at least these end-to-end scenarios:

| Scenario | Expected result |
|---|---|
| Technical footer change | `TECHNICAL_NOISE` |
| Unrelated regulatory change | `NOT_RELEVANT` |
| Relevant regulatory change | `RELEVANT` |
| Ambiguous change | Browser investigation |
| Change with modal | Screenshot and extracted content |
| Change with diagram | Screenshot and extracted content |
| Change with dedicated page | Detail and document discovery |
| Change with PDF | PyMuPDF screening |
| PDF without relevant content | Explicitly irrelevant |
| MCP unavailable | Recoverable error |
| Workflow interrupted | Checkpoint recovery |
| Duplicate event | No duplicate processing |

---

## 6. Development Priorities

The implementation order should be:

1. Repository and service foundation.
2. Contracts and event schemas.
3. PageCrawl ingestion.
4. MongoDB knowledge integration.
5. Relevance classification.
6. LangGraph orchestration and PostgreSQL checkpointing.
7. Browser investigation.
8. PyMuPDF screening.
9. End-to-end integration.
10. Observability hardening.

Do not start Docling implementation before the MVP has been validated.

**Final architectural goal:** Build a distributed regulatory intelligence platform that converts detected web changes into structured, evidence-backed and auditable research results.