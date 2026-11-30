from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class PresetCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    # 256KB 上限：正常预设 5-50KB，超过这个数多半是塞了设定集
    raw: str = Field(min_length=2, max_length=262_144)


class PresetOut(BaseModel):
    id: int
    name: str
    content: str
    created_at: datetime

    model_config = {"from_attributes": True}


# 导入时多返回一个 skipped，前端可以提示"跳过了 6 项占位符"
class PresetImportOut(PresetOut):
    skipped: list[str] = []


class PresetBlockOut(BaseModel):
    identifier: str
    name: str
    chars: int
    enabled: bool
    default_enabled: bool     # 前端用来标"预设默认关闭"


class PresetDetailOut(PresetOut):
    chars: int
    blocks: list[PresetBlockOut]
    overrides: dict[str, bool] = {}


# 整体替换覆盖表：{identifier: 是否启用}
class PresetToggleIn(BaseModel):
    overrides: dict[str, bool] = Field(default_factory=dict)