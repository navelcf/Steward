# 用户导入的酒馆预设；content 存解析后的提示词，raw_json 留原始文件。
from __future__ import annotations

from sqlalchemy import BigInteger, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from steward.common.models import Base, CreatedAtMixin, UpdatedAtMixin


class PromptPreset(Base, CreatedAtMixin, UpdatedAtMixin):
    __tablename__ = "prompt_presets"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 逻辑外键，不设约束；所有查询都带 user_id，越权查不到
    user_id: Mapped[int] = mapped_column(BigInteger, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    # 解析、拼接之后的最终文本，对话时直接用这一列
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # 原始 JSON 留着：以后解析规则改了，可以不用让用户重新上传
    raw_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    # 用户对单条的覆盖：{identifier: bool}；没写的跟随预设
    overrides: Mapped[dict] = mapped_column(
        JSONB, default=dict, server_default="{}", nullable=False
    )