"""Starts, resumes or skips a workflow execution. thread_id = execution_id (stable per change)."""

import logging
from enum import StrEnum
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.graph.state import CompiledStateGraph

from common.log import trace_context
from orchestrator.state import WorkflowState, execution_id_for, initial_state

logger = logging.getLogger(__name__)


class RunOutcome(StrEnum):
    COMPLETED = "COMPLETED"  # ran from the start
    RESUMED = "RESUMED"  # continued an interrupted execution from its last checkpoint
    DUPLICATE = "DUPLICATE"  # already finished: nothing done


class WorkflowRunner:
    def __init__(self, graph: CompiledStateGraph[WorkflowState, Any, Any, Any]) -> None:
        self._graph = graph

    async def run(self, change_id: str, account_id: str, correlation_id: str) -> RunOutcome:
        execution_id = execution_id_for(change_id)
        config: RunnableConfig = {"configurable": {"thread_id": execution_id}}
        with trace_context(
            execution_id=execution_id,
            change_id=change_id,
            account_id=account_id,
            correlation_id=correlation_id,
        ):
            snapshot = await self._graph.aget_state(config)
            if snapshot.values and not snapshot.next:
                logger.info("Execution already finished; duplicate event ignored")
                return RunOutcome.DUPLICATE
            if snapshot.next:
                logger.info("Resuming interrupted execution at %s", list(snapshot.next))
                await self._graph.ainvoke(None, config)
                return RunOutcome.RESUMED
            await self._graph.ainvoke(initial_state(change_id, account_id, correlation_id), config)
            return RunOutcome.COMPLETED
