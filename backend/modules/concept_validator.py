"""Validation, grounding verification, and safe deduplication for extracted concepts."""

from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel, Field

from modules.concept_schemas import ExtractedConceptSchema, RejectedConceptRecord

_GENERIC_NAMES = frozenset(
    {
        "concept",
        "concepts",
        "topic",
        "topics",
        "introduction",
        "overview",
        "summary",
        "unknown",
        "none",
        "n/a",
        "na",
        "example",
        "examples",
        "definition",
    }
)

_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "that",
        "with",
        "this",
        "from",
        "into",
        "which",
        "when",
        "where",
        "what",
        "are",
        "was",
        "were",
        "have",
        "has",
        "had",
        "can",
        "will",
        "not",
        "but",
        "its",
        "their",
        "they",
        "such",
        "used",
        "using",
    }
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")


class ConceptValidationResult(BaseModel):
    accepted_concepts: list[ExtractedConceptSchema] = Field(default_factory=list)
    rejected_concepts: list[RejectedConceptRecord] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    duplicates_merged_count: int = 0


def normalize_concept_name(name: str) -> str:
    """Canonicalize a concept name for exact/near-exact duplicate matching."""
    tokens = _TOKEN_RE.findall(name.lower())
    # Light plural normalization only on trailing 's' of long tokens (avoids altering short words)
    normalized_tokens: list[str] = []
    for tok in tokens:
        if len(tok) > 4 and tok.endswith("s") and not tok.endswith("ss"):
            normalized_tokens.append(tok[:-1])
        else:
            normalized_tokens.append(tok)
    return " ".join(normalized_tokens)


def _normalize_whitespace_lower(text: str) -> str:
    return " ".join(text.lower().split())


def _meaningful_tokens(text: str) -> set[str]:
    return {t for t in _TOKEN_RE.findall(text.lower()) if len(t) >= 3 and t not in _STOPWORDS}


def is_evidence_grounded(
    evidence_list: list[str],
    cited_pages: list[int],
    pages_text_by_number: dict[int, str],
    *,
    min_token_overlap: float = 0.5,
) -> bool:
    """Verify at least one source_evidence excerpt is supported by the cited PDF pages."""
    combined_source = " ".join(
        pages_text_by_number.get(page_num, "") for page_num in cited_pages
    )
    normalized_source = _normalize_whitespace_lower(combined_source)
    if not normalized_source:
        return False

    source_tokens = _meaningful_tokens(normalized_source)
    for excerpt in evidence_list:
        norm_excerpt = _normalize_whitespace_lower(excerpt)
        if not norm_excerpt:
            continue
        # Direct substring match (or 24+ char anchor)
        if norm_excerpt in normalized_source:
            return True
        if len(norm_excerpt) >= 24 and norm_excerpt[:24] in normalized_source:
            return True

        excerpt_tokens = _meaningful_tokens(norm_excerpt)
        if not excerpt_tokens:
            # Short symbol/code excerpt check
            raw_tokens = set(_TOKEN_RE.findall(norm_excerpt))
            if raw_tokens and raw_tokens.issubset(set(_TOKEN_RE.findall(normalized_source))):
                return True
            continue

        overlap_ratio = len(excerpt_tokens & source_tokens) / len(excerpt_tokens)
        if overlap_ratio >= min_token_overlap:
            return True

    return False


def _merge_str_lists(primary: list[str], secondary: list[str], *, limit: int) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for item in [*primary, *secondary]:
        key = item.strip().lower()
        if key and key not in seen:
            seen.add(key)
            merged.append(item.strip())
        if len(merged) >= limit:
            break
    return merged


def merge_duplicate_concepts(
    existing: ExtractedConceptSchema,
    incoming: ExtractedConceptSchema,
) -> ExtractedConceptSchema:
    """Safely merge two duplicate concepts, keeping richer explanations and unioning evidence."""
    prefer_incoming = (
        incoming.confidence > existing.confidence
        or (
            incoming.confidence == existing.confidence
            and len(incoming.explanation) > len(existing.explanation)
        )
    )
    primary, secondary = (incoming, existing) if prefer_incoming else (existing, incoming)

    merged_pages = sorted(set(existing.source_pages) | set(incoming.source_pages))
    merged_confidence = round(max(existing.confidence, incoming.confidence), 4)

    return ExtractedConceptSchema(
        name=primary.name,
        definition=(
            primary.definition
            if len(primary.definition) >= len(secondary.definition)
            else secondary.definition
        ),
        explanation=(
            primary.explanation
            if len(primary.explanation) >= len(secondary.explanation)
            else secondary.explanation
        ),
        importance=(
            primary.importance
            if len(primary.importance) >= len(secondary.importance)
            else secondary.importance
        ),
        difficulty=primary.difficulty,
        key_points=_merge_str_lists(primary.key_points, secondary.key_points, limit=15),
        examples=_merge_str_lists(primary.examples, secondary.examples, limit=10),
        keywords=_merge_str_lists(primary.keywords, secondary.keywords, limit=20),
        source_pages=merged_pages,
        related_concepts=_merge_str_lists(
            primary.related_concepts, secondary.related_concepts, limit=15
        ),
        confidence=merged_confidence,
        source_evidence=_merge_str_lists(
            primary.source_evidence, secondary.source_evidence, limit=10
        ),
    )


def validate_and_deduplicate_concepts(
    candidates: list[ExtractedConceptSchema],
    *,
    pages_text_by_number: dict[int, str],
    valid_page_numbers: Optional[set[int]] = None,
    min_confidence: float = 0.25,
) -> ConceptValidationResult:
    """Validate grounding, pages, quality, and merge duplicate concepts safely."""
    allowed_pages = (
        valid_page_numbers
        if valid_page_numbers is not None
        else set(pages_text_by_number.keys())
    )

    accepted_by_key: dict[str, ExtractedConceptSchema] = {}
    rejected: list[RejectedConceptRecord] = []
    warnings: list[str] = []
    duplicates_merged = 0

    for concept in candidates:
        canonical = normalize_concept_name(concept.name)
        if not canonical or concept.name.strip().lower() in _GENERIC_NAMES:
            rejected.append(
                RejectedConceptRecord(
                    name=concept.name,
                    reason="Low-quality concept: generic or empty concept name.",
                    source_pages=concept.source_pages,
                    raw_data=concept.model_dump(),
                )
            )
            continue

        if len(_TOKEN_RE.findall(concept.definition)) < 3:
            rejected.append(
                RejectedConceptRecord(
                    name=concept.name,
                    reason="Low-quality concept: definition contains insufficient detail.",
                    source_pages=concept.source_pages,
                    raw_data=concept.model_dump(),
                )
            )
            continue

        if concept.confidence < min_confidence:
            rejected.append(
                RejectedConceptRecord(
                    name=concept.name,
                    reason=(
                        f"Low confidence score ({concept.confidence:.2f} < {min_confidence:.2f})."
                    ),
                    source_pages=concept.source_pages,
                    raw_data=concept.model_dump(),
                )
            )
            continue

        # Validate source page references against actual document pages
        invalid_pages = [p for p in concept.source_pages if p not in allowed_pages]
        if invalid_pages:
            rejected.append(
                RejectedConceptRecord(
                    name=concept.name,
                    reason=(
                        f"Invalid source page reference(s) {invalid_pages}; "
                        f"valid document pages are {sorted(allowed_pages)}."
                    ),
                    source_pages=concept.source_pages,
                    raw_data=concept.model_dump(),
                )
            )
            continue

        # Verify cited pages actually contain extractable text
        non_empty_cited = [
            p for p in concept.source_pages if pages_text_by_number.get(p, "").strip()
        ]
        if not non_empty_cited:
            rejected.append(
                RejectedConceptRecord(
                    name=concept.name,
                    reason="Cited source page(s) contain no extractable text.",
                    source_pages=concept.source_pages,
                    raw_data=concept.model_dump(),
                )
            )
            continue

        if not is_evidence_grounded(
            concept.source_evidence,
            non_empty_cited,
            pages_text_by_number,
        ):
            rejected.append(
                RejectedConceptRecord(
                    name=concept.name,
                    reason=(
                        "Supporting evidence could not be grounded in the cited PDF source pages."
                    ),
                    source_pages=concept.source_pages,
                    raw_data=concept.model_dump(),
                )
            )
            continue

        if concept.confidence < 0.55:
            warnings.append(
                f"Concept '{concept.name}' has moderate-low confidence ({concept.confidence:.2f})."
            )

        if canonical in accepted_by_key:
            accepted_by_key[canonical] = merge_duplicate_concepts(
                accepted_by_key[canonical], concept
            )
            duplicates_merged += 1
        else:
            accepted_by_key[canonical] = concept

    return ConceptValidationResult(
        accepted_concepts=list(accepted_by_key.values()),
        rejected_concepts=rejected,
        warnings=warnings,
        duplicates_merged_count=duplicates_merged,
    )
