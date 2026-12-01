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

from steward.modules.preset.regex_clean import TextRule, collect_rules

class PresetNotFoundError(Exception):
    pass



# raw_json 是 dict，解析器吃字符串；ensure_ascii=False 保证中文不被转义
def _dump(raw: dict) -> str:
    return json.dumps(raw, ensure_ascii=False)



# 一次查询带回两件事：用哪种模式、拼哪段预设。
# 用 dataclass 而不是元组：调用方读 .mode / .text 比解包下标清楚。
@dataclass(frozen=True)
class PromptBinding:
    text: str | None = None
    mode: str = "assistant"
    preset_id: int | None = None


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
            overrides={},             # 新增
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
        return PromptBinding(text=preset.content if preset else None, mode=mode, preset_id=preset_id)

    
    # 取详情：按当前 overrides 重算，返回全部候选
    async def get_detail(
        self, preset_id: int, user_id: int
    ) -> tuple[PromptPreset, ParsedPreset]:
        row = await self.repo.get_owned(preset_id, user_id)
        if row is None:
            raise PresetNotFoundError()
        parsed = parse_preset(_dump(row.raw_json), dict(row.overrides or {}))
        return row, parsed

    # 整体替换覆盖表：幂等，前端每次传完整 map
    async def set_toggles(
        self, preset_id: int, user_id: int, overrides: dict[str, bool]
    ) -> tuple[PromptPreset, ParsedPreset]:
        row = await self.repo.get_owned(preset_id, user_id)
        if row is None:
            raise PresetNotFoundError()

        # 用全量候选当白名单：只接受真实存在的 identifier，
        # 防止前端传脏 id 落库，以后解析规则一变就出现"幽灵条目"
        full = parse_preset(_dump(row.raw_json))
        valid = {block.identifier for block in full.blocks}
        clean = {key: bool(value) for key, value in overrides.items() if key in valid}

        # 重算；全关或超长都会抛 PresetError，由 router 转 400
        parsed = parse_preset(_dump(row.raw_json), clean)

        row.overrides = clean
        row.content = parsed.text
        await self.session.commit()
        # prompt_presets 带 updated_at + onupdate=func.now()，
        # UPDATE 后该列过期，不 refresh 序列化时会炸 MissingGreenlet
        await self.session.refresh(row)
        return row, parsed

    # 取这份预设里可执行的文本正则；没有就返回空列表
    async def regex_rules(self, preset_id: int, user_id: int) -> list[TextRule]:
        row = await self.repo.get_owned(preset_id, user_id)
        if row is None:
            return []
        return collect_rules(row.raw_json or {})