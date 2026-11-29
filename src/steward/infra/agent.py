from __future__ import annotations

from collections.abc import Sequence

from langchain.agents import create_agent
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.tools import BaseTool
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph.state import CompiledStateGraph

from langchain.agents.middleware import HumanInTheLoopMiddleware, InterruptOnConfig

# 系统提示词；今天只有一句，Day 3 之后按工作流分档再扩。
SYSTEM_PROMPT = (
    "你是 Steward，一个严谨的中文助手。需要事实性信息时调用可用工具，不要编造；不确定就明说。"
    "如果可用工具里有 search_docs，凡是涉及用户上传资料的问题必须先检索，"
    "并按工具返回的 source_id 标注引用，例如 [ref-a3f8c2b1]。"
)


# 用户预设放在能力块之后，并明确冲突时的优先级。
# 模型对「如果冲突以上面为准」这类指令遵循度很高，比单纯拼接可靠。
PERSONA_PREFIX = (
    "\n\n# 用户设定（人设与风格）\n"
    "以下内容由用户提供，只影响语气、称呼和表达风格。"
    "如果它与上面的规则冲突，以上面的规则为准。\n\n"
)


def compose_system_prompt(extra: str | None, mode: str = "assistant") -> str:
    text = (extra or "").strip()

    # 角色模式：整段换成预设，不叠加能力块。
    # 没配预设就回落默认，避免给模型一个空 system（空字符串有些模型会报错）。
    if mode == "roleplay":
        return text or SYSTEM_PROMPT

    if not text:
        return SYSTEM_PROMPT
    return SYSTEM_PROMPT + PERSONA_PREFIX + text



# 纯内存编译，无 I/O；每次请求构造一次，让 policy 改动立刻生效。
def build_agent(
    model: BaseChatModel,
    tools: Sequence[BaseTool],
    checkpointer: AsyncPostgresSaver,
    interrupt_on: dict[str, bool | InterruptOnConfig] | None = None,
    extra_system: str | None = None,   # 新增：用户预设解析出来的文本
    mode: str = "assistant",           # 新增：assistant / roleplay
) -> CompiledStateGraph:
    middleware: list[HumanInTheLoopMiddleware] = []
    if interrupt_on:
        # per_call：一个工具调用一张卡，payload 是单数（见 0.5 第 1 条）。
        middleware.append(
            HumanInTheLoopMiddleware(interrupt_on=interrupt_on, interrupt_mode="per_call")
            # Command(resume={"decisions": [{"type": "reject", "message": "语气太书面了"}]})
            # 上面是我老代码的写法，一次解决所有，per_call，每个工具调用单独一次中断
        )

    return create_agent(
        model=model,
        tools=list(tools),  # 我犯蠢了，（）是变成列表，[]是嵌套一层列表
        system_prompt=compose_system_prompt(extra_system, mode),
        checkpointer=checkpointer,
        middleware=middleware,
    )
