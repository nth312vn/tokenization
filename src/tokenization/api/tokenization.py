"""Tokenization API endpoints."""

from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from tokenization.api.deps import (
    get_client_ip,
    get_current_user_id,
    get_request_id,
    get_trace_id,
    get_user_agent,
)
from tokenization.db.connection import get_admin_db, get_token_db
from tokenization.exceptions import (
    BaseAppException,
    PermissionDeniedError,
    TokenizationError,
    DetokenizationError,
)
from tokenization.models.schemas import (
    BatchDetokenizeRequest,
    BatchDetokenizeResponse,
    BatchTokenizeRequest,
    BatchTokenizeResponse,
    DetokenizeRequest,
    DetokenizeResponse,
    SuccessResponse,
    TokenizeRequest,
    TokenizeResponse,
)
from tokenization.services.detokenize import DetokenizeService, get_detokenize_service
from tokenization.services.tokenize import TokenizeService, get_tokenize_service

router = APIRouter(prefix="/v1", tags=["Tokenization"])


@router.post("/tokenize")
async def tokenize(
    request: TokenizeRequest,
    user_id: Annotated[int, Depends(get_current_user_id)],
    request_id: Annotated[UUID, Depends(get_request_id)],
    trace_id: Annotated[UUID, Depends(get_trace_id)],
    ip_address: Annotated[str | None, Depends(get_client_ip)],
    user_agent: Annotated[str | None, Depends(get_user_agent)],
    admin_session: Annotated[AsyncSession, Depends(get_admin_db)],
    token_session: Annotated[AsyncSession, Depends(get_token_db)],
    tokenize_service: Annotated[TokenizeService, Depends(get_tokenize_service)],
) -> SuccessResponse:
    """Tokenize sensitive data.

    Takes sensitive data as input and returns tokens that can be used
    to reference the original data.
    """
    response = await tokenize_service.tokenize(
        admin_session=admin_session,
        token_session=token_session,
        request=request,
        user_id=user_id,
        request_id=request_id,
        trace_id=trace_id,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return SuccessResponse(data=response.model_dump(mode="json"))


@router.post("/tokenize/batch")
async def batch_tokenize(
    request: BatchTokenizeRequest,
    user_id: Annotated[int, Depends(get_current_user_id)],
    request_id: Annotated[UUID, Depends(get_request_id)],
    trace_id: Annotated[UUID, Depends(get_trace_id)],
    ip_address: Annotated[str | None, Depends(get_client_ip)],
    user_agent: Annotated[str | None, Depends(get_user_agent)],
    admin_session: Annotated[AsyncSession, Depends(get_admin_db)],
    token_session: Annotated[AsyncSession, Depends(get_token_db)],
    tokenize_service: Annotated[TokenizeService, Depends(get_tokenize_service)],
) -> SuccessResponse:
    """Batch tokenize multiple records.

    Processes multiple records in a single request.
    Failed items within the batch don't fail the entire request.
    """
    batch_id = str(uuid4())
    results = []
    total_successful = 0
    total_failed = 0
    total_tokens = 0

    for record in request.batch:
        try:
            # Create individual request for this record
            record_request = TokenizeRequest(
                system=request.system,
                domain=request.domain,
                version=request.version,
                data=record.data,
                options=request.options.model_dump() if hasattr(request.options, "model_dump") else {},
            )

            response = await tokenize_service.tokenize(
                admin_session=admin_session,
                token_session=token_session,
                request=record_request,
                user_id=user_id,
                request_id=request_id,
                trace_id=trace_id,
                ip_address=ip_address,
                user_agent=user_agent,
            )

            results.append({
                "record_id": record.record_id,
                "status": "success",
                "data": [r.model_dump(mode="json") for r in response.results],
            })
            total_successful += 1
            total_tokens += response.summary.successful

        except BaseAppException as e:
            # Known application errors - capture the error details
            results.append({
                "record_id": record.record_id,
                "status": "failed",
                "error": e.message,
                "error_code": e.code.value,
            })
            total_failed += 1

        except Exception as e:
            # Unexpected errors
            results.append({
                "record_id": record.record_id,
                "status": "failed",
                "error": "An unexpected error occurred",
            })
            total_failed += 1

    response = BatchTokenizeResponse(
        system=request.system,
        domain=request.domain,
        version=request.version,
        batch_id=batch_id,
        results=results,
        summary={
            "batch_id": batch_id,
            "total_records": len(request.batch),
            "successful": total_successful,
            "failed": total_failed,
            "total_tokens": total_tokens,
        },
    )

    return SuccessResponse(data=response.model_dump(mode="json"))


@router.post("/detokenize")
async def detokenize(
    request: DetokenizeRequest,
    user_id: Annotated[int, Depends(get_current_user_id)],
    request_id: Annotated[UUID, Depends(get_request_id)],
    trace_id: Annotated[UUID, Depends(get_trace_id)],
    ip_address: Annotated[str | None, Depends(get_client_ip)],
    user_agent: Annotated[str | None, Depends(get_user_agent)],
    admin_session: Annotated[AsyncSession, Depends(get_admin_db)],
    token_session: Annotated[AsyncSession, Depends(get_token_db)],
    detokenize_service: Annotated[DetokenizeService, Depends(get_detokenize_service)],
) -> SuccessResponse:
    """Detokenize tokens back to original values.

    Takes tokens as input and returns the original sensitive data.
    """
    response = await detokenize_service.detokenize(
        admin_session=admin_session,
        token_session=token_session,
        request=request,
        user_id=user_id,
        request_id=request_id,
        trace_id=trace_id,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return SuccessResponse(data=response.model_dump(mode="json"))


@router.post("/detokenize/batch")
async def batch_detokenize(
    request: BatchDetokenizeRequest,
    user_id: Annotated[int, Depends(get_current_user_id)],
    request_id: Annotated[UUID, Depends(get_request_id)],
    trace_id: Annotated[UUID, Depends(get_trace_id)],
    ip_address: Annotated[str | None, Depends(get_client_ip)],
    user_agent: Annotated[str | None, Depends(get_user_agent)],
    admin_session: Annotated[AsyncSession, Depends(get_admin_db)],
    token_session: Annotated[AsyncSession, Depends(get_token_db)],
    detokenize_service: Annotated[DetokenizeService, Depends(get_detokenize_service)],
) -> SuccessResponse:
    """Batch detokenize multiple tokens.

    Processes multiple token records in a single request.
    Failed items within the batch don't fail the entire request.
    """
    results = []
    total_successful = 0
    total_failed = 0
    total_not_found = 0

    for record in request.batch:
        try:
            # Create individual request for this record
            record_request = DetokenizeRequest(
                system=request.system,
                domain=request.domain,
                version=request.version,
                tokens=record.tokens,
            )

            response = await detokenize_service.detokenize(
                admin_session=admin_session,
                token_session=token_session,
                request=record_request,
                user_id=user_id,
                request_id=request_id,
                trace_id=trace_id,
                ip_address=ip_address,
                user_agent=user_agent,
            )

            results.append({
                "record_id": record.record_id,
                "status": "success",
                "data": [r.model_dump(mode="json") for r in response.results],
            })
            total_successful += len(response.results)
            total_failed += response.summary.failed
            total_not_found += len(response.summary.not_found)

        except BaseAppException as e:
            # Known application errors
            results.append({
                "record_id": record.record_id,
                "status": "failed",
                "error": e.message,
                "error_code": e.code.value,
            })
            total_failed += 1

        except Exception as e:
            # Unexpected errors
            results.append({
                "record_id": record.record_id,
                "status": "failed",
                "error": "An unexpected error occurred",
            })
            total_failed += 1

    summary = {
        "total": sum(len(r.tokens) for r in request.batch),
        "successful": total_successful,
        "failed": total_failed,
        "not_found": [],
    }

    response = BatchDetokenizeResponse(
        system=request.system,
        domain=request.domain,
        version=request.version,
        results=results,
        summary=summary,
    )

    return SuccessResponse(data=response.model_dump(mode="json"))
