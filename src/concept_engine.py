"""Real local NLP concept extraction and NetworkX prerequisite graph builder.

Uses only deterministic local algorithms (TF-IDF-style scoring, definitional
pattern matching, and co-occurrence dependency graphs) with zero paid APIs or
fake outputs.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Dict, List, Tuple

import networkx as nx
import numpy as np
import plotly.graph_objects as go

from src.pdf_processor import ExtractedDocument, split_sentences_with_pages

STOPWORDS = {
    "a", "about", "above", "across", "after", "again", "against", "all", "almost",
    "alone", "along", "already", "also", "although", "always", "am", "among", "an",
    "and", "another", "any", "anything", "are", "around", "as", "at", "back", "be",
    "became", "because", "become", "becomes", "been", "before", "being", "below",
    "between", "both", "but", "by", "can", "cannot", "could", "chapter", "course",
    "data", "day", "did", "different", "do", "does", "doing", "done", "down",
    "during", "each", "either", "else", "enough", "etc", "even", "ever", "every",
    "example", "examples", "few", "figure", "first", "for", "form", "found", "from",
    "further", "get", "give", "given", "go", "going", "good", "got", "great", "had",
    "has", "have", "having", "he", "her", "here", "hers", "herself", "him", "himself",
    "his", "how", "however", "i", "if", "important", "in", "include", "includes",
    "including", "into", "is", "it", "its", "itself", "just", "keep", "know", "known",
    "large", "last", "later", "least", "less", "let", "like", "likely", "made",
    "main", "make", "makes", "many", "may", "me", "might", "more", "most", "much",
    "must", "my", "myself", "name", "near", "need", "new", "next", "no", "non",
    "none", "nor", "not", "note", "now", "number", "of", "off", "often", "on",
    "once", "one", "only", "or", "order", "other", "others", "our", "out", "over",
    "own", "page", "part", "particular", "per", "perhaps", "point", "possible",
    "present", "problem", "process", "provide", "provides", "put", "quite", "rather",
    "really", "result", "results", "right", "said", "same", "say", "section", "see",
    "seem", "seems", "several", "shall", "she", "should", "show", "shown", "shows",
    "side", "since", "small", "so", "some", "something", "sometimes", "still", "study",
    "such", "system", "take", "taken", "than", "that", "the", "their", "them",
    "themselves", "then", "there", "therefore", "these", "they", "thing", "things",
    "think", "this", "those", "though", "three", "through", "thus", "time", "to",
    "today", "together", "too", "two", "under", "understand", "until", "up", "upon",
    "us", "use", "used", "using", "usually", "value", "various", "very", "want",
    "was", "way", "we", "well", "were", "what", "when", "where", "whether", "which",
    "while", "who", "whom", "whose", "why", "will", "with", "within", "without",
    "work", "would", "year", "years", "yet", "you", "your", "yours",
}

DEFINITION_HINTS = (
    "is defined as",
    "refers to",
    "is a ",
    "is an ",
    "are ",
    "means ",
    "consists of",
    "known as",
    "represents ",
    "allows ",
    ":",
)


@dataclass
class ConceptInfo:
    """Extracted concept with document evidence and scoring."""

    name: str
    canonical: str
    score: float
    frequency: int
    first_page: int
    pages: List[int]
    definition_sentence: str
    definition_page: int
    evidence_sentences: List[dict]


def _is_valid_token(token: str) -> bool:
    return (
        len(token) >= 3
        and token not in STOPWORDS
        and not token.isdigit()
        and bool(re.match(r"^[a-zA-Z][a-zA-Z0-9-]*$", token))
    )


def _extract_candidates_from_sentence(sentence: str) -> List[str]:
    """Extract meaningful unigram and bigram concept candidates from a sentence."""
    raw_tokens = re.findall(r"[A-Za-z][A-Za-z0-9-]*", sentence)
    candidates: List[str] = []

    for tok in raw_tokens:
        low = tok.lower()
        if _is_valid_token(low):
            candidates.append(low)

    for i in range(len(raw_tokens) - 1):
        t1, t2 = raw_tokens[i].lower(), raw_tokens[i + 1].lower()
        if _is_valid_token(t1) and _is_valid_token(t2):
            candidates.append(f"{t1} {t2}")

    return candidates


def _pick_display_name(canonical: str, text: str) -> str:
    """Choose a clean readable capitalization based on how the term appears in text."""
    pattern = re.compile(rf"\b{re.escape(canonical)}\b", re.IGNORECASE)
    matches = pattern.findall(text)
    if not matches:
        return canonical.title()
    for m in matches:
        if m.isupper() and len(m) >= 2:
            return m
    return canonical.title()


def _sentence_definition_score(sentence: str, canonical: str) -> float:
    """Rank how informative a sentence is for explaining a concept."""
    low = sentence.lower()
    score = 0.0
    if any(hint in low for hint in DEFINITION_HINTS):
        score += 3.0
    if low.startswith(canonical) or f" {canonical} is " in low or f" {canonical} are " in low:
        score += 2.5
    word_count = len(sentence.split())
    if 10 <= word_count <= 34:
        score += 1.5
    elif word_count < 8 or word_count > 55:
        score -= 1.0
    return score


def analyze_concepts(
    doc: ExtractedDocument,
    max_concepts: int = 12,
) -> Tuple[List[ConceptInfo], nx.DiGraph]:
    """Extract top concepts and build a directed prerequisite graph from the PDF."""
    sentences = split_sentences_with_pages(doc.pages)
    if not sentences:
        return [], nx.DiGraph()

    tf_counts: Counter = Counter()
    page_presence: Dict[str, set] = defaultdict(set)
    sent_matches: Dict[str, List[dict]] = defaultdict(list)
    first_pos: Dict[str, int] = {}

    for idx, sent in enumerate(sentences):
        cands = set(_extract_candidates_from_sentence(sent["text"]))
        for cand in cands:
            occurrences = len(
                re.findall(rf"\b{re.escape(cand)}\b", sent["text"], flags=re.IGNORECASE)
            )
            if occurrences == 0:
                continue
            tf_counts[cand] += occurrences
            page_presence[cand].add(sent["page"])
            sent_matches[cand].append(sent)
            if cand not in first_pos:
                first_pos[cand] = idx

    if not tf_counts:
        return [], nx.DiGraph()

    total_pages = max(1, doc.page_count)
    scored: List[Tuple[str, float]] = []

    for term, freq in tf_counts.items():
        # Filter out terms that appear only once unless document is very short
        if freq < 2 and len(sentences) > 10:
            continue
        df = len(page_presence[term])
        idf = math.log(1 + total_pages / df) + 1.0
        bigram_bonus = 1.35 if " " in term else 1.0
        # Reward terms that appear in definitional sentences
        def_bonus = 1.0 + 0.15 * sum(
            1 for s in sent_matches[term] if any(h in s["text"].lower() for h in DEFINITION_HINTS)
        )
        score = freq * idf * bigram_bonus * min(def_bonus, 1.6)
        scored.append((term, score))

    if not scored:
        # Fallback for very short documents
        scored = [(term, float(freq)) for term, freq in tf_counts.most_common(max_concepts)]

    scored.sort(key=lambda item: item[1], reverse=True)

    # Deduplicate overlapping unigrams/bigrams when a bigram completely dominates
    selected_terms: List[Tuple[str, float]] = []
    chosen_bigrams: List[str] = []
    for term, score in scored:
        if " " in term:
            selected_terms.append((term, score))
            chosen_bigrams.append(term)
        else:
            covered_by_bigram = any(
                term in bg.split() and tf_counts[term] <= tf_counts[bg] + 1
                for bg in chosen_bigrams
            )
            if not covered_by_bigram:
                selected_terms.append((term, score))
        if len(selected_terms) >= max_concepts:
            break

    max_raw = max((s for _, s in selected_terms), default=1.0)
    concepts: List[ConceptInfo] = []

    for term, raw_score in selected_terms:
        evidences = sent_matches[term]
        ranked_evidences = sorted(
            evidences,
            key=lambda s: _sentence_definition_score(s["text"], term),
            reverse=True,
        )
        best_sent = ranked_evidences[0]
        pages_sorted = sorted(page_presence[term])
        normalized_score = round(float(np.clip((raw_score / max_raw) * 100.0, 15.0, 100.0)), 1)

        concepts.append(
            ConceptInfo(
                name=_pick_display_name(term, doc.full_text),
                canonical=term,
                score=normalized_score,
                frequency=tf_counts[term],
                first_page=pages_sorted[0],
                pages=pages_sorted,
                definition_sentence=best_sent["text"],
                definition_page=best_sent["page"],
                evidence_sentences=ranked_evidences,
            )
        )

    # Build directed prerequisite graph (earlier-appearing -> later/co-occurring concept)
    graph = nx.DiGraph()
    for c in concepts:
        graph.add_node(
            c.name,
            score=c.score,
            frequency=c.frequency,
            first_page=c.first_page,
            first_pos=first_pos.get(c.canonical, 0),
        )

    co_occurrence: Counter = Counter()
    for sent in sentences:
        present = [
            c for c in concepts
            if re.search(rf"\b{re.escape(c.canonical)}\b", sent["text"], re.IGNORECASE)
        ]
        for i in range(len(present)):
            for j in range(i + 1, len(present)):
                a, b = present[i], present[j]
                pair = tuple(sorted([a.name, b.name]))
                co_occurrence[pair] += 1

    by_name = {c.name: c for c in concepts}
    for (name_a, name_b), weight in co_occurrence.items():
        ca, cb = by_name[name_a], by_name[name_b]
        pos_a = first_pos.get(ca.canonical, 0)
        pos_b = first_pos.get(cb.canonical, 0)
        if pos_a < pos_b:
            graph.add_edge(name_a, name_b, weight=weight)
        elif pos_b < pos_a:
            graph.add_edge(name_b, name_a, weight=weight)
        elif ca.score >= cb.score:
            graph.add_edge(name_a, name_b, weight=weight)
        else:
            graph.add_edge(name_b, name_a, weight=weight)

    # Ensure every node has at least a light sequential link if isolated and multiple concepts exist
    ordered_by_pos = sorted(concepts, key=lambda c: first_pos.get(c.canonical, 0))
    for i in range(len(ordered_by_pos) - 1):
        curr_name = ordered_by_pos[i].name
        next_name = ordered_by_pos[i + 1].name
        if graph.degree(curr_name) == 0 and not graph.has_edge(curr_name, next_name):
            graph.add_edge(curr_name, next_name, weight=1)

    return concepts, graph


def build_concept_graph_figure(
    graph: nx.DiGraph,
    mastery_map: Dict[str, float] | None = None,
) -> go.Figure:
    """Create a Plotly interactive network visualization of extracted concepts."""
    if graph.number_of_nodes() == 0:
        fig = go.Figure()
        fig.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font=dict(color="#F4F6FC"),
            height=340,
        )
        return fig

    pos = nx.spring_layout(graph, seed=42, k=1.2)

    edge_x: List[float | None] = []
    edge_y: List[float | None] = []
    for u, v in graph.edges():
        x0, y0 = pos[u]
        x1, y1 = pos[v]
        edge_x.extend([x0, x1, None])
        edge_y.extend([y0, y1, None])

    edge_trace = go.Scatter(
        x=edge_x,
        y=edge_y,
        line=dict(width=1.8, color="rgba(120, 149, 138, 0.55)"),
        hoverinfo="none",
        mode="lines",
    )

    node_x = []
    node_y = []
    node_text = []
    node_hover = []
    node_colors = []
    node_sizes = []

    for node, data in graph.nodes(data=True):
        x, y = pos[node]
        node_x.append(x)
        node_y.append(y)
        node_text.append(node)
        score = data.get("score", 50.0)
        freq = data.get("frequency", 1)
        first_page = data.get("first_page", 1)
        node_sizes.append(24 + (score / 100.0) * 18)

        if mastery_map and node in mastery_map:
            m = mastery_map[node]
            color = "#78958A" if m >= 70 else ("#D5A66B" if m >= 40 else "#142C3A")
            node_hover.append(
                f"<b>{node}</b><br>Importance: {score:.0f}/100<br>"
                f"Mentions: {freq} (First: p.{first_page})<br>Quiz Mastery: {m:.0f}%"
            )
        else:
            color = "#D5A66B" if graph.out_degree(node) >= 2 else "#142C3A"
            node_hover.append(
                f"<b>{node}</b><br>Importance: {score:.0f}/100<br>"
                f"Mentions: {freq} (First: p.{first_page})<br>"
                f"Prerequisite links: {graph.out_degree(node)}"
            )
        node_colors.append(color)

    node_trace = go.Scatter(
        x=node_x,
        y=node_y,
        mode="markers+text",
        text=node_text,
        textposition="top center",
        textfont=dict(color="#252B2A", size=12),
        hovertext=node_hover,
        hoverinfo="text",
        marker=dict(
            size=node_sizes,
            color=node_colors,
            line=dict(width=2.2, color="#FFFFFF"),
        ),
    )

    fig = go.Figure(data=[edge_trace, node_trace])
    fig.update_layout(
        showlegend=False,
        hovermode="closest",
        margin=dict(b=18, l=18, r=18, t=18),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#F7F5EF",
        xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
        yaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
        height=430,
    )
    return fig
