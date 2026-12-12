from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.deps import CurrentUser, SessionDep, require
from app.modules.imports import service
from app.modules.imports.schemas import ExportV2, ImportReport

router = APIRouter(prefix="/api/v1", tags=["data"])

IMPORT_BODY_DOC = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {
                "schema": {
                    "type": "object",
                    "description": "Old localStorage export (DataState) or a zazor-export-v2 file",
                }
            }
        },
    }
}


@router.get("/export", response_model=ExportV2)
async def export_data(
    session: SessionDep,
    user: Annotated[CurrentUser, Depends(require("data:export"))],
) -> ExportV2:
    return await service.export_data(session, user)


@router.post("/import/legacy", response_model=ImportReport, openapi_extra=IMPORT_BODY_DOC)
async def import_legacy(
    request: Request,
    session: SessionDep,
    user: Annotated[CurrentUser, Depends(require("data:import"))],
    dry_run: Annotated[bool, Query(alias="dryRun")] = False,
    replace: bool = False,
) -> ImportReport:
    # Read the raw body ourselves: enforce the 5 MB cap and parse floats as Decimal.
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > service.MAX_IMPORT_BYTES:
            raise service.PayloadTooLargeError()
        chunks.append(chunk)
    return await service.import_data(
        session, user, b"".join(chunks), dry_run=dry_run, replace=replace
    )
