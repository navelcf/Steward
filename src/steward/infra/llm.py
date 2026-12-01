from __future__ import annotations

from typing import Literal

from fastapi import FastAPI
from langchain_core.language_models import BaseChatModel
from langchain_deepseek import ChatDeepSeek

from steward.core.config import settings
from steward.core.logging import get_logger

logger = get_logger(__name__)

Effort = Literal["low", "high", "max"]
EFFORTS: tuple[Effort, ...] = ("low", "high", "max")



def _build(*, thinking: bool, effort: Effort) -> ChatDeepSeek:
    extra: dict = {"thinking": {"type": "enabled" if thinking else "disabled"}}
    if thinking:
        extra["reasoning_effort"] = effort

    return ChatDeepSeek(
        model=settings.llm.chat_model,
        api_key=settings.llm.api_key,
        base_url=settings.llm.base_url,
        temperature=settings.llm.temperature,
        profile={"max_input_tokens": 991808},
        stream_usage=settings.llm.stream_usage,
        # 不传 max_tokens：官方默认非思考 8K、思考 64K、effort=max 时 128K。
        # 写死一个值只会把默认砍掉（我一开始写 8192，等于把思考的 64K 削成 8K）。
        extra_body=extra,
    )


def init_llm(app: FastAPI) -> None:
    # 四种组合在启动时建好：每次请求新建没必要，bind 改 extra_body 的行为又不稳定，不同版本不同。
    models: dict[tuple[str, str], BaseChatModel] = {
        ("off", "high"): _build(thinking=False, effort="high"),
    }
    for effort in EFFORTS:
        models[("on", effort)] = _build(thinking=True, effort=effort)

    app.state.chat_models = models
    # 兼容旧调用点（记忆抽取、工具注册校验等）：默认用非思考模型
    app.state.chat_model = models[("off", "high")]

    logger.info(
        "模型客户端就绪",
        model=settings.llm.chat_model,
        variants=len(models),
        thinking_default=settings.llm.thinking,
    )


def pick_model(state, enabled: bool, effort: str) -> BaseChatModel:
    # 参数可能来自老数据或前端脏值，统一收敛到这里，调用方不用判空
    if not enabled:
        return state.chat_models[("off", "high")]
    key = ("on", effort if effort in EFFORTS else "high")
    return state.chat_models.get(key, state.chat_models[("off", "high")])