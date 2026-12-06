"""Compiled LangGraph 4-node StateGraph for multi-agent incident investigation."""

from pathlib import Path
from typing import Any

import httpx
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from aiops.agents.nodes import (
    InvestigationState,
    make_investigator_node,
    make_rag_researcher_node,
    make_rca_planner_node,
    make_router_node,
)
from aiops.config import AIOpsSettings
from aiops.llm.gateway import LLMGateway
from aiops.rag.store import HybridKnowledgeStore


def build_investigation_graph(
    *,
    db: Session,
    settings: AIOpsSettings,
    gateway: LLMGateway,
    store: HybridKnowledgeStore,
    http_client: httpx.Client | None = None,
    repo_dir: str | Path = ".",
    checkpointer: Any | None = None,
):
    """Build and compile the 4-node LangGraph multi-agent investigation workflow."""
    graph = StateGraph(InvestigationState)

    graph.add_node("router_node", make_router_node(db=db, gateway=gateway))
    graph.add_node(
        "investigator_node",
        make_investigator_node(
            settings=settings,
            http_client=http_client,
            repo_dir=repo_dir,
        ),
    )
    graph.add_node("rag_researcher_node", make_rag_researcher_node(db=db, store=store))
    graph.add_node("rca_planner_node", make_rca_planner_node(db=db, gateway=gateway))

    graph.add_edge(START, "router_node")
    graph.add_edge("router_node", "investigator_node")
    graph.add_edge("investigator_node", "rag_researcher_node")
    graph.add_edge("rag_researcher_node", "rca_planner_node")
    graph.add_edge("rca_planner_node", END)

    return graph.compile(checkpointer=checkpointer or MemorySaver())


__all__ = ["InvestigationState", "build_investigation_graph"]
