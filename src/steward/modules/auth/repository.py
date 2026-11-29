# 只做数据访问
# 也就是往user表里搬运东西，只做处理，理论上处理应该在service层通过校验之类的
from __future__ import annotations

from sqlalchemy import select, update, func
from sqlalchemy.ext.asyncio import AsyncSession

from steward.modules.auth.models import User, EmailVerification

from datetime import datetime
from sqlalchemy import delete as sa_delete


# 只负责把 User 表的数据搬进搬出，不做任何业务判断（不判断「是否已注册」、不校验密码）。
class UserRepository:
    def __init__(self, session: AsyncSession) -> None:  # 一条Session连接
        self.session = session

    # 按邮箱查；where 由 SQLAlchemy 参数化绑定，杜绝 SQL 注入。
    async def get_by_email(self, email: str) -> User | None:
        return await self.session.scalar(select(User).where(User.email == email))
        # `scalar` 是「执行 + 只取第一个结果」的合体
        # 写的时候不是SQL，是一个 Python 对象（`Select`）。
        # 只有在执行的那一刻（`scalar`/`execute`），SQLAlchemy 才把它编译成真正的SQL字符串发出去。
        # 能这么写最根本还是因为User(Base, CreatedAtMixin, UpdatedAtMixin)继承了Base，获得了orm能力

    # 只 flush 拿回自增 id，不 commit —— 事务边界交给 service 统一控制。
    async def create(self, email: str, password_hash: str, display_name: str | None) -> User:
        user = User(email=email, password_hash=password_hash, display_name=display_name)
        self.session.add(user)  # 登记，不发 SQL
        # async_sessionmaker(bind=engine, autoflush=False, ...)显式关掉了 autoflush
        await self.session.flush()  # 发 INSERT，我要获得自增 id，才能签发token！
        await self.session.refresh(user)  # 没啥用，可以删掉
        return user


# 验证码表的数据访问。不做「码对不对」的判断，那是 service 的事。
class EmailCodeRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # 取最新一条。校验永远只看最新，所以用户重新获取后旧码自动失效。
    async def latest(self, email: str, purpose: str = "register") -> EmailVerification | None:
        stmt = (
            select(EmailVerification)
            .where(
                EmailVerification.email == email,
                EmailVerification.purpose == purpose,
            )
            .order_by(EmailVerification.id.desc())
            .limit(1)
        )
        return await self.session.scalar(stmt)

    # 按时间窗口计数，用于限流。email 和 ip 二选一或都给。
    async def count_since(
        self,
        since: datetime,
        *,
        email: str | None = None,
        ip: str | None = None,
    ) -> int:
        stmt = select(func.count()).select_from(EmailVerification).where(EmailVerification.created_at >= since)
        if email is not None:
            stmt = stmt.where(EmailVerification.email == email)
        if ip is not None:
            stmt = stmt.where(EmailVerification.request_ip == ip)
        return int(await self.session.scalar(stmt) or 0)

    # 只 flush 拿 id，事务边界由 service 控制（和 UserRepository.create 一致）
    async def add(
        self,
        *,
        email: str,
        code_hash: str,
        expires_at: datetime,
        request_ip: str | None,
    ) -> EmailVerification:
        row = EmailVerification(
            email=email,
            code_hash=code_hash,
            expires_at=expires_at,
            request_ip=request_ip,
        )
        self.session.add(row)
        await self.session.flush()
        return row

    # 发信失败时把这条记录删掉，否则用户会被 60 秒冷却白等
    async def remove(self, code_id: int) -> None:
        await self.session.execute(sa_delete(EmailVerification).where(EmailVerification.id == code_id))

    # CAS：只有 consumed_at 还是 NULL 才能标记成功。
    # 两个请求同时拿同一个码来注册，只有一个能 rowcount == 1。
    async def consume(self, code_id: int, now: datetime) -> bool:
        stmt = (
            update(EmailVerification)
            .where(
                EmailVerification.id == code_id,
                EmailVerification.consumed_at.is_(None),
            )
            .values(consumed_at=now)
        )
        result = await self.session.execute(stmt)
        return result.rowcount == 1
