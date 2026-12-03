"""Automated tests for modules/concept_validator.py."""

from __future__ import annotations

from modules.concept_schemas import ExtractedConceptSchema
from modules.concept_validator import validate_and_deduplicate_concepts


def _make_concept(
    name: str,
    *,
    pages: list[int],
    evidence: list[str],
    confidence: float = 0.85,
    explanation: str = "Detailed explanation grounded in the source text.",
) -> ExtractedConceptSchema:
    return ExtractedConceptSchema(
        name=name,
        definition="Clear definition derived directly from the study material.",
        explanation=explanation,
        difficulty="Intermediate",
        key_points=["Point A"],
        examples=["Example A"],
        keywords=["algorithm", "complexity"],
        source_pages=pages,
        related_concepts=["Sorting"],
        confidence=confidence,
        source_evidence=evidence,
    )


def test_deduplication_merges_same_concept_and_preserves_distinct_ones() -> None:
    pages_text = {
        1: "Binary Search works on sorted arrays in O(log n) time.",
        2: "Binary Search halves the search range. Linear Search scans sequentially in O(n) time.",
    }
    c1 = _make_concept(
        "Binary Search",
        pages=[1],
        evidence=["Binary Search works on sorted arrays"],
        confidence=0.82,
        explanation="Short explanation of binary search.",
    )
    c2 = _make_concept(
        "binary search",
        pages=[2],
        evidence=["Binary Search halves the search range"],
        confidence=0.94,
        explanation="Richer explanation detailing how binary search halves the search range.",
    )
    c3 = _make_concept(
        "Linear Search",
        pages=[2],
        evidence=["Linear Search scans sequentially in O(n) time"],
        confidence=0.90,
    )

    result = validate_and_deduplicate_concepts(
        [c1, c2, c3],
        pages_text_by_number=pages_text,
        valid_page_numbers={1, 2},
    )

    assert len(result.accepted_concepts) == 2
    assert result.duplicates_merged_count == 1
    assert result.rejected_concepts == []

    by_name = {c.name.lower(): c for c in result.accepted_concepts}
    assert by_name["binary search"].source_pages == [1, 2]
    assert len(by_name["binary search"].source_evidence) == 2
    assert "linear search" in by_name


def test_invalid_page_references_and_ungrounded_evidence_rejected() -> None:
    pages_text = {
        1: "TCP uses a three-way handshake with SYN, SYN-ACK, and ACK packets.",
        2: "",
    }

    bad_page = _make_concept(
        "TCP Handshake",
        pages=[99],
        evidence=["TCP uses a three-way handshake"],
    )
    empty_page = _make_concept(
        "Blank Page Concept",
        pages=[2],
        evidence=["TCP uses a three-way handshake"],
    )
    hallucinated = _make_concept(
        "Quantum Entanglement",
        pages=[1],
        evidence=["Subatomic qubits synchronize instantly across galaxies"],
    )
    low_conf = _make_concept(
        "TCP Three-Way Handshake",
        pages=[1],
        evidence=["SYN, SYN-ACK, and ACK packets"],
        confidence=0.1,
    )
    generic_name = _make_concept(
        "Introduction",
        pages=[1],
        evidence=["TCP uses a three-way handshake"],
    )

    result = validate_and_deduplicate_concepts(
        [bad_page, empty_page, hallucinated, low_conf, generic_name],
        pages_text_by_number=pages_text,
        valid_page_numbers={1, 2},
    )

    assert result.accepted_concepts == []
    assert len(result.rejected_concepts) == 5
    reasons = [r.reason for r in result.rejected_concepts]
    assert any("Invalid source page" in r for r in reasons)
    assert any("no extractable text" in r for r in reasons)
    assert any("grounded" in r for r in reasons)
    assert any("confidence" in r for r in reasons)
    assert any("generic" in r for r in reasons)
