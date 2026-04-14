"""Main FastAPI application."""

import contextlib
import logging
import traceback
from typing import Any, AsyncIterator

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from uuid import UUID
from sqlalchemy.exc import SQLAlchemyError

from tokenization.api.admin import router as admin_router
from tokenization.api.health import router as health_router
from tokenization.api.tokenization import router as tokenization_router
from tokenization.core.config import get_settings
from tokenization.core.vault import VaultTransitError, init_vault, close_vault
from tokenization.db.connection import close_databases, init_databases
from tokenization.exceptions import BaseAppException, ErrorCode
from tokenization.services.audit import get_audit_service


# Configure logging
logger = logging.getLogger(__name__)


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Application lifespan manager.

    Handles startup and shutdown events.
    """
    settings = get_settings()

    # Startup
    logger.info("Starting Tokenization System...")
    logger.info(f"Environment: {settings.environment}")

    # Initialize databases
    logger.info("Initializing database connections...")
    try:
        await init_databases()
        logger.info("Database connections initialized")
    except Exception as e:
        logger.error(f"Failed to initialize databases: {e}")
        raise

    # Initialize Vault
    if settings.vault_enabled:
        logger.info("Initializing Vault connection...")
        try:
            await init_vault()
            logger.info("Vault connection initialized")
        except Exception as e:
            logger.warning(f"Vault initialization failed: {e}")
            if settings.environment == "production":
                logger.error("Vault required in production but unavailable")
                raise

    # Start audit service
    logger.info("Starting audit service...")
    audit = get_audit_service()
    await audit.start()
    logger.info("Audit service started")

    logger.info(f"{settings.app_name} v{settings.app_version} is ready!")
    logger.info(f"API running on http://{settings.api_host}:{settings.api_port}")

    yield

    # Shutdown
    logger.info("Shutting down Tokenization System...")

    # Stop audit service
    try:
        await audit.stop()
        logger.info("Audit service stopped")
    except Exception as e:
        logger.error(f"Error stopping audit service: {e}")

    # Close Vault
    if settings.vault_enabled:
        try:
            await close_vault()
            logger.info("Vault connection closed")
        except Exception as e:
            logger.error(f"Error closing Vault: {e}")

    # Close databases
    try:
        await close_databases()
        logger.info("Database connections closed")
    except Exception as e:
        logger.error(f"Error closing databases: {e}")

    logger.info("Shutdown complete")


def create_error_response(
    exc: Exception | BaseAppException,
    request: Request,
) -> JSONResponse:
    """Create standardized error response.

    Args:
        exc: The exception
        request: The FastAPI request

    Returns:
        JSONResponse with error details
    """
    settings = get_settings()
    request_id = getattr(request.state, "request_id", None)

    # Handle BaseAppException (our custom exceptions)
    if isinstance(exc, BaseAppException):
        content = {
            "success": False,
            "error": exc.to_dict(),
            "meta": {
                "request_id": request_id,
                "timestamp": None,
            },
        }
        return JSONResponse(
            status_code=exc.http_status,
            content=content,
        )

    # Handle Vault errors
    if isinstance(exc, VaultTransitError):
        content = {
            "success": False,
            "error": {
                "code": ErrorCode.VAULT_ERROR.value,
                "message": str(exc),
                "details": exc.details if hasattr(exc, "details") else None,
            },
            "meta": {
                "request_id": request_id,
                "timestamp": None,
            },
        }
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=content,
        )

    # Handle SQLAlchemy errors
    if isinstance(exc, SQLAlchemyError):
        logger.error(f"Database error: {exc}", exc_info=True)
        content = {
            "success": False,
            "error": {
                "code": ErrorCode.DATABASE_ERROR.value,
                "message": "Database operation failed",
            } if not settings.debug else {
                "code": ErrorCode.DATABASE_ERROR.value,
                "message": str(exc),
            },
            "meta": {
                "request_id": request_id,
                "timestamp": None,
            },
        }
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=content,
        )

    # Handle validation errors from FastAPI/Pydantic
    if isinstance(exc, RequestValidationError):
        content = {
            "success": False,
            "error": {
                "code": ErrorCode.VALIDATION_ERROR.value,
                "message": "Request validation failed",
                "details": exc.errors(),
            },
            "meta": {
                "request_id": request_id,
                "timestamp": None,
            },
        }
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=content,
        )

    # Handle generic exceptions
    logger.error(f"Unhandled exception: {exc}", exc_info=True)

    content = {
        "success": False,
        "error": {
            "code": ErrorCode.INTERNAL_ERROR.value,
            "message": "An internal error occurred",
        } if not settings.debug else {
            "code": ErrorCode.INTERNAL_ERROR.value,
            "message": str(exc),
            "details": {
                "type": type(exc).__name__,
                "traceback": traceback.format_exc() if settings.debug else None,
            },
        },
        "meta": {
            "request_id": request_id,
            "timestamp": None,
        },
    }

    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=content,
    )


def create_app() -> FastAPI:
    """Create FastAPI application.

    Returns:
        FastAPI application
    """
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Enterprise-grade Tokenization/Detokenization System with KMS Integration",
        docs_url="/docs" if settings.debug else None,
        redoc_url="/redoc" if settings.debug else None,
        openapi_url="/openapi.json" if settings.debug else None,
        lifespan=lifespan,
    )

    # CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # Configure appropriately for production
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Request ID middleware
    @app.middleware("http")
    async def add_request_id(request: Request, call_next):
        """Add request ID to response headers."""
        import uuid

        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id

        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    # Exception handler for our custom exceptions
    @app.exception_handler(BaseAppException)
    async def app_exception_handler(
        request: Request,
        exc: BaseAppException,
    ) -> JSONResponse:
        """Handle application exceptions."""
        return create_error_response(exc, request)

    # Exception handler for Vault errors
    @app.exception_handler(VaultTransitError)
    async def vault_exception_handler(
        request: Request,
        exc: VaultTransitError,
    ) -> JSONResponse:
        """Handle Vault exceptions."""
        return create_error_response(exc, request)

    # Exception handler for database errors
    @app.exception_handler(SQLAlchemyError)
    async def database_exception_handler(
        request: Request,
        exc: SQLAlchemyError,
    ) -> JSONResponse:
        """Handle database exceptions."""
        return create_error_response(exc, request)

    # Exception handler for validation errors
    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        """Handle validation errors."""
        return create_error_response(exc, request)

    # Global exception handler (catches everything else)
    @app.exception_handler(Exception)
    async def global_exception_handler(
        request: Request,
        exc: Exception,
    ) -> JSONResponse:
        """Handle all unhandled exceptions."""
        return create_error_response(exc, request)

    # Include routers
    app.include_router(health_router)
    app.include_router(tokenization_router)
    app.include_router(admin_router)

    # Root endpoint
    @app.get("/")
    async def root():
        """Root endpoint."""
        settings = get_settings()
        return {
            "name": settings.app_name,
            "version": settings.app_version,
            "status": "running",
            "environment": settings.environment,
        }

    return app


# Create app instance
app = create_app()


if __name__ == "__main__":
    import uvicorn

    settings = get_settings()

    uvicorn.run(
        "tokenization.app:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.api_reload,
        workers=settings.api_workers,
    )
