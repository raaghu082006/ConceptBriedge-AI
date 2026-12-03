"""Automated tests for modules/quiz_schemas.py."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from modules.quiz_schemas import (
    QuizGenerationRequest,
    QuizQuestion,
    QuizSchemaError,
    parse_quiz_batch_response,
)


def _valid_question_dict(**overrides) -> dict:
    base = {
        "question_text": "Why does Binary Search require a sorted array to guarantee correctness?",
        "question_type": "mcq",
        "options": [
            "Because discarding half relies on ordering relative to the middle element",
            "Because arrays must be stored in linked memory",
            "Because binary search sorts elements during comparison",
            "Because unsorted arrays have O(1) lookup time",
        ],
        "correct_answer": "Because discarding half relies on ordering relative to the middle element",
        "explanation": "Binary search eliminates half the search space based on sorted order.",
        "difficulty": "Intermediate",
        "concept_id": 1,
        "concept_name": "Binary Search",
        "source_evidence": ["operates on sorted arrays by halving the search interval"],
        "source_pages": [1],
        "confidence": 0.92,
    }
    base.update(overrides)
    return base


def test_valid_mcq_schema_and_request() -> None:
    q = QuizQuestion(**_valid_question_dict(difficulty="medium", source_pages=[2, 1, 2]))
    assert q.question_type == "mcq"
    assert q.difficulty == "Intermediate"
    assert q.source_pages == [1, 2]
    assert len(q.options) == 4

    req = QuizGenerationRequest(document_id=1, difficulty="mixed", question_count=10)
    assert req.difficulty == "Mixed"
    assert req.question_count == 10


def test_invalid_options_rejected() -> None:
    # Fewer than 4 options
    with pytest.raises(ValidationError):
        QuizQuestion(**_valid_question_dict(options=["A", "B", "C"], correct_answer="A"))

    # Duplicate options
    with pytest.raises(ValidationError):
        QuizQuestion(
            **_valid_question_dict(
                options=["Same", "same", "Option C", "Option D"],
                correct_answer="Same",
            )
        )

    # Empty option
    with pytest.raises(ValidationError):
        QuizQuestion(
            **_valid_question_dict(
                options=["Option A", "   ", "Option C", "Option D"],
                correct_answer="Option A",
            )
        )


def test_multiple_or_unmatched_correct_answer_rejected() -> None:
    with pytest.raises(ValidationError):
        QuizQuestion(**_valid_question_dict(correct_answer="Not among options"))

    with pytest.raises(ValidationError):
        QuizQuestion(**_valid_question_dict(correct_answer="Option A and Option B"))


def test_missing_explanation_and_invalid_fields_rejected() -> None:
    with pytest.raises(ValidationError):
        QuizQuestion(**_valid_question_dict(explanation=""))

    with pytest.raises(ValidationError):
        QuizQuestion(**_valid_question_dict(explanation="short"))

    with pytest.raises(ValidationError):
        QuizQuestion(**_valid_question_dict(concept_id=0))

    with pytest.raises(ValidationError):
        QuizQuestion(**_valid_question_dict(source_evidence=[]))


def test_parse_valid_and_malformed_quiz_json() -> None:
    fenced = """```json
    {
      "questions": [
        {
          "question_text": "Which property enables memoization in Dynamic Programming?",
          "question_type": "mcq",
          "options": [
            "Overlapping subproblems",
            "Random pivoting",
            "Sequential scanning",
            "Stack overflow"
          ],
          "correct_answer": "Overlapping subproblems",
          "explanation": "Memoization caches solutions to recurring overlapping subproblems.",
          "difficulty": "Beginner",
          "concept_id": 2,
          "concept_name": "Dynamic Programming",
          "source_evidence": ["overlapping subproblems via memoization"],
          "source_pages": [2],
          "confidence": 0.9
        }
      ]
    }
    ```"""
    valid, rejected = parse_quiz_batch_response(fenced)
    assert len(valid) == 1
    assert rejected == []

    with pytest.raises(QuizSchemaError, match="Malformed quiz JSON"):
        parse_quiz_batch_response("{bad json")

    with pytest.raises(QuizSchemaError, match="questions"):
        parse_quiz_batch_response('{"items": []}')
