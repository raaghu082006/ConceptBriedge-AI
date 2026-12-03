"""Real prerequisite-ordered learning recovery plan builder."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

import networkx as nx

from src.concept_engine import ConceptInfo


@dataclass
class RecoveryStep:
    """A single targeted recovery step grounded in prerequisite order and PDF quotes."""

    order: int
    concept_name: str
    reason: str
    current_mastery: float | None
    prerequisites: List[str]
    source_page: int
    study_excerpt: str
    extra_excerpts: List[dict]


def build_recovery_plan(
    concepts: List[ConceptInfo],
    graph: nx.DiGraph,
    mastery_map: Dict[str, float],
    recovered_set: set[str],
    threshold: float = 70.0,
) -> List[RecoveryStep]:
    """Order weak concepts and their foundational prerequisites for recovery."""
    if not concepts:
        return []

    by_name = {c.name: c for c in concepts}

    # Identify weak concepts from real quiz results; if no quiz taken yet, return empty
    if not mastery_map:
        return []

    weak_concepts = [
        name
        for name, score in mastery_map.items()
        if score < threshold and name not in recovered_set and name in by_name
    ]
    if not weak_concepts:
        return []

    # Include upstream prerequisites from the NetworkX dependency graph
    needed: set[str] = set(weak_concepts)
    for weak in weak_concepts:
        if weak in graph:
            for ancestor in nx.ancestors(graph, weak):
                if ancestor in by_name and ancestor not in recovered_set:
                    ancestor_score = mastery_map.get(ancestor)
                    if ancestor_score is None or ancestor_score < threshold:
                        needed.add(ancestor)

    # Order concepts topologically if DAG, else fall back to first_page + importance
    subgraph = graph.subgraph(needed)
    try:
        ordered_names = list(nx.topological_sort(subgraph))
    except nx.NetworkXUnfeasible:
        ordered_names = sorted(
            needed,
            key=lambda n: (by_name[n].first_page, -by_name[n].score),
        )

    steps: List[RecoveryStep] = []
    for idx, name in enumerate(ordered_names, start=1):
        info = by_name[name]
        prereqs = [p for p in graph.predecessors(name) if p in by_name] if name in graph else []
        score = mastery_map.get(name)

        if name in weak_concepts:
            reason = f"Scored {score:.0f}% on diagnostic quiz (target: {threshold:.0f}%+)"
        else:
            reason = "Foundational prerequisite linked to your weak concepts"

        steps.append(
            RecoveryStep(
                order=idx,
                concept_name=name,
                reason=reason,
                current_mastery=score,
                prerequisites=prereqs,
                source_page=info.definition_page,
                study_excerpt=info.definition_sentence,
                extra_excerpts=info.evidence_sentences[:3],
            )
        )

    return steps
