# 把预设自带的 regex_scripts 用在"显示层"：原文不改，另存一份清洗结果。
#
# 只执行"纯文本"规则：删块、改标点、去八股。
# 跳过"卡片"规则（replaceString 是一大段 HTML）——那是酒馆的富文本美化，
# 我们渲染不了，硬跑只会把正文替换成标签。
# 为什么用 regex 而不是标准库 re：
# re 没有超时机制，一条灾难性回溯的正则能把整个事件循环卡死。regex 支持在匹配过程中中断，实测：
from __future__ import annotations

import re as std_re  # 只用来剥一次 HTML，不跑用户正则
from dataclasses import dataclass
from time import monotonic

import regex

from steward.core.logging import get_logger

logger = get_logger(__name__)

# ---- 安全阈值：任何一条不满足就跳过，不"尽力而为" ----
MAX_RULES = 20              # 单份预设最多执行多少条
MAX_PATTERN_CHARS = 500     # 正则本体长度
MAX_REPLACE_CHARS = 200     # 替换串长度；超过基本就是 HTML 卡片
MAX_TEXT_CHARS = 50_000     # 单条消息长度上限
PER_RULE_TIMEOUT = 0.05     # 单条 50ms
TOTAL_BUDGET = 0.30         # 整条消息总预算 300ms

# JS 正则的 flag；g / y 对我们没意义（sub 默认全部替换）
_JS_FLAGS = {
    "i": regex.IGNORECASE,
    "m": regex.MULTILINE,
    "s": regex.DOTALL,
    "x": regex.VERBOSE,
}


@dataclass(frozen=True)
class TextRule:
    name: str
    pattern: regex.Pattern
    replacement: str


def _parse_find(find: str) -> tuple[str, int] | None:
    """把 `/pattern/gi` 拆成 pattern + flags；没有斜杠就当裸 pattern。"""
    find = find.strip()
    if not find:
        return None
    if not (find.startswith("/") and find.rfind("/") > 0):
        return find, 0

    last = find.rfind("/")
    body = find[1:last]
    flags = 0
    for char in find[last + 1:]:
        flags |= _JS_FLAGS.get(char, 0)
    return body, flags


def _convert_replacement(replacement: str) -> str | None:
    """把 ST 的 `$1` / `$&` 转成 Python 的 `\\g<1>` / `\\g<0>`。

    含 `{{...}}` 宏的直接放弃：那是酒馆模板语法，我们没有对应实现。
    """
    if "{{" in replacement or "}}" in replacement:
        return None

    # 先把用户写死的反斜杠转义掉，免得被当成替换转义
    out = replacement.replace("\\", "\\\\")
    out = out.replace("$$", "\x00").replace("$&", r"\g<0>")

    def to_py(match: std_re.Match[str]) -> str:
        # 用函数返回而不是模板：避免 \g 被 re.sub 再解释一遍
        return "\\g<" + match.group(1) + ">"

    out = std_re.sub(r"\$(\d)", to_py, out)
    return out.replace("\x00", "$")


def collect_rules(raw_json: dict) -> list[TextRule]:
    """从预设的 extensions.regex_scripts 里筛出可执行的文本规则。"""
    scripts = ((raw_json or {}).get("extensions") or {}).get("regex_scripts") or []
    rules: list[TextRule] = []

    for script in scripts:
        if len(rules) >= MAX_RULES:
            break
        if not isinstance(script, dict) or script.get("disabled"):
            continue

        # placement: 1=用户输入, 2=AI 输出；只处理 AI 输出
        if 2 not in (script.get("placement") or []):
            continue
        # 只改 prompt 不改显示的，跳过
        if script.get("promptOnly") and not script.get("markdownOnly"):
            continue

        find = str(script.get("findRegex") or "")
        replacement = str(script.get("replaceString") or "")
        if not find or len(find) > MAX_PATTERN_CHARS:
            continue
        # 卡片类：替换串里有标签，或长到不像文本替换
        if "<" in replacement or len(replacement) > MAX_REPLACE_CHARS:
            continue

        parsed = _parse_find(find)
        if parsed is None:
            continue
        body, flags = parsed

        converted = _convert_replacement(replacement)
        if converted is None:
            continue

        try:
            pattern = regex.compile(body, flags)
        except regex.error:
            logger.warning("预设正则编译失败，跳过", rule=script.get("scriptName"))
            continue

        rules.append(
            TextRule(
                name=str(script.get("scriptName") or "未命名")[:40],
                pattern=pattern,
                replacement=converted,
            )
        )

    return rules


def clean_text(text: str, rules: list[TextRule]) -> str | None:
    """清洗一段文本；没有变化或无法处理时返回 None（调用方保留原文）。"""
    if not text or not rules or len(text) > MAX_TEXT_CHARS:
        return None

    out = text
    deadline = monotonic() + TOTAL_BUDGET

    for rule in rules:
        if monotonic() > deadline:
            logger.warning("预设正则总耗时超限，剩余规则跳过")
            break
        try:
            out = rule.pattern.sub(rule.replacement, out, timeout=PER_RULE_TIMEOUT)
        except TimeoutError:
            # ReDoS 被打断：这条不生效，继续下一条
            logger.warning("预设正则执行超时，跳过", rule=rule.name)
            continue
        except Exception:
            logger.exception("预设正则执行失败，跳过", rule=rule.name)
            continue

    if out == text:
        return None

    # 双保险：替换串万一带了标签，最后再剥一次（只剥 200 字以内的）
    out = std_re.sub(r"<[^>]{0,200}>", "", out).strip()
    return out or None