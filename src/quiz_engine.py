"""Real diagnostic quiz generator and grader powered by uploaded PDF content."""

from __future__ import annotations

import random
import re
from dataclasses import dataclass
from typing import Dict, List

from src.concept_engine import ConceptInfo


@dataclass
class QuizQuestion:
    """A single diagnostic question grounded in an extracted PDF sentence."""

    qid: int
    concept_name: str
    prompt: str
    options: List[str]
    correct_answer: str
    explanation: str
    source_page: int


def _mask_concept_in_sentence(sentence: str, canonical: str) -> str | None:
    """Replace the target concept in a sentence with a clean blank."""
    pattern = re.compile(rf"\b{re.escape(canonical)}\b", re.IGNORECASE)
    if not pattern.search(sentence):
        return None
    masked = pattern.sub("________", sentence, count=1)
    if "________" not in masked:
        return None
    return masked


def generate_diagnostic_quiz(
    concepts: List[ConceptInfo],
    num_questions: int = 6,
    seed: int = 42,
    focus_concepts: List[str] | None = None,
) -> List[QuizQuestion]:
    """Generate real fill-in-the-blank questions from PDF sentences and concepts."""
    if len(concepts) < 2:
        return []

    rng = random.Random(seed)
    pool = (
        [c for c in concepts if c.name in set(focus_concepts)]
        if focus_concepts
        else list(concepts)
    )
    if not pool:
        pool = list(concepts)

    all_names = [c.name for c in concepts]
    questions: List[QuizQuestion] = []
    used_sentences: set[str] = set()

    for concept in pool:
        if len(questions) >= num_questions:
            break

        chosen_prompt = None
        chosen_sentence = None
        chosen_page = concept.definition_page

        for ev in concept.evidence_sentences:
            sent_text = ev["text"]
            if sent_text in used_sentences:
                continue
            if len(sent_text.split()) < 7:
                continue
            masked = _mask_concept_in_sentence(sent_text, concept.canonical)
            if masked:
                chosen_prompt = masked
                chosen_sentence = sent_text
                chosen_page = ev["page"]
                break

        if not chosen_prompt or not chosen_sentence:
            continue

        used_sentences.add(chosen_sentence)
        distractors = [
            name
            for name in all_names
            if name.lower() != concept.name.lower()
            and concept.canonical not in name.lower()
            and name.lower() not in concept.canonical
        ]
        if len(distractors) < 3:
            distractors = [n for n in all_names if n.lower() != concept.name.lower()]

        chosen_distractors = rng.sample(distractors, k=min(3, len(distractors)))
        options = [concept.name] + chosen_distractors
        rng.shuffle(options)

        questions.append(
            QuizQuestion(
                qid=len(questions) + 1,
                concept_name=concept.name,
                prompt=chosen_prompt,
                options=options,
                correct_answer=concept.name,
                explanation=chosen_sentence,
                source_page=chosen_page,
            )
        )

    return questions


def grade_quiz(
    questions: List[QuizQuestion],
    user_answers: Dict[int, str],
) -> dict:
    """Evaluate user answers and return real accuracy + per-concept mastery."""
    if not questions:
        return {
            "total": 0,
            "correct": 0,
            "accuracy": 0.0,
            "concept_scores": {},
            "details": [],
        }

    concept_totals: Dict[str, List[int]] = {}
    details: List[dict] = []
    correct_count = 0

    for q in questions:
        selected = user_answers.get(q.qid, "")
        is_correct = selected == q.correct_answer
        if is_correct:
            correct_count += 1

        concept_totals.setdefault(q.concept_name, []).append(100 if is_correct else 0)
        details.append(
            {
                "qid": q.qid,
                "concept": q.concept_name,
                "selected": selected or "No answer",
                "correct_answer": q.correct_answer,
                "is_correct": is_correct,
                "explanation": q.explanation,
                "source_page": q.source_page,
            }
        )

    concept_scores = {
        name: round(sum(vals) / len(vals), 1) for name, vals in concept_totals.items()
    }
    accuracy = round((correct_count / len(questions)) * 100.0, 1)

    return {
        "total": len(questions),
        "correct": correct_count,
        "accuracy": accuracy,
        "concept_scores": concept_scores,
        "details": details,
    }
