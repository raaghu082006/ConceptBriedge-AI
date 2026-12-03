"""Voice capability diagnostics and configurable server-side multilingual TTS endpoints."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from pydantic import BaseModel, Field

from api.dependencies import (
    AuthenticatedContext,
    get_api_settings,
    require_active_subscription,
)
from config.settings import Settings
from modules.tts_service import (
    TTSNotConfiguredError,
    TTSProviderError,
    TTSQuotaError,
    TTSValidationError,
    get_tts_capabilities,
    synthesize_speech_with_metadata,
)

router = APIRouter(prefix="/api/voice", tags=["Voice & Multilingual TTS"])


class SynthesizeTTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=6000)
    language: str = Field(default="kn-IN", min_length=2, max_length=20)
    voice: Optional[str] = Field(default=None, max_length=80)


@router.get("/capabilities", summary="Inspect server-side multilingual TTS configuration")
def voice_capabilities(settings: Settings = Depends(get_api_settings)) -> dict:
    return get_tts_capabilities(settings)


def _synthesize_response(payload: SynthesizeTTSRequest, settings: Settings) -> Response:
    try:
        result = synthesize_speech_with_metadata(
            payload.text,
            payload.language,
            voice=payload.voice,
            settings=settings,
        )
        return Response(
            content=result["audio"],
            media_type="audio/mpeg",
            headers={
                "X-ConceptBridge-Language": str(result["language"]),
                "X-ConceptBridge-Voice": str(result["voice"]),
                "X-ConceptBridge-Audio-Format": str(result["audio_format"]),
                "Cache-Control": "private, max-age=3600",
            },
        )
    except TTSValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc
    except TTSNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except TTSQuotaError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc
    except TTSProviderError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.post(
    "/synthesize",
    summary="Synthesize speech audio (en-IN, hi-IN, kn-IN) via Google Cloud TTS or configured provider",
)
def synthesize_voice(
    payload: SynthesizeTTSRequest,
    _ctx: AuthenticatedContext = Depends(require_active_subscription),
    settings: Settings = Depends(get_api_settings),
) -> Response:
    return _synthesize_response(payload, settings)


@router.post(
    "/tts",
    summary="Compatibility alias for /api/voice/synthesize",
)
def synthesize_tts_alias(
    payload: SynthesizeTTSRequest,
    _ctx: AuthenticatedContext = Depends(require_active_subscription),
    settings: Settings = Depends(get_api_settings),
) -> Response:
    return _synthesize_response(payload, settings)
