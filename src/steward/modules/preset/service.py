# 业务层：导入时解析，对话时按会话取预设。
from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from steward.modules.preset.models import PromptPreset
from steward.modules.preset.parser import ParsedPreset, parse_preset
from steward.modules.preset.repository import PresetRepository
from steward.modules.thread.models import ChatThread


class PresetNotFoundError(Exception):
    pass


# 一次查询带回两件事：用哪种模式、拼哪段预设。
# 用 dataclass 而不是元组：调用方读 .mode / .text 比解包下标清楚。
@dataclass(frozen=True)
class PromptBinding:
    text: str | None = None
    mode: str = "assistant"


class PresetService:
    def __init__(self, session: AsyncSession) -> None:
        self.repo = PresetRepository(session)
        self.session = session

    # 导入：解析 -> 落库。解析失败抛 PresetError，由 router 转 400。
    async def import_preset(self, user_id: int, name: str, raw: str) -> tuple[PromptPreset, ParsedPreset]:
        parsed = parse_preset(raw)  # 这里抛 PresetError
        row = await self.repo.create(
            user_id=user_id,
            name=name.strip(),
            content=parsed.text,
            raw_json=json.loads(raw.lstrip("\ufeff")),
        )
        await self.session.commit()
        return row, parsed

    async def list_presets(self, user_id: int) -> Sequence[PromptPreset]:
        return await self.repo.list_by_user(user_id)

    async def delete_preset(self, preset_id: int, user_id: int) -> bool:
        deleted = await self.repo.remove(preset_id, user_id)
        await self.session.commit()
        return deleted

    # 对话时调用：一次查出「用哪个模式 + 哪段提示词」。
    # 不抛异常：预设失效不该让用户发不出消息。
    async def resolve_prompt(self, thread_id: str, user_id: int) -> PromptBinding:
        row = (
            await self.session.execute(
                select(ChatThread.preset_id, ChatThread.prompt_mode).where(
                    ChatThread.id == thread_id,
                    ChatThread.user_id == user_id,
                )
            )
        ).one_or_none()

        if row is None:
            return PromptBinding()

        preset_id, mode = row
        if preset_id is None:
            return PromptBinding(mode=mode)

        preset = await self.repo.get_owned(preset_id, user_id)
        # 指向别人的 id 或已被删除：都当作「没设预设」，不泄露、不报错
        return PromptBinding(text=preset.content if preset else None, mode=mode)