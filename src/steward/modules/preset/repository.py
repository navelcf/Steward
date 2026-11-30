# 只做 prompt_presets 的数据访问，每条 SQL 都带 user_id。
from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from steward.modules.preset.models import PromptPreset


class PresetRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_by_user(self, user_id: int) -> Sequence[PromptPreset]:
        stmt = (
            select(PromptPreset)
            .where(PromptPreset.user_id == user_id)
            .order_by(PromptPreset.id.desc())
        )
        return (await self.session.scalars(stmt)).all()

    async def get_owned(self, preset_id: int, user_id: int) -> PromptPreset | None:
        return await self.session.scalar(
            select(PromptPreset).where(
                PromptPreset.id == preset_id,
                PromptPreset.user_id == user_id,
            )
        )

    async def create(
        self,
        *,
        user_id: int,
        name: str,
        content: str,
        raw_json: dict,
        overrides: dict | None = None,
    ) -> PromptPreset:
        row = PromptPreset(user_id=user_id, name=name, content=content, raw_json=raw_json, overrides=overrides or {})
        self.session.add(row)
        await self.session.flush()
        return row

    # 返回是否真的删掉了；上层据此决定 404 还是 204
    async def remove(self, preset_id: int, user_id: int) -> bool:
        result = await self.session.execute(
            delete(PromptPreset).where(
                PromptPreset.id == preset_id,
                PromptPreset.user_id == user_id,
            )
        )
        return result.rowcount == 1