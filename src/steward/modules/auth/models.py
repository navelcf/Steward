# 定义第一张业务表 users。继承 Day 2 的 Base 和两个时间戳 Mixin.
# 所以 created_at / updated_at 自动带上，不用重复写。

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, String, DateTime, Integer
# 大整数类型，8字节，+-9.2e+18，Integer：4字节，SmallInteger：2字节
# `SMALLINT` 是给「明确知道范围」的列用的，比如「评分 1~5」。
# PG 的 `BOOLEAN` 还额外接受 `'t'` / `'f'` / `'1'` / `'0'` / `'yes'` / `'no'`
# 但存进去后统一显示为 `true` / `false`。

from sqlalchemy.orm import Mapped, mapped_column

from steward.common.models import Base, CreatedAtMixin, UpdatedAtMixin


# 用户表；继承 Base 获得映射能力，继承两个 Mixin 自动带 created_at / updated_at。
# 密码只存哈希，字段名写 password_hash，时刻提醒自己不要存明文。
class User(Base, CreatedAtMixin, UpdatedAtMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # `autoincrement=True`
    # 这个参数是「让数据库自己往上涨」，不用你在 Python 里赋值。
    # 具体测试下来这个id很诡异，我第一条存进去，居然是4！
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    # `String(255)`：变长字符串，加一个长度上限
    # `unique=True` 这一列的值不能重复。
    # `index=True` 给这一列建一个索引。作用：查得快。
    password_hash: Mapped[str] = mapped_column(String(255))
    # argon2 的哈希串实测长度约 97 字符，`pbkdf2` 更长一些。255 给足余量。
    display_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # `nullable=True` → 告诉数据库「这列可以为空」
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")

    # 跨会话记忆总开关；默认关闭，用户主动开才召回与抽取
    memory_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    
    thinking_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    reasoning_effort: Mapped[str] = mapped_column(
        String(10), default="high", server_default="high", nullable=False
    )


# 注册验证码；只存哈希，不存明文。
# 继承 CreatedAtMixin 是为了「限流按时间窗口统计」和「取最新一条」，
# 不需要 updated_at，所以不继承 UpdatedAtMixin。
class EmailVerification(Base, CreatedAtMixin):
    __tablename__ = "email_verifications"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # 不 unique：同一个邮箱会有多条历史记录，靠 id 倒序取最新
    email: Mapped[str] = mapped_column(String(255), index=True)
    # 64 位十六进制，刚好是 sha256 的长度
    code_hash: Mapped[str] = mapped_column(String(64))
    # 以后加「改密码」「换邮箱」时复用这张表，不用再建一张
    purpose: Mapped[str] = mapped_column(String(20), default="register", server_default="register")
    # 错误次数；到上限就作废，必须重新发码
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # 用掉的时间；非空就代表这个码已经不能再用（防重放、防并发双花）
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # 请求来源 IP，用于限流；允许为空，因为本地调试可能拿不到
    request_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
