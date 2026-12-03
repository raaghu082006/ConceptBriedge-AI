"""Fully local, deterministic, rule-based concept and structure extraction.

Extracts sections, definitions, key points, examples, keywords, importance
scores, prerequisite links, and exact source page references from PDF text or
plain study notes using PyMuPDF-extracted page text, regular expressions, and
lightweight local NLP heuristics — with ZERO Gemini/LLM or network calls.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from typing import Any, Iterable, Optional

try:  # Optional local-only NLTK tokenization (never triggers network downloads)
    from nltk.stem import PorterStemmer  # type: ignore

    _STEMMER = PorterStemmer()
except Exception:  # pragma: no cover - optional dependency guard
    _STEMMER = None

from modules.concept_schemas import (
    DifficultyLevel,
    ExtractedConceptSchema,
    RejectedConceptRecord,
)
from modules.concept_validator import (
    normalize_concept_name,
    validate_and_deduplicate_concepts,
)
from modules.pdf_processor import (
    PageContent,
    TextStructureBlock,
    parse_structured_blocks,
    split_sentences,
)

# Comprehensive English stopword set (embedded so runtime never needs nltk.download)
_STOPWORDS: frozenset[str] = frozenset(
    {
        "a", "about", "above", "after", "again", "against", "all", "also", "am", "an",
        "and", "any", "are", "as", "at", "be", "because", "been", "before", "being",
        "below", "between", "both", "but", "by", "can", "could", "did", "do", "does",
        "doing", "down", "during", "each", "either", "else", "etc", "even", "every",
        "few", "for", "from", "further", "get", "gets", "got", "had", "has", "have",
        "having", "he", "her", "here", "hers", "herself", "him", "himself", "his",
        "how", "however", "i", "if", "in", "including", "into", "is", "it", "its",
        "itself", "just", "known", "like", "many", "may", "me", "more", "most",
        "much", "must", "my", "myself", "neither", "no", "nor", "not", "now", "of",
        "off", "often", "on", "once", "one", "only", "or", "other", "our", "ours",
        "out", "over", "own", "page", "part", "per", "same", "see", "she", "should",
        "since", "so", "some", "such", "than", "that", "the", "their", "theirs",
        "them", "themselves", "then", "there", "these", "they", "this", "those",
        "through", "thus", "to", "too", "two", "under", "until", "up", "upon",
        "use", "used", "using", "usually", "very", "was", "we", "well", "were",
        "what", "when", "where", "which", "while", "who", "whom", "why", "will",
        "with", "within", "without", "would", "you", "your", "yours",
    }
)

# Words/phrases that should never stand alone as concept subjects
_NON_CONCEPT_SUBJECTS: frozenset[str] = frozenset(
    {
        "it", "this", "that", "these", "those", "there", "here", "they", "we",
        "you", "he", "she", "one", "two", "three", "some", "many", "most", "all",
        "each", "every", "both", "several", "various", "such", "which", "what",
        "who", "whose", "another", "other", "example", "for example", "note",
        "table", "figure", "section", "chapter", "unit", "module", "overview",
        "introduction", "summary", "conclusion", "abstract", "references",
        "appendix", "objective", "objectives", "learning objectives", "definition",
        "definitions", "key takeaways", "takeaways", "concept", "concepts", "topic",
        "topics", "unknown", "none", "following", "above", "below",
    }
)

_SENTENCE_LEAD_STRIP_RE = re.compile(
    r"^(?:(?:however|moreover|furthermore|therefore|additionally|specifically|"
    r"notably|importantly|formally|informally|basically|essentially|"
    r"in\s+general|in\s+contrast|for\s+example|for\s+instance|in\s+other\s+words|"
    r"specifically|first|second|third|finally|next|similarly),?\s+)+",
    re.IGNORECASE,
)

# Ordered definition patterns applied to individual verbatim sentences.
# Group 1 = candidate term, Group 2 = body/definition clause.
_DEFINITION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "is_defined_as",
        re.compile(
            r"^(?P<term>[A-Za-z0-9][A-Za-z0-9\s\-/()&,+]{1,65}?)\s+"
            r"(?:is|are)\s+defined\s+as\s+(?P<body>.{12,600})$",
            re.IGNORECASE,
        ),
    ),
    (
        "refers_to",
        re.compile(
            r"^(?P<term>[A-Za-z0-9][A-Za-z0-9\s\-/()&,+]{1,65}?)\s+"
            r"(?:refers?\s+to|denotes?|signifies)\s+(?P<body>.{12,600})$",
            re.IGNORECASE,
        ),
    ),
    (
        "means_or_represents",
        re.compile(
            r"^(?P<term>[A-Za-z0-9][A-Za-z0-9\s\-/()&,+]{1,65}?)\s+"
            r"(?:means|represents|describes|is\s+known\s+as|is\s+called)\s+(?P<body>.{12,600})$",
            re.IGNORECASE,
        ),
    ),
    (
        "colon_definition",
        re.compile(
            r"^(?P<term>[A-Za-z0-9][A-Za-z0-9\s\-/()&,+]{1,55}?)\s*"
            r"(?::|\s+[—–-]\s+)\s*(?P<body>.{16,600})$"
        ),
    ),
    (
        "is_a",
        re.compile(
            r"^(?P<term>[A-Za-z0-9][A-Za-z0-9\s\-/()&,+]{1,55}?)\s+"
            r"(?:is|are)\s+(?:a|an|the)\s+(?P<body>.{12,600})$",
            re.IGNORECASE,
        ),
    ),
)

_EXAMPLE_CUE_RE = re.compile(
    r"\b(?:for\s+example|for\s+instance|such\s+as|e\.g\.|example\s*:)\b",
    re.IGNORECASE,
)

_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-']{1,}")
_LEADING_ARTICLE_RE = re.compile(r"^(?:the|a|an)\s+", re.IGNORECASE)
_ACRONYM_PARENS_RE = re.compile(r"\(([A-Z]{2,8})\)$")

_BEGINNER_HINTS = frozenset(
    {
        "basic", "basics", "introductory", "introduction", "fundamental",
        "fundamentals", "simple", "elementary", "overview", "definition",
        "primary", "foundation",
    }
)
_ADVANCED_HINTS = frozenset(
    {
        "asymptotic", "theorem", "proof", "optimization", "concurrent",
        "distributed", "differential", "eigenvalue", "stochastic", "backpropagation",
        "transformer", "cryptographic", "compiler", "concurrency", "amortized",
        "np-complete", "bayesian", "variational", "thermodynamic", "quantum",
        "calculus", "architecture", "synchronization", "deadlock",
    }
)

_SUBJECT_STREAM_RULES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Computer Science & Data Structures",
        "Engineering & Technology",
        (
            "algorithm", "binary", "tree", "graph", "hash", "stack", "queue",
            "linked list", "sorting", "recursion", "complexity", "compiler",
            "operating system", "process", "thread", "deadlock", "database",
            "sql", "normalization", "network", "tcp", "http", "neural",
            "machine learning", "gradient", "python", "java", "software",
        ),
    ),
    (
        "Physics & Engineering",
        "Engineering & Technology",
        (
            "newton", "force", "velocity", "acceleration", "thermodynamics",
            "entropy", "voltage", "current", "resistance", "circuit", "optics",
            "quantum", "momentum", "kinetic", "potential energy", "electromagnetic",
        ),
    ),
    (
        "Mathematics",
        "Science",
        (
            "derivative", "integral", "matrix", "eigenvalue", "vector",
            "probability", "variance", "theorem", "lemma", "calculus",
            "polynomial", "differential equation", "linear algebra",
        ),
    ),
    (
        "Biology & Life Sciences",
        "Science",
        (
            "cell", "mitochondria", "photosynthesis", "dna", "rna", "protein",
            "enzyme", "osmosis", "genetics", "chromosome", "metabolism",
            "respiration", "neuron", "ecosystem",
        ),
    ),
    (
        "Chemistry",
        "Science",
        (
            "atom", "molecule", "covalent", "ionic", "molarity", "ph",
            "oxidation", "reduction", "catalyst", "enthalpy", "periodic",
            "electron", "bond", "reaction",
        ),
    ),
    (
        "Economics & Finance",
        "Commerce & Business",
        (
            "supply", "demand", "inflation", "gdp", "equilibrium", "elasticity",
            "accounting", "balance sheet", "revenue", "marginal cost", "interest",
            "market", "fiscal", "monetary",
        ),
    ),
    (
        "History & Humanities",
        "Arts & Humanities",
        (
            "revolution", "constitution", "empire", "treaty", "renaissance",
            "civilization", "philosophy", "ethics", "historiography", "colonial",
        ),
    ),
)


def _stem_token(token: str) -> str:
    low = token.lower()
    if _STEMMER is not None:
        try:
            return str(_STEMMER.stem(low))
        except Exception:
            pass
    if len(low) > 4 and low.endswith("ies"):
        return low[:-3] + "y"
    if len(low) > 4 and low.endswith("s") and not low.endswith("ss"):
        return low[:-1]
    return low


def _tokenize_significant(text: str) -> list[str]:
    return [
        tok.lower()
        for tok in _TOKEN_RE.findall(text)
        if len(tok) >= 3 and tok.lower() not in _STOPWORDS
    ]


def _clean_candidate_term(raw_term: str) -> Optional[str]:
    """Normalize and validate a candidate concept name; return None if generic/noisy."""
    term = " ".join(raw_term.strip().split())
    term = _SENTENCE_LEAD_STRIP_RE.sub("", term).strip()
    term = _LEADING_ARTICLE_RE.sub("", term).strip(" .,:;-—–\"'()[]{}")
    if not term or len(term) < 2 or len(term) > 90:
        return None
    words = term.split()
    if len(words) > 7:
        return None
    # Reject terms that start with lowercase connector verbs/clauses or pure numbers
    if re.fullmatch(r"[\d\W]+", term):
        return None
    low = term.lower()
    if low in _NON_CONCEPT_SUBJECTS or low in _STOPWORDS:
        return None
    # Reject clauses that include full verb phrases inside the subject name
    if any(w.lower() in {"because", "although", "however", "when", "where", "which", "that"} for w in words):
        return None
    # Clean casing for lowercase leading noun phrases
    if term[0].islower():
        term = " ".join(
            w if (w.isupper() or w.lower() in {"of", "and", "in", "to", "for", "on", "the"}) and idx > 0
            else w.capitalize()
            for idx, w in enumerate(words)
        )
    return term


def _infer_difficulty(text: str, *, sentence_count: int = 1) -> DifficultyLevel:
    low = text.lower()
    tokens = set(_TOKEN_RE.findall(low))
    if tokens & _ADVANCED_HINTS or any(h in low for h in ("np-complete", "big-o", "differential equation")):
        return "Advanced"
    if tokens & _BEGINNER_HINTS:
        return "Beginner"
    avg_len = sum(len(w) for w in tokens) / max(1, len(tokens))
    if avg_len >= 7.2 or sentence_count >= 4:
        return "Intermediate"
    return "Beginner"


def _format_keywords_for_concept(
    concept_name: str,
    supporting_text: str,
    doc_word_freq: Counter[str],
    max_keywords: int = 8,
) -> list[str]:
    """Extract ranked domain keywords from supporting sentences without fabrication."""
    local_counts = Counter(_tokenize_significant(supporting_text))
    name_tokens = set(_tokenize_significant(concept_name))

    scored: list[tuple[float, str]] = []
    for tok, cnt in local_counts.items():
        if tok in name_tokens:
            score = cnt * 2.5 + 1.5
        else:
            # Prefer locally prominent tokens over ubiquitous document filler
            idf_hint = 1.0 + math.log(1.0 + 10.0 / max(1, doc_word_freq[tok]))
            score = cnt * idf_hint
        scored.append((score, tok))

    scored.sort(key=lambda pair: (-pair[0], pair[1]))
    seen_stems: set[str] = set()
    keywords: list[str] = []
    for _, tok in scored:
        st = _stem_token(tok)
        if st in seen_stems:
            continue
        seen_stems.add(st)
        keywords.append(tok)
        if len(keywords) >= max_keywords:
            break
    return keywords


def _strip_list_marker(line: str) -> str:
    return re.sub(r"^(?:[-*•]+|\d+[.)])\s*", "", line).strip()


def _collect_section_sentences(
    blocks: list[TextStructureBlock],
) -> tuple[list[dict[str, Any]], dict[str, list[TextStructureBlock]]]:
    """Flatten structured blocks into indexed sentence records & section buckets."""
    sentence_records: list[dict[str, Any]] = []
    section_blocks: dict[str, list[TextStructureBlock]] = defaultdict(list)

    for block in blocks:
        section_name = block.section_title or "General Notes"
        section_blocks[section_name].append(block)
        if block.kind in {"heading", "subheading"}:
            continue
        raw_units = (
            [_strip_list_marker(ln) for ln in block.text.splitlines() if ln.strip()]
            if block.kind in {"bullet_list", "numbered_list"}
            else [block.text]
        )
        for unit in raw_units:
            for sent in split_sentences(unit):
                cleaned_sent = " ".join(sent.split()).strip()
                if len(cleaned_sent) < 15:
                    continue
                sentence_records.append(
                    {
                        "text": cleaned_sent,
                        "page": int(block.page_number),
                        "section": section_name,
                        "kind": block.kind,
                    }
                )
    return sentence_records, section_blocks


def _score_importance(
    *,
    is_explicit_definition: bool,
    is_heading_topic: bool,
    mention_count: int,
    page_span: int,
    supporting_count: int,
    example_count: int,
) -> float:
    """Compute a transparent, deterministic importance score in [0.25, 0.99]."""
    score = 0.25
    if is_explicit_definition:
        score += 0.30
    if is_heading_topic:
        score += 0.15
    score += min(0.18, 0.045 * max(0, mention_count - 1))
    score += min(0.10, 0.05 * max(0, page_span - 1))
    score += min(0.06, 0.02 * supporting_count)
    score += min(0.05, 0.03 * example_count)
    return round(max(0.25, min(0.99, score)), 2)


def _term_pattern(term: str) -> re.Pattern[str]:
    clean = _ACRONYM_PARENS_RE.sub("", term).strip() or term.strip()
    escaped = re.escape(clean)
    return re.compile(rf"(?<!\w){escaped}(?!\w)", re.IGNORECASE)


def _build_local_candidates(
    pages: list[PageContent],
) -> list[dict[str, Any]]:
    """Run rule-based extraction across structured PDF/note pages."""
    blocks = parse_structured_blocks(pages)
    sentence_records, section_blocks = _collect_section_sentences(blocks)

    full_text = "\n".join(p.text for p in pages if not p.is_empty and p.text.strip())
    doc_word_freq = Counter(_tokenize_significant(full_text))

    # Track merged concept candidates keyed by normalized concept name
    candidates: dict[str, dict[str, Any]] = {}

    def _register_candidate(
        *,
        term: str,
        definition: str,
        evidence: str,
        page: int,
        section: str,
        is_definition: bool,
        is_heading: bool,
        pattern_name: str,
    ) -> None:
        norm = normalize_concept_name(term)
        if not norm or len(norm) < 2:
            return
        existing = candidates.get(norm)
        if existing is None:
            candidates[norm] = {
                "name": term,
                "definition": definition,
                "section": section,
                "pages": {page},
                "evidence": [evidence],
                "sentences": [evidence],
                "is_definition": is_definition,
                "is_heading": is_heading,
                "patterns": [pattern_name],
            }
        else:
            existing["pages"].add(page)
            if is_definition and not existing["is_definition"]:
                existing["definition"] = definition
                existing["is_definition"] = True
            if is_heading:
                existing["is_heading"] = True
            if evidence not in existing["evidence"] and len(existing["evidence"]) < 8:
                existing["evidence"].append(evidence)
            if evidence not in existing["sentences"]:
                existing["sentences"].append(evidence)
            if pattern_name not in existing["patterns"]:
                existing["patterns"].append(pattern_name)

    # 1. Definition-pattern matching on every sentence
    for rec in sentence_records:
        sent = rec["text"]
        page = rec["page"]
        section = rec["section"]
        for pat_name, pat in _DEFINITION_PATTERNS:
            m = pat.match(sent)
            if not m:
                continue
            raw_term = m.group("term")
            body = m.group("body").strip()
            clean_term = _clean_candidate_term(raw_term)
            if not clean_term or len(body) < 12:
                continue
            # Build clean verbatim definition sentence
            definition_text = sent if len(sent) <= 450 else sent[:447].rstrip() + "..."
            if len(definition_text) < 12:
                continue
            _register_candidate(
                term=clean_term,
                definition=definition_text,
                evidence=sent,
                page=page,
                section=section,
                is_definition=True,
                is_heading=(clean_term.lower() == section.lower()),
                pattern_name=pat_name,
            )
            break

    # 2. Prominent heading/subheading concepts backed by non-empty explanatory blocks
    for section_title, sec_blks in section_blocks.items():
        if section_title == "General Notes":
            continue
        clean_title = _clean_candidate_term(section_title)
        if not clean_title:
            continue
        norm_title = normalize_concept_name(clean_title)
        body_blocks = [b for b in sec_blks if b.kind not in {"heading", "subheading"}]
        if not body_blocks:
            continue
        first_body = body_blocks[0]
        first_sents = split_sentences(first_body.text)
        lead_sent = first_sents[0] if first_sents else first_body.text
        lead_sent = " ".join(lead_sent.split()).strip()
        if len(lead_sent) < 20:
            continue
        _register_candidate(
            term=clean_title,
            definition=lead_sent[:450],
            evidence=lead_sent,
            page=first_body.page_number,
            section=section_title,
            is_definition=(norm_title in candidates and candidates[norm_title]["is_definition"]),
            is_heading=True,
            pattern_name="section_heading",
        )

    # 3. Fallback: repeated capitalized multi-word or domain terms with supporting sentences
    # Only engage fallback when explicit patterns + headings yield fewer than 3 concepts.
    if len(candidates) < 3 and sentence_records:
        phrase_re = re.compile(r"\b([A-Z][a-zA-Z]{2,}(?:\s+[A-Z][a-zA-Z]{2,}){0,2})\b")
        phrase_hits: dict[str, list[dict[str, Any]]] = defaultdict(list)
        phrase_display: dict[str, str] = {}
        for rec in sentence_records:
            for m in phrase_re.finditer(rec["text"]):
                cand = _clean_candidate_term(m.group(1))
                if not cand:
                    continue
                norm = normalize_concept_name(cand)
                if not norm or norm in candidates:
                    continue
                phrase_display.setdefault(norm, cand)
                phrase_hits[norm].append(rec)

        ranked_phrases = sorted(
            phrase_hits.items(),
            key=lambda kv: (-len({r["text"] for r in kv[1]}), kv[0]),
        )
        for norm, hits in ranked_phrases[:6]:
            if len(hits) < 2 and len(candidates) >= 2:
                continue
            lead = hits[0]
            _register_candidate(
                term=phrase_display[norm],
                definition=lead["text"][:450],
                evidence=lead["text"],
                page=lead["page"],
                section=lead["section"],
                is_definition=False,
                is_heading=False,
                pattern_name="frequent_key_term",
            )

    # Enrich every candidate with full-document mentions, key points, examples, keywords, importance
    enriched: list[dict[str, Any]] = []
    all_section_bullets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for b in blocks:
        if b.kind in {"bullet_list", "numbered_list"}:
            sec_key = b.section_title or "General Notes"
            for ln in b.text.splitlines():
                cleaned_item = _strip_list_marker(ln)
                if cleaned_item:
                    all_section_bullets[sec_key].append(
                        {"text": cleaned_item, "page": b.page_number}
                    )

    for norm, cand in candidates.items():
        term = cand["name"]
        term_rx = _term_pattern(term)
        mention_recs: list[dict[str, Any]] = []
        examples: list[str] = []
        key_points: list[str] = []

        for rec in sentence_records:
            if term_rx.search(rec["text"]):
                mention_recs.append(rec)
                cand["pages"].add(rec["page"])
                if rec["text"] not in cand["sentences"]:
                    cand["sentences"].append(rec["text"])
                if len(cand["evidence"]) < 5 and rec["text"] not in cand["evidence"]:
                    cand["evidence"].append(rec["text"])
                if _EXAMPLE_CUE_RE.search(rec["text"]) and rec["text"] not in examples:
                    examples.append(rec["text"][:280])

        # Also check immediate follow-up example sentences right after a mention
        for idx, rec in enumerate(sentence_records[:-1]):
            if term_rx.search(rec["text"]):
                nxt = sentence_records[idx + 1]
                if (
                    nxt["page"] == rec["page"]
                    and _EXAMPLE_CUE_RE.search(nxt["text"])
                    and nxt["text"] not in examples
                ):
                    examples.append(nxt["text"][:280])
                    cand["pages"].add(nxt["page"])
                    if len(cand["evidence"]) < 5 and nxt["text"] not in cand["evidence"]:
                        cand["evidence"].append(nxt["text"])

        # Collect bullet/numbered key points from the concept's section or mentioning sentences
        for b_item in all_section_bullets.get(cand["section"], []):
            b_txt = b_item["text"]
            if cand["is_heading"] or term_rx.search(b_txt):
                if b_txt not in key_points:
                    key_points.append(b_txt[:280])
                    cand["pages"].add(int(b_item["page"]))
                    if len(cand["evidence"]) < 6 and b_txt not in cand["evidence"]:
                        cand["evidence"].append(b_txt)
            if len(key_points) >= 5:
                break

        if len(key_points) < 3:
            for rec in mention_recs:
                sent_txt = rec["text"]
                if sent_txt != cand["definition"] and sent_txt not in key_points:
                    key_points.append(sent_txt[:280])
                if len(key_points) >= 5:
                    break

        combined_support = " ".join([cand["definition"], *key_points, *examples])
        keywords = _format_keywords_for_concept(term, combined_support, doc_word_freq, max_keywords=8)

        pages_sorted = sorted(int(p) for p in cand["pages"] if int(p) >= 1) or [1]
        importance_score = _score_importance(
            is_explicit_definition=bool(cand["is_definition"]),
            is_heading_topic=bool(cand["is_heading"]),
            mention_count=max(1, len(mention_recs)),
            page_span=len(pages_sorted),
            supporting_count=len(key_points),
            example_count=len(examples),
        )

        reasons: list[str] = []
        if cand["is_definition"]:
            reasons.append("explicit definition")
        if cand["is_heading"]:
            reasons.append("section heading")
        reasons.append(f"{max(1, len(mention_recs))} mention(s)")
        reasons.append(f"{len(pages_sorted)} page(s)")
        importance_text = (
            f"Importance {importance_score:.2f} (" + ", ".join(reasons) + ")."
        )

        # Explanation aggregates the definition plus up to 2 verbatim supporting sentences
        extra_sents = [
            s for s in cand["sentences"]
            if s != cand["definition"]
        ][:2]
        explanation = " ".join([cand["definition"], *extra_sents]).strip()
        if len(explanation) < 12:
            explanation = cand["definition"]

        difficulty = _infer_difficulty(combined_support, sentence_count=len(cand["sentences"]))

        enriched.append(
            {
                "norm": norm,
                "name": term,
                "definition": cand["definition"][:950],
                "explanation": explanation[:2900],
                "importance": importance_text[:590],
                "importance_score": importance_score,
                "difficulty": difficulty,
                "key_points": key_points[:10],
                "examples": examples[:6],
                "keywords": keywords,
                "source_pages": pages_sorted,
                "source_evidence": [e[:450] for e in cand["evidence"][:8]],
                "section": cand["section"],
                "confidence": importance_score,
            }
        )

    # Sort highest importance first, then earliest page
    enriched.sort(
        key=lambda item: (
            -float(item["importance_score"]),
            item["source_pages"][0],
            item["name"].lower(),
        )
    )

    # Populate related_concepts using shared keywords or co-occurring section/page
    for idx, item in enumerate(enriched):
        kw_set = set(item["keywords"])
        page_set = set(item["source_pages"])
        related: list[str] = []
        for other_idx, other in enumerate(enriched):
            if idx == other_idx:
                continue
            shared_kw = kw_set & set(other["keywords"])
            same_sec = item["section"] != "General Notes" and item["section"] == other["section"]
            shared_page = bool(page_set & set(other["source_pages"]))
            if len(shared_kw) >= 2 or same_sec or (shared_page and len(shared_kw) >= 1):
                related.append(other["name"])
            if len(related) >= 5:
                break
        item["related_concepts"] = related

    return enriched


def extract_rule_based_concepts_for_document(
    pages: list[PageContent],
    *,
    max_concepts: int = 35,
    min_confidence: float = 0.25,
) -> tuple[list[ExtractedConceptSchema], list[RejectedConceptRecord], list[str], int]:
    """Extract, validate, and deduplicate concepts from PageContent pages locally.

    Returns ``(accepted_concepts, rejected_concepts, warnings, duplicates_merged_count)``.
    Never invokes Gemini or any external LLM.
    """
    non_empty_pages = [p for p in pages if not p.is_empty and p.text.strip()]
    if not non_empty_pages:
        return [], [], ["No readable text pages were available for local extraction."], 0

    raw_candidates = _build_local_candidates(non_empty_pages)[:max_concepts]
    page_texts: dict[int, str] = {int(p.page_number): p.text for p in non_empty_pages}
    valid_pages = set(page_texts.keys())

    schema_candidates: list[ExtractedConceptSchema] = []
    schema_rejections: list[RejectedConceptRecord] = []

    for item in raw_candidates:
        try:
            schema_obj = ExtractedConceptSchema(
                name=item["name"],
                definition=item["definition"],
                explanation=item["explanation"],
                importance=item["importance"],
                difficulty=item["difficulty"],
                key_points=item["key_points"],
                examples=item["examples"],
                keywords=item["keywords"],
                source_pages=item["source_pages"],
                related_concepts=item["related_concepts"],
                confidence=float(item["confidence"]),
                source_evidence=item["source_evidence"],
            )
            schema_candidates.append(schema_obj)
        except Exception as exc:
            schema_rejections.append(
                RejectedConceptRecord(
                    name=str(item.get("name") or "Candidate")[:120],
                    reason=f"Rule candidate schema check failed: {exc}",
                    source_pages=[int(p) for p in item.get("source_pages") or []],
                    raw_data={"name": item.get("name")},
                )
            )

    validation = validate_and_deduplicate_concepts(
        schema_candidates,
        pages_text_by_number=page_texts,
        valid_page_numbers=valid_pages,
        min_confidence=min_confidence,
    )
    all_rejected = schema_rejections + list(validation.rejected_concepts)
    return (
        list(validation.accepted_concepts),
        all_rejected,
        list(validation.warnings),
        int(validation.duplicates_merged_count),
    )


def _detect_subject_and_category(
    file_name: str,
    full_text: str,
    headings: list[str],
    existing_subject_names: Iterable[str],
) -> tuple[str, bool, str]:
    """Determine subject name, uncertainty flag, and curriculum stream locally."""
    low_text = full_text.lower()
    low_name = file_name.lower()

    # 1. Check overlap with student's existing subjects first
    for subj in existing_subject_names:
        clean_subj = str(subj).strip()
        if not clean_subj:
            continue
        if clean_subj.lower() in low_name or clean_subj.lower() in low_text:
            _, cat = _classify_stream(f"{clean_subj} {low_text[:2000]}")
            return clean_subj, False, cat

    # 2. Classify against domain topic tables
    best_subject = ""
    best_category = "Independent Learning"
    best_hits = 0
    for subj_label, stream_cat, markers in _SUBJECT_STREAM_RULES:
        hits = sum(1 for m in markers if m in low_text or m in low_name)
        if hits > best_hits:
            best_hits = hits
            best_subject = subj_label
            best_category = stream_cat

    if best_hits >= 2 and best_subject:
        return best_subject, False, best_category

    # 3. Derive clean subject name from top heading or sanitized filename
    for h in headings:
        cleaned = _clean_candidate_term(h)
        if cleaned and len(cleaned) >= 4:
            return cleaned[:60], False, best_category

    stem = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", file_name)
    stem = re.sub(r"[_\-]+", " ", stem).strip()
    if len(stem) >= 3 and not re.fullmatch(r"[\d\s]+|notes|document|upload|file", stem, re.IGNORECASE):
        return stem.title()[:60], False, best_category

    return "", True, "Independent Learning"


def _classify_stream(text: str) -> tuple[str, str]:
    low = text.lower()
    best_subj = ""
    best_cat = "Independent Learning"
    best_hits = 0
    for subj_label, stream_cat, markers in _SUBJECT_STREAM_RULES:
        hits = sum(1 for m in markers if m in low)
        if hits > best_hits:
            best_hits = hits
            best_subj = subj_label
            best_cat = stream_cat
    return best_subj, best_cat


def analyze_material_locally(
    *,
    file_name: str,
    extracted_text: str,
    pages: Optional[list[PageContent]] = None,
    existing_subject_names: Optional[list[str]] = None,
    pedagogy_resolver: Optional[Any] = None,
    max_concepts: int = 20,
) -> dict[str, Any]:
    """Analyze uploaded PDF/notes completely locally for the FastAPI upload preview UI.

    Produces the exact shape expected by ``UploadMaterialView.tsx`` and
    ``database.subject_ops.confirm_material_to_subject`` while adding rich local
    metadata (`keywords`, `sourcePages`, `importanceScore`, `importance`).
    """
    active_pages = [
        p for p in (pages or [])
        if not p.is_empty and p.text and p.text.strip()
    ]
    if not active_pages:
        active_pages = [
            PageContent(
                page_number=1,
                raw_text=extracted_text,
                text=extracted_text,
                char_count=len(extracted_text),
                is_empty=not bool(extracted_text.strip()),
            )
        ]

    blocks = parse_structured_blocks(active_pages)
    headings: list[str] = []
    seen_headings: set[str] = set()
    for blk in blocks:
        if blk.kind in {"heading", "subheading"}:
            key = blk.text.lower()
            if key not in seen_headings:
                seen_headings.add(key)
                headings.append(blk.text)

    raw_candidates = _build_local_candidates(active_pages)[:max_concepts]

    detected_subj, uncertain, category = _detect_subject_and_category(
        file_name=file_name,
        full_text=extracted_text,
        headings=headings,
        existing_subject_names=existing_subject_names or [],
    )

    pedagogy_focus = (
        pedagogy_resolver(detected_subj or file_name, category)
        if callable(pedagogy_resolver)
        else "Concept Mastery, Grounded Definitions, and Practice"
    )

    # Suggest level based on average inferred difficulty
    diff_counts = Counter(c["difficulty"] for c in raw_candidates)
    if diff_counts["Advanced"] >= max(2, len(raw_candidates) // 2):
        suggested_level = "Postgraduate"
    elif diff_counts["Beginner"] >= max(2, (len(raw_candidates) * 2) // 3):
        suggested_level = "High School"
    else:
        suggested_level = "Undergraduate"

    # Build grounded summary from the first 2 real sentences of the document
    all_sents = split_sentences(extracted_text)
    if all_sents:
        document_summary = " ".join(all_sents[:2])[:320].strip()
    else:
        document_summary = extracted_text[:300].strip()

    # Map candidates to frontend format with tempId & prerequisite inference
    norm_to_temp: dict[str, str] = {}
    frontend_concepts: list[dict[str, Any]] = []
    chapter_topics: dict[str, list[str]] = defaultdict(list)

    for idx, item in enumerate(raw_candidates, start=1):
        temp_id = f"c{idx}"
        norm_to_temp[item["norm"]] = temp_id
        diff_lower = item["difficulty"].lower()
        fe_diff = (
            "foundational"
            if diff_lower == "beginner"
            else ("advanced" if diff_lower == "advanced" else "intermediate")
        )
        chap_title = item["section"] if item["section"] != "General Notes" else (
            headings[0] if headings else "Core Concepts"
        )
        if item["name"] not in chapter_topics[chap_title]:
            chapter_topics[chap_title].append(item["name"])

        frontend_concepts.append(
            {
                "tempId": temp_id,
                "name": item["name"],
                "chapterTitle": chap_title,
                "topic": chap_title,
                "difficulty": fe_diff,
                "summary": item["definition"][:280],
                "definition": item["definition"],
                "explanation": item["explanation"],
                "importance": item["importance"],
                "importanceScore": float(item["importance_score"]),
                "keywords": list(item["keywords"]),
                "keyPoints": list(item["key_points"]),
                "examples": list(item["examples"]),
                "sourcePages": list(item["source_pages"]),
                "sourceEvidence": list(item["source_evidence"]),
                "prerequisiteTempIds": [],
                "relatedTempIds": [],
                "extractionSource": "local_rule_engine",
                "_norm": item["norm"],
                "_support_lower": item["explanation"].lower(),
                "_first_page": item["source_pages"][0],
                "_related_names": list(item["related_concepts"]),
            }
        )

    # Resolve prerequisiteTempIds & relatedTempIds cleanly
    for item in frontend_concepts:
        prereqs: list[str] = []
        related: list[str] = []
        for other in frontend_concepts:
            if other["tempId"] == item["tempId"]:
                continue
            # Prerequisite if `other` appeared earlier or same page and is explicitly referenced in `item`
            if other["_first_page"] <= item["_first_page"]:
                if _term_pattern(other["name"]).search(item["_support_lower"]):
                    prereqs.append(other["tempId"])
            if other["name"] in item["_related_names"] and other["tempId"] not in related:
                related.append(other["tempId"])
        item["prerequisiteTempIds"] = prereqs[:3]
        item["relatedTempIds"] = related[:4]

    for item in frontend_concepts:
        item.pop("_norm", None)
        item.pop("_support_lower", None)
        item.pop("_first_page", None)
        item.pop("_related_names", None)

    chapters: list[dict[str, Any]] = []
    seen_ch_keys: set[str] = set()
    for ch_title in headings:
        key = ch_title.lower()
        if key in seen_ch_keys:
            continue
        seen_ch_keys.add(key)
        topics = chapter_topics.get(ch_title, [])[:8]
        if topics or len(headings) <= 6:
            chapters.append({"title": ch_title, "topics": topics or [ch_title]})

    for ch_title, topics in chapter_topics.items():
        if ch_title.lower() not in seen_ch_keys:
            seen_ch_keys.add(ch_title.lower())
            chapters.append({"title": ch_title, "topics": topics[:8]})

    if not chapters:
        chapters = [
            {
                "title": "Core Material",
                "topics": [c["name"] for c in frontend_concepts[:6]] or [detected_subj or "Study Notes"],
            }
        ]

    return {
        "detectedSubject": "" if uncertain else detected_subj,
        "isUncertainSubject": uncertain,
        "suggestedCategory": category,
        "suggestedLevel": suggested_level,
        "pedagogyFocus": pedagogy_focus,
        "documentSummary": document_summary,
        "chapters": chapters,
        "concepts": frontend_concepts,
        "extractionSource": "local_rule_engine",
        "extractionEngineStatus": "Local PDF Extraction Active",
    }
