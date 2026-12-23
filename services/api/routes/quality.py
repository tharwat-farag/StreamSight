"""Read-only data quality summary routes."""

from __future__ import annotations

from fastapi import APIRouter, Request

from services.api.schemas import QualitySummaryResponse

router = APIRouter(prefix="/api/v1/quality", tags=["quality"])


@router.get("/summary", response_model=QualitySummaryResponse)
def get_quality_summary(request: Request) -> QualitySummaryResponse:
    return QualitySummaryResponse.model_validate(request.app.state.repo.get_quality_summary())
