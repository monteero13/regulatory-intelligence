"""Classification domain models (CLAUDE.md §7). Internal to the orchestrator."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from contracts import ClassificationStatus


class Confidence(StrEnum):
    """Ordinal indicator. Not a calibrated probability (CLAUDE.md §7)."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class NextAction(StrEnum):
    PERSIST = "PERSIST"
    INVESTIGATE = "INVESTIGATE"
    SCREEN_DOCUMENTS = "SCREEN_DOCUMENTS"
    HUMAN_REVIEW = "HUMAN_REVIEW"
    RETRY = "RETRY"


class ContextKind(StrEnum):
    TECHNOLOGY = "TECHNOLOGY"
    PARAMETER = "PARAMETER"
    HISTORICAL_RELEVANT = "HISTORICAL_RELEVANT"
    HISTORICAL_IRRELEVANT = "HISTORICAL_IRRELEVANT"
    OTHER = "OTHER"


class ContextItem(BaseModel):
    """One piece of regulatory knowledge. The MongoDB MCP adapter maps its tool output into this."""

    model_config = ConfigDict(frozen=True)

    kind: ContextKind
    reference: str = Field(min_length=1, description="Stable source reference for traceability")
    content: str


class RegulatoryContext(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: list[ContextItem] = []


class ChangeInput(BaseModel):
    """What the classifier sees of a detected change (read from `changes`, owner: ingestion)."""

    model_config = ConfigDict(frozen=True)

    change_id: str
    source_url: HttpUrl
    summary: str | None = None
    diff: str | None = None
    diff_truncated: bool = False


class Evidence(BaseModel):
    model_config = ConfigDict(frozen=True)

    quote: str = Field(min_length=1, description="Verbatim text copied from the input")
    source: str = Field(min_length=1, description="'diff', 'summary' or a context reference")


class ClassificationResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: ClassificationStatus
    explanation: str
    evidence: list[Evidence] = []
    related_technologies: list[str] = []
    related_parameters: list[str] = []
    confidence: Confidence
    recommended_next_action: NextAction
    # Traceability (CLAUDE.md §8)
    classifier: str = Field(description="'noise_filter/<version>' or the LLM model identifier")
    prompt_version: str | None = None
    error: str | None = None
