# 只做业务判断

from __future__ import annotations

from sqlalchemy.exc import IntegrityError

# `IntegrityError` 是 SQLAlchemy 的一个异常类，含义是「数据库的完整性约束被违反了」。
from sqlalchemy.ext.asyncio import AsyncSession

from steward.modules.auth.models import User
from steward.modules.auth.repository import UserRepository, EmailCodeRepository  # 看邮箱是否注册
from steward.modules.auth.schemas import RegisterIn, UserSettingsIn  # 注册接口契约
from steward.modules.auth.security import (
    create_access_token,
    hash_password,
    verify_password,
    generate_code,
    hash_code,
    verify_code,
)

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from steward.core.config import settings
from steward.core.logging import get_logger
from steward.infra.mail import send_verification_code

from steward.infra.turnstile import verify_turnstile


# 业务异常；router 捕获后转成 HTTP 状态码，service 自己不碰 HTTPException。
class AuthError(Exception):
    pass


# 限流单独一种异常：router 要靠它翻译成 429，而不是 400。
class RateLimitError(AuthError):
    pass


logger = get_logger(__name__)


# 发码成功后返回给 router 的东西。用 dataclass 而不是 dict：
# 拼错字段名时会立刻报错，dict 会安静地返回 None。
@dataclass(frozen=True)
class CodeIssued:
    expires_in: int
    resend_after: int


MAX_CODE_ATTEMPTS = 5  # 一个码最多错 5 次
EMAIL_HOURLY_LIMIT = 5  # 一个邮箱一小时最多发 5 封
IP_HOURLY_LIMIT = 10  # 一个 IP 一小时最多发 10 封


class AuthService:
    def __init__(self, session: AsyncSession) -> None:
        self.repo = UserRepository(session)  # UserRepository对象
        self.session = session
        self.codes = EmailCodeRepository(session)


    # 在 register 之前插入发码方法：
    # 发注册验证码。顺序是「先查后写再发信」，每一步失败都往前退干净。
    async def send_register_code(
        self,
        email: str,
        ip: str | None = None,
        turnstile_token: str = "",
    ) -> CodeIssued:
        # ① 已注册：本地一次查询，最便宜，先挡掉一批
        if await self.repo.get_by_email(email) is not None:
            raise AuthError("该邮箱已注册，请直接登录")

        now = datetime.now(UTC)

        # ② 60 秒冷却
        last = await self.codes.latest(email)
        if last is not None:
            elapsed = (now - last.created_at).total_seconds()
            if elapsed < settings.mail.resend_seconds:
                wait = int(settings.mail.resend_seconds - elapsed) + 1
                raise RateLimitError(f"发送太频繁，请 {wait} 秒后再试")

        # ③ 小时配额
        hour_ago = now - timedelta(hours=1)
        if await self.codes.count_since(hour_ago, email=email) >= EMAIL_HOURLY_LIMIT:
            raise RateLimitError("该邮箱一小时内获取次数过多，请稍后再试")
        if ip is not None and await self.codes.count_since(hour_ago, ip=ip) >= IP_HOURLY_LIMIT:
            raise RateLimitError("请求过于频繁，请稍后再试")

        # ④ 人机验证：放在「真要发信」之前的最后一道
        # token 是一次性的，越早校验越容易白烧——用户因为"已注册/太频繁"被拒时
        # 不该浪费一次人机验证。真正要保护的是发信这个动作。
        if not await verify_turnstile(turnstile_token, ip):
            raise AuthError("人机验证未通过，请刷新页面重试")

        code = generate_code()
        row = await self.codes.add(
            email=email,
            code_hash=hash_code(email, code),
            expires_at=now + timedelta(minutes=settings.mail.code_ttl_minutes),
            request_ip=ip,
        )
        # 必须先 commit 再发信（理由见 P3-第2份教程）
        await self.session.commit()

        try:
            await send_verification_code(email, code)
        except Exception as exc:
            await self.codes.remove(row.id)
            await self.session.commit()
            logger.warning("验证码邮件发送失败", to=email, error=str(exc))
            raise AuthError("验证码邮件发送失败，请稍后再试") from exc

        return CodeIssued(
            expires_in=settings.mail.code_ttl_minutes * 60,
            resend_after=settings.mail.resend_seconds,
        )


    # 注册：查重 -> 校验验证码 -> 哈希密码 -> 落库。
    async def register(self, body: RegisterIn) -> User:
        email = str(body.email)

        if await self.repo.get_by_email(email) is not None:
            raise AuthError("邮箱已注册")

        # 校验放在建用户之前：码不对就不该碰 users 表
        await self._consume_code(email, body.code)

        try:
            # try 必须把 create 也包进来：create 内部会 flush，
            # 唯一约束在 flush 那一刻就炸，等不到 commit。
            # 原来的写法只包了 commit，并发时 IntegrityError 会直接冒成 500。
            user = await self.repo.create(
                email=email,
                password_hash=hash_password(body.password),
                display_name=body.display_name,
            )
            # 这次 commit 同时提交两件事：users 的 INSERT 和验证码的 consumed_at。
            # 同一个事务，要么都成，要么都回滚 —— 不会出现「码用掉了但账号没建成」。
            await self.session.commit()
        except IntegrityError as exc:
            # 并发注册同一个邮箱时唯一约束会在这里炸；回滚会顺带撤销 consumed_at
            await self.session.rollback()
            raise AuthError("邮箱已注册") from exc
        return user

    # 登录：失败信息统一，不区分「用户不存在」和「密码错误」，避免枚举账号。
    # 这考虑地也太细致了！！但是枚举出注册邮箱貌似也没什么用吧
    async def login(self, email: str, password: str) -> str:
        user = await self.repo.get_by_email(email)
        if user is None or not verify_password(password, user.password_hash):
            raise AuthError("邮箱或密码错误")
        if not user.is_active:
            raise AuthError("用户已禁用")
        return create_access_token(user.id)

    # 校验并消费验证码。顺序不能乱：先看有没有，再看能不能用，最后才比对。
    async def _consume_code(self, email: str, code: str) -> None:
        now = datetime.now(UTC)
        row = await self.codes.latest(email)

        if row is None:
            raise AuthError("请先获取邮箱验证码")
        if row.consumed_at is not None:
            raise AuthError("验证码已使用，请重新获取")
        if row.expires_at <= now:
            raise AuthError("验证码已过期，请重新获取")
        if row.attempts >= MAX_CODE_ATTEMPTS:
            raise AuthError("验证码错误次数过多，请重新获取")

        if not verify_code(email, code, row.code_hash):
            # 关键：错误次数必须立刻 commit 再抛异常。
            # 如果直接 raise，FastAPI 的依赖清理会回滚这个 Session，
            # attempts 白加，攻击者可以无限试 —— 这是最容易漏的一个坑。
            attempts = row.attempts + 1
            row.attempts = attempts
            await self.session.commit()

            left = MAX_CODE_ATTEMPTS - attempts
            if left > 0:
                raise AuthError(f"验证码错误，还可以尝试 {left} 次")
            raise AuthError("验证码错误次数过多，请重新获取")

        # 到这一步码是对的，用 CAS 标记已消费。
        # 这一步不 commit，和后面的 INSERT users 共用一个事务。
        if not await self.codes.consume(row.id, now):
            raise AuthError("验证码已使用，请重新获取")


    # 改用户偏好；只允许改白名单里的字段
    async def update_settings(self, user: User, body: UserSettingsIn) -> User:
        if body.memory_enabled is not None:
            user.memory_enabled = body.memory_enabled
        if body.thinking_enabled is not None:
            user.thinking_enabled = body.thinking_enabled
        if body.reasoning_effort is not None:
            user.reasoning_effort = body.reasoning_effort
        await self.session.commit()
        # 注意这里必须 refresh，否则返回的 user 还是旧数据，会过期
        await self.session.refresh(user)
        return user
