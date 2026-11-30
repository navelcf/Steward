from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from steward.common.deps import get_current_user
from steward.infra.database import get_session
from steward.modules.auth.models import User
from steward.modules.preset.models import PromptPreset
from steward.modules.preset.parser import PresetError, ParsedPreset
from steward.modules.preset.schemas import (PresetDetailOut, 
                                            PresetImportOut, 
                                            PresetOut, 
                                            PresetToggleIn, 
                                            PresetBlockOut,
                                            PresetCreateIn)
from steward.modules.preset.service import PresetService, PresetNotFoundError

router = APIRouter(prefix="/api/v1/presets", tags=["presets"])


def _detail(row: PromptPreset, parsed: ParsedPreset) -> PresetDetailOut:
    return PresetDetailOut(
        id=row.id,
        name=row.name,
        content=row.content,
        chars=len(row.content),
        created_at=row.created_at,
        overrides=dict(row.overrides or {}),
        blocks=[
            PresetBlockOut(
                identifier=block.identifier,
                name=block.name,
                chars=len(block.content),
                enabled=block.enabled,
                default_enabled=block.default_enabled,
            )
            for block in parsed.blocks
        ],
    )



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



@router.get("/{preset_id}", response_model=PresetDetailOut)
async def get_preset(
    preset_id: int,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> PresetDetailOut:
    try:
        row, parsed = await PresetService(session).get_detail(preset_id, current_user.id)
    except PresetNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "预设不存在") from exc
    return _detail(row, parsed)


@router.put("/{preset_id}/toggles", response_model=PresetDetailOut)
async def set_preset_toggles(
    preset_id: int,
    body: PresetToggleIn,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> PresetDetailOut:
    try:
        row, parsed = await PresetService(session).set_toggles(
            preset_id, current_user.id, body.overrides
        )
    except PresetNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "预设不存在") from exc
    except PresetError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return _detail(row, parsed)