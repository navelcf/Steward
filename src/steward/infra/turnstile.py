# Cloudflare Turnstile 服务端校验。
# 只做一件事：拿前端产出的 token 去换一次判定。
from __future__ import annotations

import httpx

from steward.core.config import settings
from steward.core.logging import get_logger

logger = get_logger(__name__)


async def verify_turnstile(token: str | None, remote_ip: str | None = None) -> bool:
    # 关掉开关时直接放过，便于本地不配密钥也能开发
    if not settings.turnstile.enabled:
        return True

    if not token:
        logger.warning("Turnstile 缺少 token", ip=remote_ip)
        return False

    payload = {
        "secret": settings.turnstile.secret_key,
        "response": token,
    }
    # 可选：把客户端 IP 报过去，Cloudflare 会比对「解题的 IP」和「用 token 的 IP」
    if remote_ip:
        payload["remoteip"] = remote_ip

    try:
        async with httpx.AsyncClient(timeout=settings.turnstile.timeout) as client:
            resp = await client.post(settings.turnstile.verify_url, data=payload)
    except Exception:
        # 超时、DNS 挂、Cloudflare 抖动：一律拒绝。
        # 人机验证挂了就"人人放行"，等于没做。
        logger.exception("Turnstile 请求失败", ip=remote_ip)
        return False

    # 密钥写错时 Cloudflare 返回 400，不会给你一个带 success=false 的 JSON。
    # 把响应体记下来，否则线上只能靠猜。
    if resp.status_code >= 400:
        logger.error(
            "Turnstile 返回异常状态，检查密钥是否有效",
            status=resp.status_code,
            body=resp.text[:200],
        )
        return False

    try:
        data = resp.json()
    except ValueError:
        logger.error("Turnstile 返回了非 JSON", body=resp.text[:200])
        return False

    if not data.get("success"):
        # error-codes 是关键信息：invalid-input-secret / timeout-or-duplicate / ...
        logger.warning("Turnstile 校验未通过", codes=data.get("error-codes"), ip=remote_ip)
        return False

    # action 校验：防止以后登录页也接 Turnstile 时，两边的 token 互相串用。
    # 测试密钥不返回 action，所以只在返回了 action 的情况下比对。
    expected = settings.turnstile.expected_action
    action = data.get("action")
    if expected and action and action != expected:
        logger.warning("Turnstile action 不匹配", expected=expected, got=action)
        return False

    return True