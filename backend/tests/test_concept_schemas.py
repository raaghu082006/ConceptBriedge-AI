"""Automated tests for modules/concept_schemas.py."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from modules.concept_schemas import (
    ConceptExtractionBatchResponse,
    ConceptSchemaError,
    ExtractedConceptSchema,
    parse_concept_batch_response,
)


def test_valid_concept_schema_normalization() -> None:
    concept = ExtractedConceptSchema(
        name="  Binary Search  ",
        definition="An efficient search algorithm on sorted arrays.",
        explanation="Binary search halves the remaining search interval on every comparison.",
        difficulty="easy",
        key_points=["Requires sorted input", "O(log n) worst case"],
        examples=["Searching a sorted list of IDs"],
        keywords=["search", "divide and conquer"],
        source_pages=[3, 1, 3],
        related_concepts=["Linear Search"],
        confidence=0.923456,
        source_evidence=["divides a sorted array in half at each step"],
    )
    assert concept.name == "Binary Search"
    assert concept.difficulty == "Beginner"
    assert concept.source_pages == [1, 3]
    assert concept.confidence == 0.9235


def test_invalid_difficulty_confidence_and_pages_rejected() -> None:
    base = {
        "name": "Recursion",
        "definition": "A function calling itself directly or indirectly.",
        "explanation": "Recursion breaks problems into smaller base and recursive cases.",
        "source_pages": [1],
        "confidence": 0.8,
        "source_evidence": ["A function calling itself"],
    }

    with pytest.raises(ValidationError):
        ExtractedConceptSchema(**{**base, "difficulty": "Impossible"})

    with pytest.raises(ValidationError):
        ExtractedConceptSchema(**{**base, "confidence": 1.5})

    with pytest.raises(ValidationError):
        ExtractedConceptSchema(**{**base, "source_pages": [0]})

    with pytest.raises(ValidationError):
        ExtractedConceptSchema(**{**base, "source_evidence": []})


def test_parse_valid_and_malformed_json_responses() -> None:
    fenced = """```json
    {
      "concepts": [
        {
          "name": "Dynamic Programming",
          "definition": "Optimization technique reusing solutions to overlapping subproblems.",
          "explanation": "Stores subproblem results via memoization or bottom-up tabulation.",
          "difficulty": "Advanced",
          "source_pages": [2],
          "confidence": 0.88,
          "source_evidence": ["overlapping subproblems via memoization"]
        }
      ]
    }
    ```"""
    valid_items, rejected = parse_concept_batch_response(fenced)
    assert len(valid_items) == 1
    assert rejected == []
    assert valid_items[0].name == "Dynamic Programming"

    batch_model = ConceptExtractionBatchResponse(concepts=valid_items)
    assert len(batch_model.concepts) == 1

    with pytest.raises(ConceptSchemaError, match="Malformed JSON"):
        parse_concept_batch_response("{not valid json")

    with pytest.raises(ConceptSchemaError, match="concepts"):
        parse_concept_batch_response('{"unexpected": 123}')


def test_partial_batch_schema_rejection_preserved() -> None:
    payload = """{
      "concepts": [
        {
          "name": "Valid Concept",
          "definition": "A clearly defined topic from the lecture notes.",
          "explanation": "Detailed explanation of the valid topic grounded in page 1.",
          "difficulty": "Intermediate",
          "source_pages": [1],
          "confidence": 0.85,
          "source_evidence": ["clearly defined topic"]
        },
        {
          "name": "Bad Concept",
          "definition": "short",
          "explanation": "Too short.",
          "source_pages": [],
          "confidence": 2.0,
          "source_evidence": []
        }
      ]
    }"""
    valid_items, rejected = parse_concept_batch_response(payload)
    assert len(valid_items) == 1
    assert len(rejected) == 1
    assert rejected[0].name == "Bad Concept"
    assert "Schema validation failed" in rejected[0].reason
