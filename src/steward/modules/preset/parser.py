# 预设解析器
# 解析酒馆（SillyTavern）的 Chat Completion 预设 JSON。
# 只取系统提示词，不处理世界书、角色卡、深度注入。

from __future__ import annotations

import json
from dataclasses import dataclass, field

# 解析后的提示词上限；超了直接拒绝，不静默截断。
# 真实重设定预设普遍 1.5-3 万字，所以给到 32000。
MAX_PRESET_CHARS = 32000


# 预设内容不合法时抛这个；router 统一转 400。
class PresetError(Exception):
    pass


@dataclass(frozen=True)
class PresetBlock:
    # 保留 identifier 和 name，前端可以展示「用了哪几条」
    identifier: str
    name: str
    content: str
    # 预设里的默认状态（prompt_order 的 enabled）
    default_enabled: bool = True
    # 套上用户 overrides 之后的实际状态
    enabled: bool = True


@dataclass(frozen=True)
class ParsedPreset:
    text: str
    blocks: list[PresetBlock]
    # 跳过了什么、为什么；返回给前端，用户才知道自己的预设为什么"少了几条"
    skipped: list[str] = field(default_factory=list)


# 主入口：原始 JSON 字符串 -> 解析结果
def parse_preset(raw: str, overrides: dict[str, bool] | None = None) -> ParsedPreset:
    overrides = overrides or {}
    # Windows 下用记事本另存的文件可能带 BOM，json.loads 会直接报错
    text = raw.lstrip("\ufeff").strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise PresetError(f"不是合法的 JSON：第 {exc.lineno} 行 {exc.msg}") from exc

    if not isinstance(data, dict):
        raise PresetError("预设根节点必须是 JSON 对象")

    prompts = data.get("prompts")
    if not isinstance(prompts, list) or not prompts:
        raise PresetError("预设里没有 prompts 数组，可能不是酒馆的 Chat Completion 预设")

    # identifier -> 条目；后面的顺序由 prompt_order 决定
    by_id: dict[str, dict] = {}
    for item in prompts:
        if isinstance(item, dict) and isinstance(item.get("identifier"), str):
            by_id[item["identifier"]] = item

    blocks: list[PresetBlock] = []
    skipped: list[str] = []

    for identifier, preset_enabled in _read_order(data, prompts):
        item = by_id.get(identifier)
        if item is None:
            continue

        # 用条目名做提示，不要用 identifier：冻结提示里出现的是一串 UUID，用户看不懂
        label = str(item.get("name") or identifier)
        
        if item.get("marker"):
            # 世界书、角色卡、聊天记录等占位符，正文由酒馆运行时填
            skipped.append(f"{label}（占位符，需要角色卡/世界书）")
            continue

        content = str(item.get("content") or "").strip()
        if not content:
            skipped.append(f"{label}（内容为空）")
            continue

        # 用 role 判断，不要用 system_prompt（见教程 0.2）：
        # 真实预设里大量系统提示词条目的 system_prompt 是 false。
        # 收 system + user：酒馆里常把指令以 user 身份注入，模型遵循度更高。
        # 只排除 assistant——那是「伪助手锚」，拼进去会让模型以为自己已经答过一轮。
        # role 缺失时按 system 处理，兼容老版本导出的文件。
        role = str(item.get("role") or "system").lower()
        if role not in ("system", "user"):
            skipped.append(f"{label}（role={role}，是伪助手锚点）")
            continue

        # 用户覆盖优先；没覆盖就跟随预设
        effective = overrides.get(identifier, preset_enabled)


        blocks.append(
            PresetBlock(
                identifier=identifier,
                name=str(item.get("name") or identifier),
                content=_expand(content),
                default_enabled=preset_enabled,
                enabled=effective,
                
            )
        )

    if not blocks:
        raise PresetError(
            "没解析出任何系统提示词：这个预设的内容可能全是角色卡占位符，"
            "或者所有条目都被关掉了"
        )

    kept = [block for block in blocks if block.enabled]
    if not kept:
        # 允许关到只剩一条，但不允许全关：空 system 等于没有预设
        raise PresetError("至少要保留一条条目，全部关闭等于没启用预设")
        

    merged = "\n\n".join(block.content for block in blocks).strip()
    if len(merged) > MAX_PRESET_CHARS:
        raise PresetError(
            f"解析后的提示词有 {len(merged)} 字，超过上限 {MAX_PRESET_CHARS}，请先精简再导入"
        )

    return ParsedPreset(text=merged, blocks=blocks, skipped=skipped)


# 读 prompt_order：优先用启用状态，没有就退回 prompts 原顺序（默认全开）。
def _read_order(data: dict, prompts: list) -> list[tuple[str, bool]]:
    order = data.get("prompt_order")
    if isinstance(order, list) and order:
        first = order[0]
        items = first.get("order") if isinstance(first, dict) else None
        if isinstance(items, list):
            result: list[tuple[str, bool]] = []
            for item in items:
                if isinstance(item, dict) and isinstance(item.get("identifier"), str):
                    result.append((item["identifier"], item.get("enabled", True) is not False))
            if result:
                return result

    # 没有 prompt_order 的老格式 / 手写 json
    return [
        (item["identifier"], True)
        for item in prompts
        if isinstance(item, dict) and isinstance(item.get("identifier"), str)
    ]


# 三个已知宏；其余宏保持原样，见教程第 2 节
def _expand(text: str) -> str:
    return (
        text.replace("{{char}}", "Steward")
        .replace("{{user}}", "用户")
        .replace("{{original}}", "")
    )