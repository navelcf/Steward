# 依旧是出入参定义 / 接口契约

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from typing import Literal

# 新建会话；不传 title 就用默认值，由 model 层的 default 决定。
class ThreadCreateIn(BaseModel):
    title: str | None = Field(default=None, max_length=200)


# 改名；PATCH 只改这一个字段，所以设成必填（没传直接 422）。
class ThreadUpdateIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)


# 出参；故意不含 user_id —— 前端不需要，最小暴露。
# 有点过分谨慎了，到最后测试的时候，不会被我一个抓包全抓出来了吧？
class ThreadOut(BaseModel):
    id: str
    title: str
    active_workflow: str | None
    preset_id: int | None          # 新增
    prompt_mode: str               # 新增
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
    # 又是这个！应该到最后还是个过滤！


# 一次性设置「用哪个预设 + 用哪种模式」；preset_id 传 null 表示解绑
class ThreadPromptIn(BaseModel):
    preset_id: int | None = None
    # Literal 让非法值在 422 就拦掉，不用在 service 里再写 if
    mode: Literal["assistant", "roleplay"] = "assistant"