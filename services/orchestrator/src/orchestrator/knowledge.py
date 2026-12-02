"""Knowledge providers. The MongoDB MCP adapter is pending the real server's contract (ADR 0007).

StaticKnowledgeProvider serves a JSON file in our internal format: for development and
end-to-end tests only. It does not describe the real knowledge database.
"""

from pathlib import Path

from orchestrator.domain import ChangeInput, RegulatoryContext


class StaticKnowledgeProvider:
    def __init__(self, path: Path) -> None:
        # Loaded once at startup; invalid files fail fast.
        self._context = RegulatoryContext.model_validate_json(path.read_text())

    async def retrieve(self, change: ChangeInput) -> RegulatoryContext:
        return self._context
