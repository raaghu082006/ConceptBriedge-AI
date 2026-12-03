"""Contextual AI reading assistant, multilingual UI strings, and smart suggestions.

All outputs are strictly grounded in the uploaded PDF, extracted ConceptInfo
objects, and NetworkX dependency graph—never inventing document facts.
"""

from __future__ import annotations

import re
from typing import Dict, List

import networkx as nx
import pymupdf

from src.concept_engine import STOPWORDS, ConceptInfo
from src.pdf_processor import ExtractedDocument, split_sentences_with_pages
from src.quiz_engine import QuizQuestion, generate_diagnostic_quiz

LOCALIZED_LABELS: Dict[str, Dict[str, str]] = {
    "English": {
        "simplify": "1. Simplify This Concept",
        "important": "2. Important Points",
        "example": "3. Real-World Example",
        "related": "4. Related Concepts",
        "check": "5. Check Your Understanding",
        "mistakes": "6. Common Mistakes",
        "next": "7. Learning Suggestions",
        "doubt": "8. Ask Your Doubt",
        "simplify_intro": "Plain-language breakdown of the selected paragraph:",
        "important_intro": "Key ideas detected in this reading section:",
        "example_found": "Practical usage / example found directly in your PDF:",
        "example_fallback": "Conceptual study cue based on this paragraph (no explicit example sentence appeared in the PDF):",
        "no_doubt_match": "I could not find an answer to that question inside the uploaded PDF. Try asking about one of the extracted concepts below:",
        "doubt_found": "Here is what your uploaded study material says:",
        "sug_simpler": "Would you like a simpler explanation?",
        "sug_example": "Do you want to see an example?",
        "sug_prev": "Would you like to understand the previous concept first?",
        "sug_connected": "This concept is connected to another important topic.",
        "sug_quiz": "Try a quick question to test your understanding.",
        "sug_revise": "Would you like to revise this topic?",
    },
    "Kannada": {
        "simplify": "1. ಈ ಪರಿಕಲ್ಪನೆಯನ್ನು ಸರಳಗೊಳಿಸಿ (Simplify This Concept)",
        "important": "2. ಪ್ರಮುಖ ಅಂಶಗಳು (Important Points)",
        "example": "3. ನೈಜ-ಪ್ರಪಂಚದ ಉದಾಹರಣೆ (Real-World Example)",
        "related": "4. ಸಂಬಂಧಿತ ಪರಿಕಲ್ಪನೆಗಳು (Related Concepts)",
        "check": "5. ನಿಮ್ಮ ತಿಳುವಳಿಕೆಯನ್ನು ಪರೀಕ್ಷಿಸಿ (Check Understanding)",
        "mistakes": "6. ಸಾಮಾನ್ಯ ತಪ್ಪುಗಳು (Common Mistakes)",
        "next": "7. ಕಲಿಕೆಯ ಸಲಹೆಗಳು (Learning Suggestions)",
        "doubt": "8. ನಿಮ್ಮ ಸಂದೇಹವನ್ನು ಕೇಳಿ (Ask Your Doubt)",
        "simplify_intro": "ಆಯ್ಕೆಮಾಡಿದ ಪ್ಯಾರಾಗ್ರಾಫ್‌ನ ಸರಳ ಸಾರಾಂಶ:",
        "important_intro": "ಈ ವಿಭಾಗದಲ್ಲಿ ಗುರುತಿಸಲಾದ ಪ್ರಮುಖ ಅಂಶಗಳು:",
        "example_found": "ನಿಮ್ಮ PDF ನಲ್ಲಿ ನೇರವಾಗಿ ಕಂಡುಬಂದ ಉದಾಹರಣೆ:",
        "example_fallback": "ಈ ಪ್ಯಾರಾಗ್ರಾಫ್ ಆಧಾರಿತ ಅಧ್ಯಯನ ಸುಳಿವು (PDF ನಲ್ಲಿ ನೇರ ಉದಾಹರಣೆ ವಾಕ್ಯ ಕಂಡುಬಂದಿಲ್ಲ):",
        "no_doubt_match": "ಅಪ್‌ಲೋಡ್ ಮಾಡಿದ PDF ನಲ್ಲಿ ಈ ಪ್ರಶ್ನೆಗೆ ಉತ್ತರ ಕಂಡುಬಂದಿಲ್ಲ. ಕೆಳಗಿನ ಪರಿಕಲ್ಪನೆಗಳ ಕುರಿತು ಕೇಳಿ:",
        "doubt_found": "ನಿಮ್ಮ ಅಧ್ಯಯನ ಸಾಮಗ್ರಿಯಲ್ಲಿ ಈ ಮಾಹಿತಿ ಲಭ್ಯವಿದೆ:",
        "sug_simpler": "ಇನ್ನಷ್ಟು ಸರಳ ವಿವರಣೆ ಬೇಕೇ?",
        "sug_example": "ಉದಾಹರಣೆಯನ್ನು ನೋಡಲು ಬಯಸುತ್ತೀರಾ?",
        "sug_prev": "ಮೊದಲು ಹಿಂದಿನ ಮೂಲ ಪರಿಕಲ್ಪನೆಯನ್ನು ಅರ್ಥಮಾಡಿಕೊಳ್ಳಲು ಬಯಸುತ್ತೀರಾ?",
        "sug_connected": "ಈ ಪರಿಕಲ್ಪನೆಯು ಮತ್ತೊಂದು ಪ್ರಮುಖ ವಿಷಯಕ್ಕೆ ಸಂಪರ್ಕ ಹೊಂದಿದೆ.",
        "sug_quiz": "ನಿಮ್ಮ ತಿಳುವಳಿಕೆಯನ್ನು ಪರೀಕ್ಷಿಸಲು ತ್ವರಿತ ಪ್ರಶ್ನೆಯನ್ನು ಪ್ರಯತ್ನಿಸಿ.",
        "sug_revise": "ಈ ವಿಷಯವನ್ನು ಪುನರಾವರ್ತಿಸಲು ಬಯಸುತ್ತೀರಾ?",
    },
    "Hindi": {
        "simplify": "1. इस अवधारणा को सरल बनाएं (Simplify This Concept)",
        "important": "2. महत्वपूर्ण बिंदु (Important Points)",
        "example": "3. वास्तविक उदाहरण (Real-World Example)",
        "related": "4. संबंधित अवधारणाएँ (Related Concepts)",
        "check": "5. अपनी समझ जांचें (Check Your Understanding)",
        "mistakes": "6. सामान्य गलतियाँ (Common Mistakes)",
        "next": "7. सीखने के सुझाव (Learning Suggestions)",
        "doubt": "8. अपना संदेह पूछें (Ask Your Doubt)",
        "simplify_intro": "चयनित अनुच्छेद का सरल विद्यार्थी-अनुकूल विवरण:",
        "important_intro": "इस पठन भाग में पहचाने गए मुख्य बिंदु:",
        "example_found": "आपके PDF में सीधे मिला व्यावहारिक उदाहरण:",
        "example_fallback": "इस अनुच्छेद पर आधारित अध्ययन संकेत (PDF में सीधा उदाहरण वाक्य नहीं मिला):",
        "no_doubt_match": "अपलोड किए गए PDF में इस प्रश्न का उत्तर नहीं मिला। कृपया नीचे दी गई अवधारणाओं में से किसी के बारे में पूछें:",
        "doubt_found": "आपकी अध्ययन सामग्री में यह जानकारी मिली है:",
        "sug_simpler": "क्या आप और सरल व्याख्या चाहेंगे?",
        "sug_example": "क्या आप एक उदाहरण देखना चाहते हैं?",
        "sug_prev": "क्या आप पहले पिछली मूल अवधारणा को समझना चाहेंगे?",
        "sug_connected": "यह अवधारणा एक अन्य महत्वपूर्ण विषय से जुड़ी हुई है।",
        "sug_quiz": "अपनी समझ जांचने के लिए एक त्वरित प्रश्न हल करें।",
        "sug_revise": "क्या आप इस विषय का पुनरावलोकन करना चाहेंगे?",
    },
}


def get_page_paragraphs(page_text: str) -> List[str]:
    """Split a PDF page's text into clean, readable study paragraphs."""
    if not page_text.strip():
        return []

    blocks = [
        re.sub(r"\s+", " ", blk).strip()
        for blk in re.split(r"\n\s*\n", page_text)
        if blk.strip()
    ]
    paragraphs = [b for b in blocks if len(b.split()) >= 6]
    if paragraphs:
        return paragraphs

    # Fallback: group sentences into 2-sentence paragraphs
    normalized = re.sub(r"\s+", " ", page_text).strip()
    sents = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", normalized)
    grouped: List[str] = []
    for i in range(0, len(sents), 2):
        chunk = " ".join(sents[i : i + 2]).strip()
        if chunk:
            grouped.append(chunk)
    return grouped or [normalized]


def search_document_pages(doc: ExtractedDocument, query: str) -> List[dict]:
    """Search across all PDF pages and return matching page numbers and snippets."""
    q = query.strip()
    if not q:
        return []
    pattern = re.compile(re.escape(q), re.IGNORECASE)
    hits: List[dict] = []

    for page in doc.pages:
        matches = list(pattern.finditer(page.text))
        if not matches:
            continue
        first_idx = matches[0].start()
        start = max(0, first_idx - 70)
        end = min(len(page.text), first_idx + len(q) + 110)
        snippet = re.sub(r"\s+", " ", page.text[start:end]).strip()
        hits.append(
            {
                "page": page.page_number,
                "count": len(matches),
                "snippet": snippet,
            }
        )
    return hits


def render_pdf_page_image(
    file_bytes: bytes | None,
    page_number: int,
    zoom: float = 1.4,
) -> bytes | None:
    """Render a real PDF page to PNG bytes at the chosen zoom level."""
    if not file_bytes:
        return None
    try:
        pdf_doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    except Exception:
        return None

    try:
        if page_number < 1 or page_number > len(pdf_doc):
            return None
        page = pdf_doc[page_number - 1]
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        return pix.tobytes("png")
    finally:
        pdf_doc.close()


def _concepts_in_text(text: str, concepts: List[ConceptInfo]) -> List[ConceptInfo]:
    matched = [
        c
        for c in concepts
        if re.search(rf"\b{re.escape(c.canonical)}\b", text, re.IGNORECASE)
    ]
    return matched


def analyze_reading_paragraph(
    doc: ExtractedDocument,
    page_number: int,
    paragraph_text: str,
    concepts: List[ConceptInfo],
    graph: nx.DiGraph,
    language: str = "English",
) -> dict:
    """Build all contextual assistant sections strictly from the PDF & paragraph."""
    labels = LOCALIZED_LABELS.get(language, LOCALIZED_LABELS["English"])
    page_obj = doc.pages[page_number - 1]
    para_concepts = _concepts_in_text(paragraph_text, concepts)
    page_concepts = _concepts_in_text(page_obj.text, concepts)
    active_concepts = para_concepts or page_concepts or concepts[:3]

    # 1. Simplify This Concept
    para_sents = [
        s.strip()
        for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", paragraph_text)
        if s.strip()
    ]
    simplified_bullets = para_sents[:3] if para_sents else [paragraph_text]
    concept_defs = [
        f"**{c.name}** (Page {c.definition_page}): {c.definition_sentence}"
        for c in active_concepts[:2]
    ]

    # 2. Important Points
    page_sents = split_sentences_with_pages([page_obj])
    scored_pts = []
    for s in page_sents:
        hits = sum(
            1
            for c in active_concepts
            if re.search(rf"\b{re.escape(c.canonical)}\b", s["text"], re.IGNORECASE)
        )
        hint_bonus = 1 if any(k in s["text"].lower() for k in ("is ", "are ", "means", "helps", "prevents", "used")) else 0
        scored_pts.append((hits * 2 + hint_bonus, s["text"]))
    scored_pts.sort(key=lambda item: item[0], reverse=True)
    important_points = [txt for _, txt in scored_pts[:3]] or simplified_bullets[:2]

    # 3. Real-World Example (from PDF evidence first, never fabricated as PDF quote)
    example_hints = ("for example", "such as", "e.g.", "for instance", "used to", "applied", "real-world", "prevents")
    pdf_examples: List[str] = []
    for c in active_concepts:
        for ev in c.evidence_sentences:
            if any(h in ev["text"].lower() for h in example_hints):
                pdf_examples.append(f"[Page {ev['page']}] {ev['text']}")
                break
        if len(pdf_examples) >= 2:
            break

    # 4. Related Concepts from NetworkX graph
    related_items: List[dict] = []
    seen_rel = set()
    by_name = {c.name: c for c in concepts}
    for c in active_concepts[:2]:
        if graph and c.name in graph:
            for pre in graph.predecessors(c.name):
                if pre not in seen_rel and pre in by_name:
                    seen_rel.add(pre)
                    related_items.append(
                        {
                            "name": pre,
                            "relation": f"Prerequisite for {c.name}",
                            "page": by_name[pre].first_page,
                        }
                    )
            for suc in graph.successors(c.name):
                if suc not in seen_rel and suc in by_name:
                    seen_rel.add(suc)
                    related_items.append(
                        {
                            "name": suc,
                            "relation": f"Builds on {c.name}",
                            "page": by_name[suc].first_page,
                        }
                    )
    for c in page_concepts:
        if c.name not in seen_rel and c not in active_concepts[:1]:
            seen_rel.add(c.name)
            related_items.append(
                {
                    "name": c.name,
                    "relation": f"Also discussed on Page {page_number}",
                    "page": c.first_page,
                }
            )

    # 5. Check Your Understanding (2-3 questions scoped to active concepts)
    focus_names = [c.name for c in active_concepts]
    check_questions: List[QuizQuestion] = generate_diagnostic_quiz(
        concepts,
        num_questions=3,
        seed=page_number + len(paragraph_text),
        focus_concepts=focus_names,
    )

    # 6. Common Mistakes grounded in concept links
    common_mistakes: List[str] = []
    for c in active_concepts[:2]:
        prereqs = list(graph.predecessors(c.name)) if graph and c.name in graph else []
        if prereqs:
            common_mistakes.append(
                f"Skipping **{prereqs[0]}** (Page {by_name[prereqs[0]].first_page}) before studying "
                f"**{c.name}** — make sure you know how {prereqs[0]} sets up {c.name}."
            )
        siblings = [r["name"] for r in related_items if r["name"] != c.name]
        if siblings:
            common_mistakes.append(
                f"Confusing **{c.name}** with **{siblings[0]}** — check Page {c.definition_page} "
                f"for the exact definition of {c.name}."
            )
    if not common_mistakes and active_concepts:
        c0 = active_concepts[0]
        common_mistakes.append(
            f"Memorizing the name **{c0.name}** without connecting it to its role on Page {c0.definition_page}."
        )

    # 7. Learning Suggestions
    suggestions_next: List[str] = []
    if page_number < doc.page_count:
        suggestions_next.append(
            f"Continue to **Page {page_number + 1}** to see how these concepts develop next."
        )
    for rel in related_items[:2]:
        if rel["page"] != page_number:
            suggestions_next.append(
                f"Jump to **Page {rel['page']}** to review **{rel['name']}** ({rel['relation']})."
            )
    if not suggestions_next and active_concepts:
        suggestions_next.append(
            f"Run the **Diagnostic Quiz** on **{active_concepts[0].name}** to confirm mastery."
        )

    return {
        "labels": labels,
        "active_concepts": active_concepts,
        "simplified_bullets": simplified_bullets,
        "concept_defs": concept_defs,
        "important_points": important_points,
        "pdf_examples": pdf_examples,
        "related_items": related_items[:4],
        "check_questions": check_questions[:3],
        "common_mistakes": common_mistakes[:3],
        "learning_suggestions": suggestions_next[:3],
    }


def answer_student_doubt(
    doc: ExtractedDocument,
    question: str,
    concepts: List[ConceptInfo],
    language: str = "English",
) -> dict:
    """Answer a student's question strictly using matching sentences from the PDF."""
    labels = LOCALIZED_LABELS.get(language, LOCALIZED_LABELS["English"])
    tokens = [
        t
        for t in re.findall(r"[a-zA-Z0-9-]+", question.lower())
        if len(t) >= 3 and t not in STOPWORDS
    ]
    if not tokens:
        return {
            "found": False,
            "message": labels["no_doubt_match"],
            "matches": [],
            "suggested_concepts": [c.name for c in concepts[:5]],
        }

    sentences = split_sentences_with_pages(doc.pages)
    scored: List[tuple] = []
    for sent in sentences:
        low = sent["text"].lower()
        overlap = sum(1 for tok in set(tokens) if re.search(rf"\b{re.escape(tok)}\b", low))
        if overlap == 0:
            continue
        concept_boost = sum(
            1
            for c in concepts
            if c.canonical in " ".join(tokens) and c.canonical in low
        )
        scored.append((overlap * 2 + concept_boost * 2, sent["page"], sent["text"]))

    scored.sort(key=lambda item: item[0], reverse=True)
    if not scored:
        return {
            "found": False,
            "message": labels["no_doubt_match"],
            "matches": [],
            "suggested_concepts": [c.name for c in concepts[:5]],
        }

    top_matches = [
        {"page": page, "text": text, "score": score}
        for score, page, text in scored[:3]
    ]
    return {
        "found": True,
        "message": labels["doubt_found"],
        "matches": top_matches,
        "suggested_concepts": [c.name for c in concepts[:5]],
    }


def generate_smart_suggestions(
    page_number: int,
    paragraph_text: str,
    concepts: List[ConceptInfo],
    graph: nx.DiGraph,
    mastery_map: Dict[str, float],
    dismissed_ids: set[str],
    threshold: float = 70.0,
    language: str = "English",
) -> List[dict]:
    """Generate contextual, dismissible smart reading suggestions."""
    labels = LOCALIZED_LABELS.get(language, LOCALIZED_LABELS["English"])
    para_concepts = _concepts_in_text(paragraph_text, concepts)
    active = para_concepts[0] if para_concepts else (concepts[0] if concepts else None)
    if active is None:
        return []

    by_name = {c.name: c for c in concepts}
    suggestions: List[dict] = []

    if len(paragraph_text.split()) >= 22:
        suggestions.append(
            {
                "id": f"simpler_p{page_number}_{active.name}",
                "text": labels["sug_simpler"],
                "detail": f"Focus concept: {active.name} (Page {page_number})",
                "action_type": "focus_tab",
                "target": "simplify",
                "btn_label": "Simplify Now",
            }
        )

    suggestions.append(
        {
            "id": f"example_p{page_number}_{active.name}",
            "text": labels["sug_example"],
            "detail": f"Check practical usage of {active.name} in your document",
            "action_type": "focus_tab",
            "target": "example",
            "btn_label": "See Example",
        }
    )

    if graph and active.name in graph:
        prereqs = [p for p in graph.predecessors(active.name) if p in by_name]
        if prereqs:
            prev_c = by_name[prereqs[0]]
            suggestions.append(
                {
                    "id": f"prev_{active.name}_{prev_c.name}",
                    "text": labels["sug_prev"],
                    "detail": f"Prerequisite: {prev_c.name} (introduced on Page {prev_c.first_page})",
                    "action_type": "jump_page",
                    "target": prev_c.first_page,
                    "btn_label": f"Go to Page {prev_c.first_page}",
                }
            )
        succs = [s for s in graph.successors(active.name) if s in by_name]
        if succs:
            next_c = by_name[succs[0]]
            suggestions.append(
                {
                    "id": f"conn_{active.name}_{next_c.name}",
                    "text": labels["sug_connected"],
                    "detail": f"{active.name} connects to {next_c.name} (Page {next_c.first_page})",
                    "action_type": "focus_tab",
                    "target": "related",
                    "btn_label": "View Connection",
                }
            )

    if active.name in mastery_map and mastery_map[active.name] < threshold:
        suggestions.append(
            {
                "id": f"revise_{active.name}",
                "text": labels["sug_revise"],
                "detail": f"Your quiz score on {active.name} is {mastery_map[active.name]:.0f}% (below {threshold:.0f}%)",
                "action_type": "nav",
                "target": "Learning Recovery Plan",
                "btn_label": "Open Recovery Plan",
            }
        )
    else:
        suggestions.append(
            {
                "id": f"quiz_p{page_number}_{active.name}",
                "text": labels["sug_quiz"],
                "detail": f"2-3 quick checks grounded in Page {page_number}",
                "action_type": "focus_tab",
                "target": "check",
                "btn_label": "Quick Check",
            }
        )

    return [s for s in suggestions if s["id"] not in dismissed_ids][:4]
