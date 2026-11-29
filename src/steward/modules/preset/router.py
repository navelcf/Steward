from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from steward.common.deps import get_current_user
from steward.infra.database import get_session
from steward.modules.auth.models import User
from steward.modules.preset.parser import PresetError
from steward.modules.preset.schemas import PresetCreateIn, PresetImportOut, PresetOut
from steward.modules.preset.service import PresetService

router = APIRouter(prefix="/api/v1/presets", tags=["presets"])


@router.get("", response_model=list[PresetOut])
async def list_presets(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    return await PresetService(session).list_presets(current_user.id)


@router.post("", response_model=PresetImportOut, status_code=status.HTTP_201_CREATED)
async def import_preset(
    body: PresetCreateIn,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> PresetImportOut:
    try:
        row, parsed = await PresetService(session).import_preset(
            current_user.id, body.name, body.raw
        )
    except PresetError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    return PresetImportOut(
        id=row.id,
        name=row.name,
        content=row.content,
        created_at=row.created_at,
        skipped=parsed.skipped,
    )


@router.delete("/{preset_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_preset(
    preset_id: int,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    if not await PresetService(session).delete_preset(preset_id, current_user.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "预设不存在")