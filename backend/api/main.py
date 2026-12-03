"""FastAPI application entrypoint, CORS configuration, health check, and error handlers."""

from __future__ import annotations

from contextlib import asynccontextmanager
import sys
from pathlib import Path
from typing import Callable, Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from api.dependencies import get_api_settings
from api.middleware import SecurityAndSizeMiddleware
from api.routes import (
    analytics,
    assessments,
    auth,
    concepts,
    dashboard,
    documents,
    learning_assistant,
    materials,
    practice,
    quizzes,
    study_planner,
    subjects,
    subscription,
    tutor,
    voice,
)
from api.schemas.common import HealthResponse
from config.settings import Settings, get_settings
from database.db import (
    DatabaseError,
    DatabaseIntegrityError,
    DatabaseValidationError,
    DuplicateRecordError,
    RecordNotFoundError,
    ensure_database_initialized,
    verify_schema,
)
from modules.adaptive_explainer import AdaptiveExplanationError
from modules.ai_engine import (
    AIAuthenticationError,
    AIConfigurationError,
    AIEngineError,
    AIModelError,
    AINetworkError,
    AIRateLimitError,
)
from modules.concept_extractor import ConceptExtractionError
from modules.document_embeddings import EmbeddingError
from modules.document_retriever import DocumentRetrievalError
from modules.learning_analytics import LearningAnalyticsError
from modules.learning_assistant import (
    AssistantAuthenticationError,
    AssistantConfigurationError,
    AssistantNetworkError,
    AssistantRateLimitError,
    AssistantResponseError,
    LearningAssistantError,
)
from modules.pdf_processor import PDFProcessingError, PDFValidationError
from modules.practice_generator import PracticeGenerationError
from modules.quiz_generator import QuizGenerationError
from modules.study_planner import StudyPlannerError
from utils.logger import log_unexpected_exception, redact_sensitive_data


def _safe_error_json(status_code: int, detail: str, error_code: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "detail": redact_sensitive_data(detail),
            "error_code": error_code,
        },
    )


def create_app(settings_provider: Optional[Callable[[], Settings]] = None) -> FastAPI:
    """Create and configure the ConceptBridge AI FastAPI application."""
    resolve_settings = settings_provider or get_settings

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        cfg = resolve_settings()
        ensure_database_initialized(cfg.database_path)
        yield

    application = FastAPI(
        title="ConceptBridge AI API",
        description=(
            "REST API backend for ConceptBridge AI — PDF study ingestion, Gemini concept extraction, "
            "diagnostic quizzes, targeted practice, knowledge-gap analytics, study planner, and grounded AI tutor."
        ),
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    if settings_provider is not None:
        application.dependency_overrides[get_api_settings] = settings_provider

    cfg = resolve_settings()

    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_allowed_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Accept", "X-Requested-With"],
        expose_headers=[
            "X-ConceptBridge-Language",
            "X-ConceptBridge-Voice",
            "X-ConceptBridge-Audio-Format",
        ],
    )
    application.add_middleware(
        SecurityAndSizeMiddleware,
        settings_provider=resolve_settings,
    )

    # Global exception handlers (never return raw tracebacks or API keys)
    @application.exception_handler(RequestValidationError)
    async def handle_validation_error(_req: Request, exc: RequestValidationError) -> JSONResponse:
        return _safe_error_json(
            422,
            f"Invalid request payload: {exc.errors()[0].get('msg', 'validation failed') if exc.errors() else 'validation failed'}",
            "validation_error",
        )

    @application.exception_handler(DuplicateRecordError)
    async def handle_duplicate(_req: Request, exc: DuplicateRecordError) -> JSONResponse:
        return _safe_error_json(409, str(exc), "duplicate_record")

    @application.exception_handler(RecordNotFoundError)
    async def handle_not_found(_req: Request, exc: RecordNotFoundError) -> JSONResponse:
        return _safe_error_json(404, str(exc), "not_found")

    @application.exception_handler(DatabaseIntegrityError)
    async def handle_integrity(_req: Request, exc: DatabaseIntegrityError) -> JSONResponse:
        return _safe_error_json(409, str(exc), "integrity_conflict")

    @application.exception_handler(DatabaseValidationError)
    async def handle_db_validation(_req: Request, exc: DatabaseValidationError) -> JSONResponse:
        return _safe_error_json(422, str(exc), "database_validation_error")

    @application.exception_handler(DatabaseError)
    async def handle_db_error(_req: Request, exc: DatabaseError) -> JSONResponse:
        return _safe_error_json(500, "Database operation failed.", "database_error")

    @application.exception_handler(AIAuthenticationError)
    @application.exception_handler(AssistantAuthenticationError)
    async def handle_ai_auth(_req: Request, exc: Exception) -> JSONResponse:
        return _safe_error_json(502, "Upstream Gemini authentication failed.", "ai_authentication_error")

    @application.exception_handler(AIConfigurationError)
    @application.exception_handler(AssistantConfigurationError)
    async def handle_ai_config(_req: Request, exc: Exception) -> JSONResponse:
        return _safe_error_json(503, str(exc), "ai_not_configured")

    @application.exception_handler(AIRateLimitError)
    @application.exception_handler(AssistantRateLimitError)
    async def handle_ai_rate(_req: Request, exc: Exception) -> JSONResponse:
        return _safe_error_json(429, str(exc), "ai_rate_limit")

    @application.exception_handler(AINetworkError)
    @application.exception_handler(AssistantNetworkError)
    async def handle_ai_network(_req: Request, exc: Exception) -> JSONResponse:
        return _safe_error_json(503, str(exc), "ai_network_error")

    @application.exception_handler(AIModelError)
    @application.exception_handler(AIEngineError)
    @application.exception_handler(AssistantResponseError)
    async def handle_ai_response(_req: Request, exc: Exception) -> JSONResponse:
        return _safe_error_json(502, str(exc), "ai_response_error")

    @application.exception_handler(PDFValidationError)
    @application.exception_handler(PDFProcessingError)
    async def handle_pdf_error(_req: Request, exc: Exception) -> JSONResponse:
        return _safe_error_json(400, str(exc), "pdf_error")

    @application.exception_handler(ConceptExtractionError)
    @application.exception_handler(QuizGenerationError)
    @application.exception_handler(PracticeGenerationError)
    @application.exception_handler(AdaptiveExplanationError)
    @application.exception_handler(EmbeddingError)
    @application.exception_handler(DocumentRetrievalError)
    @application.exception_handler(LearningAssistantError)
    @application.exception_handler(StudyPlannerError)
    @application.exception_handler(LearningAnalyticsError)
    async def handle_domain_error(_req: Request, exc: Exception) -> JSONResponse:
        return _safe_error_json(400, str(exc), "domain_error")

    @application.exception_handler(ValueError)
    async def handle_value_error(_req: Request, exc: ValueError) -> JSONResponse:
        return _safe_error_json(422, str(exc), "value_error")

    @application.exception_handler(Exception)
    async def handle_unexpected(_req: Request, exc: Exception) -> JSONResponse:
        log_unexpected_exception("fastapi.unhandled", exc)
        return _safe_error_json(
            500, "An internal server error occurred.", "internal_server_error"
        )

    @application.get(
        "/api/health",
        response_model=HealthResponse,
        tags=["Health"],
        summary="Check API and SQLite readiness",
    )
    def health_check() -> HealthResponse:
        current = resolve_settings()
        ensure_database_initialized(current.database_path)
        schema_report = verify_schema(current.database_path)
        return HealthResponse(
            status="ok" if schema_report["is_valid"] else "degraded",
            app_name=current.app_name,
            database_valid=bool(schema_report["is_valid"]),
            tables_count=len(schema_report["existing_tables"]),
            ai_configured=current.is_llm_configured,
            llm_model=current.llm_model,
            embedding_model=current.embedding_model,
        )

    application.include_router(auth.router)
    application.include_router(dashboard.router)
    application.include_router(documents.router)
    application.include_router(concepts.router)
    application.include_router(quizzes.router)
    application.include_router(practice.router)
    application.include_router(analytics.router)
    application.include_router(learning_assistant.router)
    application.include_router(study_planner.router)
    application.include_router(subjects.router)
    application.include_router(materials.router)
    application.include_router(tutor.router)
    application.include_router(assessments.router)
    application.include_router(subscription.router)
    application.include_router(voice.router)

    return application


app = create_app()
