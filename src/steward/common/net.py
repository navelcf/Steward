# 从请求头里取真实客户端 IP。链路：浏览器 → Cloudflare → nginx → uvicorn。
from __future__ import annotations

from fastapi import Request


def client_ip(request: Request) -> str | None:
    # Cloudflare 会用真实客户端 IP 覆盖这个头，源站只接受 CF 回源时最可信
    cf_ip = request.headers.get("cf-connecting-ip")
    if cf_ip:
        return cf_ip.strip()

    # nginx 的 $proxy_add_x_forwarded_for 是「客户端自带的值 + 真实对端」，
    # 所以第一个是最初的客户端，后面的是各级代理
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first

    return request.client.host if request.client is not None else None
