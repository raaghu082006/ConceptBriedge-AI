"""Server-side multilingual Text-to-Speech (Google Cloud TTS & configurable providers)."""

from __future__ import annotations

import base64
import hashlib
from pathlib import Path
from typing import Any, Literal, Optional

import httpx

from config.settings import Settings, get_settings
from utils.logger import log_event

LanguageKey = Literal["english", "hindi", "kannada"]

LANGUAGE_ALIASES: dict[str, tuple[LanguageKey, str]] = {
    "english": ("english", "en-IN"),
    "en": ("english", "en-IN"),
    "en-in": ("english", "en-IN"),
    "hindi": ("hindi", "hi-IN"),
    "hi": ("hindi", "hi-IN"),
    "hi-in": ("hindi", "hi-IN"),
    "kannada": ("kannada", "kn-IN"),
    "kn": ("kannada", "kn-IN"),
    "kn-in": ("kannada", "kn-IN"),
}

SUPPORTED_VOICE_CATALOG: dict[str, list[str]] = {
    "en-IN": [
        "en-IN-Standard-A",
        "en-IN-Standard-B",
        "en-IN-Standard-C",
        "en-IN-Standard-D",
        "en-IN-Wavenet-A",
        "en-IN-Wavenet-B",
        "en-IN-Wavenet-C",
        "en-IN-Wavenet-D",
    ],
    "hi-IN": [
        "hi-IN-Standard-A",
        "hi-IN-Standard-B",
        "hi-IN-Standard-C",
        "hi-IN-Standard-D",
        "hi-IN-Wavenet-A",
        "hi-IN-Wavenet-B",
        "hi-IN-Wavenet-C",
        "hi-IN-Wavenet-D",
    ],
    "kn-IN": [
        "kn-IN-Standard-A",
        "kn-IN-Standard-B",
        "kn-IN-Standard-C",
        "kn-IN-Standard-D",
        "kn-IN-Wavenet-A",
        "kn-IN-Wavenet-B",
        "kn-IN-Wavenet-C",
        "kn-IN-Wavenet-D",
    ],
}


class TTSError(Exception):
    """Base error for speech synthesis failures."""


class TTSValidationError(TTSError):
    """Raised when language, voice, or input text is invalid."""


class TTSNotConfiguredError(TTSError):
    """Raised when server-side TTS credentials are missing or invalid."""


class TTSQuotaError(TTSError):
    """Raised when external TTS quota or rate limit is reached."""


class TTSProviderError(TTSError):
    """Raised when external TTS synthesis request fails."""


def normalize_tts_language(raw_language: str) -> tuple[LanguageKey, str]:
    key = str(raw_language or "").strip().lower()
    if key not in LANGUAGE_ALIASES:
        raise TTSValidationError(
            f"Unsupported TTS language '{raw_language}'. Supported values: en-IN, hi-IN, kn-IN."
        )
    return LANGUAGE_ALIASES[key]


def resolve_voice_for_language(
    bcp47: str,
    requested_voice: Optional[str],
    cfg: Settings,
) -> str:
    defaults = {
        "en-IN": cfg.tts_voice_en_in or "en-IN-Standard-A",
        "hi-IN": cfg.tts_voice_hi_in or "hi-IN-Standard-A",
        "kn-IN": cfg.tts_voice_kn_in or "kn-IN-Standard-A",
    }
    chosen = (requested_voice or "").strip() or defaults[bcp47]
    allowed = SUPPORTED_VOICE_CATALOG.get(bcp47, [])
    if not chosen.lower().startswith(bcp47.lower()):
        raise TTSValidationError(
            f"Voice '{chosen}' does not belong to locale {bcp47}."
        )
    if allowed and chosen not in allowed and not chosen.startswith(f"{bcp47}-"):
        raise TTSValidationError(f"Unsupported voice '{chosen}' for {bcp47}.")
    return chosen


def _google_tts_configuration_issue(cfg: Settings) -> Optional[str]:
    if cfg.tts_provider == "none":
        return (
            "TTS_PROVIDER is set to 'none'. Set TTS_PROVIDER=google_cloud and configure "
            "GOOGLE_APPLICATION_CREDENTIALS (or TTS_API_KEY) in backend/.env."
        )
    if cfg.tts_provider == "google_cloud":
        creds_path = cfg.google_application_credentials
        if creds_path is not None and not creds_path.is_file() and not cfg.tts_api_key:
            return (
                "GOOGLE_APPLICATION_CREDENTIALS file was not found on disk. "
                "Provide a valid service account JSON path or set TTS_API_KEY in backend/.env."
            )
        if not cfg.is_tts_configured:
            return (
                "Google Cloud Text-to-Speech credentials are missing. "
                "Set GOOGLE_APPLICATION_CREDENTIALS to your service-account JSON file (or TTS_API_KEY) in backend/.env."
            )
        return None
    if cfg.tts_provider == "custom_http" and not cfg.tts_custom_endpoint:
        return "TTS_CUSTOM_ENDPOINT is required when TTS_PROVIDER=custom_http."
    return None


def get_tts_capabilities(settings: Optional[Settings] = None) -> dict[str, Any]:
    """Return non-sensitive runtime TTS provider status and language voice mapping."""
    cfg = settings or get_settings()
    issue = _google_tts_configuration_issue(cfg)
    configured = cfg.is_tts_configured and issue is None
    voices = {
        "en-IN": cfg.tts_voice_en_in or "en-IN-Standard-A",
        "hi-IN": cfg.tts_voice_hi_in or "hi-IN-Standard-A",
        "kn-IN": cfg.tts_voice_kn_in or "kn-IN-Standard-A",
    }
    if configured:
        msg = (
            f"Server TTS ready ({cfg.tts_provider}) for en-IN ({voices['en-IN']}), "
            f"hi-IN ({voices['hi-IN']}), and kn-IN ({voices['kn-IN']})."
        )
    else:
        msg = issue or "Multilingual server TTS provider is not configured."

    return {
        "provider": cfg.tts_provider,
        "configured": configured,
        "defaultLanguage": cfg.tts_default_language,
        "supportedLanguages": ["en-IN", "hi-IN", "kn-IN"],
        "voices": voices,
        "voiceCatalog": SUPPORTED_VOICE_CATALOG,
        "reason": issue,
        "message": msg,
    }


def _split_utf8_chunks(text: str, max_bytes: int = 3600) -> list[str]:
    """Split text cleanly along sentence/word boundaries keeping every chunk under Google's 5KB UTF-8 cap."""
    encoded_full = text.encode("utf-8")
    if len(encoded_full) <= max_bytes:
        return [text]

    import re

    sentences = re.split(r"(?<=[.!?।॥])\s+", text)
    chunks: list[str] = []
    current = ""
    for sent in sentences:
        piece = sent.strip()
        if not piece:
            continue
        candidate = f"{current} {piece}".strip() if current else piece
        if len(candidate.encode("utf-8")) <= max_bytes:
            current = candidate
        else:
            if current:
                chunks.append(current)
                current = ""
            if len(piece.encode("utf-8")) <= max_bytes:
                current = piece
            else:
                words = piece.split()
                buf = ""
                for w in words:
                    cand_w = f"{buf} {w}".strip() if buf else w
                    if len(cand_w.encode("utf-8")) <= max_bytes:
                        buf = cand_w
                    else:
                        if buf:
                            chunks.append(buf)
                        buf = w
                if buf:
                    current = buf
    if current:
        chunks.append(current)
    return chunks or [text[:1000]]


def _synthesize_chunk_with_google_sdk(
    chunk_text: str,
    bcp47: str,
    voice_name: str,
    cfg: Settings,
) -> bytes:
    """Synthesize a single chunk using official google-cloud-texttospeech SDK."""
    from google.api_core import exceptions as g_exc
    from google.cloud import texttospeech
    from google.oauth2 import service_account

    try:
        if cfg.google_application_credentials is not None and cfg.google_application_credentials.is_file():
            creds = service_account.Credentials.from_service_account_file(
                str(cfg.google_application_credentials)
            )
            client = texttospeech.TextToSpeechClient(credentials=creds)
        else:
            client = texttospeech.TextToSpeechClient()

        synthesis_input = texttospeech.SynthesisInput(text=chunk_text)
        voice_params = texttospeech.VoiceSelectionParams(
            language_code=bcp47,
            name=voice_name,
        )
        audio_config = texttospeech.AudioConfig(
            audio_encoding=texttospeech.AudioEncoding.MP3,
            speaking_rate=0.96,
        )
        response = client.synthesize_speech(
            input=synthesis_input,
            voice=voice_params,
            audio_config=audio_config,
            timeout=float(cfg.api_timeout_seconds),
        )
        audio_content = bytes(response.audio_content or b"")
        if not audio_content:
            raise TTSProviderError("Google Cloud TTS returned empty audio bytes.")
        return audio_content
    except g_exc.ResourceExhausted as exc:
        raise TTSQuotaError(
            "Google Cloud TTS quota or rate limit exceeded. Written explanation remains available."
        ) from exc
    except (g_exc.PermissionDenied, g_exc.Unauthenticated) as exc:
        raise TTSNotConfiguredError(
            "Google Cloud Text-to-Speech authentication failed. Check GOOGLE_APPLICATION_CREDENTIALS and Cloud TTS API enablement."
        ) from exc
    except g_exc.InvalidArgument as exc:
        raise TTSValidationError(
            f"Google Cloud TTS rejected voice/language parameters ({voice_name})."
        ) from exc
    except g_exc.GoogleAPICallError as exc:
        raise TTSProviderError("Unable to complete Google Cloud TTS synthesis request.") from exc
    except Exception as exc:
        if isinstance(exc, TTSError):
            raise
        raise TTSProviderError("Google Cloud Text-to-Speech synthesis error.") from exc


def _synthesize_chunk_with_google_rest(
    chunk_text: str,
    bcp47: str,
    voice_name: str,
    api_key: str,
    timeout_seconds: int,
) -> bytes:
    """Synthesize via Google Cloud TTS REST endpoint when TTS_API_KEY is configured."""
    url = f"https://texttospeech.googleapis.com/v1/text:synthesize?key={api_key}"
    body = {
        "input": {"text": chunk_text},
        "voice": {"languageCode": bcp47, "name": voice_name},
        "audioConfig": {"audioEncoding": "MP3", "speakingRate": 0.96},
    }
    try:
        resp = httpx.post(url, json=body, timeout=float(min(timeout_seconds, 25)))
    except httpx.HTTPError as exc:
        raise TTSProviderError("Unable to connect to Google Cloud TTS service.") from exc

    if resp.status_code == 429:
        raise TTSQuotaError("External TTS quota exceeded. Read the written explanation below.")
    if resp.status_code in {401, 403}:
        raise TTSNotConfiguredError("Google Cloud TTS API key is invalid or lacks Cloud TTS permissions.")
    if resp.status_code >= 400:
        raise TTSProviderError(
            f"External TTS provider rejected request with status {resp.status_code}."
        )
    payload = resp.json()
    audio_b64 = payload.get("audioContent")
    if not audio_b64:
        raise TTSProviderError("External TTS provider returned empty audio.")
    return base64.b64decode(audio_b64)


def synthesize_speech_with_metadata(
    text: str,
    language: str,
    *,
    voice: Optional[str] = None,
    settings: Optional[Settings] = None,
) -> dict[str, Any]:
    """Synthesize MP3 audio and return binary payload along with language/voice metadata."""
    cfg = settings or get_settings()
    clean_text = " ".join(str(text or "").split())[:6000]
    if not clean_text:
        raise TTSValidationError("Text to synthesize cannot be empty.")

    lang_key, bcp47 = normalize_tts_language(language)
    voice_name = resolve_voice_for_language(bcp47, voice, cfg)

    issue = _google_tts_configuration_issue(cfg)
    if issue or not cfg.is_tts_configured:
        raise TTSNotConfiguredError(
            issue or "Multilingual server TTS provider is not configured."
        )

    cache_key = hashlib.sha256(
        f"{cfg.tts_provider}:{bcp47}:{voice_name}:{clean_text}".encode("utf-8")
    ).hexdigest()
    cfg.tts_cache_dir.mkdir(parents=True, exist_ok=True)
    cache_path = cfg.tts_cache_dir / f"{cache_key}.mp3"
    if cache_path.is_file() and cache_path.stat().st_size > 0:
        return {
            "audio": cache_path.read_bytes(),
            "language": bcp47,
            "voice": voice_name,
            "audio_format": "mp3",
            "cached": True,
        }

    chunks = _split_utf8_chunks(clean_text, max_bytes=3600)

    if cfg.tts_provider == "google_cloud":
        audio_parts: list[bytes] = []
        use_sdk = bool(
            cfg.google_application_credentials is not None
            and cfg.google_application_credentials.is_file()
        )
        for chunk in chunks:
            if use_sdk:
                part = _synthesize_chunk_with_google_sdk(chunk, bcp47, voice_name, cfg)
            elif cfg.tts_api_key:
                part = _synthesize_chunk_with_google_rest(
                    chunk, bcp47, voice_name, cfg.tts_api_key, cfg.api_timeout_seconds
                )
            else:
                part = _synthesize_chunk_with_google_sdk(chunk, bcp47, voice_name, cfg)
            audio_parts.append(part)
        combined_audio = b"".join(audio_parts)
        cache_path.write_bytes(combined_audio)
        log_event(
            f"Synthesized TTS cache={cache_key[:10]} lang={bcp47} voice={voice_name} chunks={len(chunks)}",
            logger_name="tts",
        )
        return {
            "audio": combined_audio,
            "language": bcp47,
            "voice": voice_name,
            "audio_format": "mp3",
            "cached": False,
        }

    if cfg.tts_provider == "custom_http":
        assert cfg.tts_custom_endpoint
        headers = {}
        if cfg.tts_api_key:
            headers["Authorization"] = f"Bearer {cfg.tts_api_key}"
        audio_parts = []
        for chunk in chunks:
            try:
                resp = httpx.post(
                    cfg.tts_custom_endpoint,
                    headers=headers,
                    json={
                        "text": chunk,
                        "language": lang_key,
                        "bcp47": bcp47,
                        "voice": voice_name,
                    },
                    timeout=float(min(cfg.api_timeout_seconds, 25)),
                )
            except httpx.HTTPError as exc:
                raise TTSProviderError("Unable to reach configured custom TTS endpoint.") from exc
            if resp.status_code == 429:
                raise TTSQuotaError("Custom TTS rate limit reached.")
            if resp.status_code >= 400 or not resp.content:
                raise TTSProviderError(f"Custom TTS endpoint returned status {resp.status_code}.")
            audio_parts.append(resp.content)
        combined_audio = b"".join(audio_parts)
        cache_path.write_bytes(combined_audio)
        return {
            "audio": combined_audio,
            "language": bcp47,
            "voice": voice_name,
            "audio_format": "mp3",
            "cached": False,
        }

    raise TTSNotConfiguredError("Unsupported TTS provider configured.")


def synthesize_speech_audio(
    text: str,
    language: str,
    *,
    voice: Optional[str] = None,
    settings: Optional[Settings] = None,
) -> bytes:
    """Backward-compatible wrapper returning raw synthesized MP3 bytes."""
    result = synthesize_speech_with_metadata(
        text,
        language,
        voice=voice,
        settings=settings,
    )
    return bytes(result["audio"])
