"""Language normalization and Gemini multilingual prompt instructions."""

from __future__ import annotations

from typing import Literal, Optional

LanguageCode = Literal["english", "hindi", "kannada"]

LANGUAGE_META: dict[LanguageCode, dict[str, str]] = {
    "english": {
        "label": "English",
        "speech_locale": "en-IN",
        "instruction": "Respond in clear, natural English.",
    },
    "hindi": {
        "label": "हिन्दी (Hindi)",
        "speech_locale": "hi-IN",
        "instruction": (
            "Respond STRICTLY and COMPLETELY in Hindi (हिन्दी in Devanagari script). "
            "Technical terms may keep short English equivalents in parentheses if helpful, "
            "but all explanations, headings, examples, and guidance MUST be in Hindi. "
            "Do NOT answer only in English."
        ),
    },
    "kannada": {
        "label": "ಕನ್ನಡ (Kannada)",
        "speech_locale": "kn-IN",
        "instruction": (
            "Respond STRICTLY and COMPLETELY in Kannada (ಕನ್ನಡ in Kannada script). "
            "Technical terms may keep short English equivalents in parentheses if helpful, "
            "but all explanations, headings, examples, and guidance MUST be in Kannada. "
            "Do NOT answer only in English."
        ),
    },
}


def resolve_language(
    explicit_lang: Optional[str] = None,
    student_record: Optional[dict] = None,
) -> LanguageCode:
    candidate = (
        str(explicit_lang or "").strip().lower()
        or str((student_record or {}).get("preferred_language") or "").strip().lower()
    )
    if candidate in ("english", "hindi", "kannada"):
        return candidate  # type: ignore[return-value]
    return "english"


def get_language_instruction(lang: LanguageCode) -> str:
    return LANGUAGE_META[lang]["instruction"]
