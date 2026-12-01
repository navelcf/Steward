# 定义 HTTP 层的出入参形状。
# FastAPI 拿它做校验和序列化：请求体不合法直接 422，响应自动按 response_model 过滤字段。
# 出入参定义 / 接口契约

from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field

from typing import Literal


# 注册入参；密码长度在入口就卡住，别等写到库里才发现问题。
class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=64)
    display_name: str | None = None
    # 6 位数字；pattern 在入口就拦住 "12345" 和 "abcdef"，不让脏数据进业务层
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


# 登录入参；不限制长度上限之外的东西，避免泄露「什么样的密码算合法」。
class LoginIn(BaseModel):
    email: EmailStr
    password: str


# 登录出参；token_type 固定 bearer，前端拿去拼 Authorization 头。
class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"  # 大小写不管。小写也能切


# 用户出参。故意不含 password_hash —— 响应模型就是最后一道防泄露闸门。
# from_attributes 让 Pydantic 能从 ORM 对象（User）直接读属性，不用手工转字典。
class UserOut(BaseModel):
    id: int
    email: str
    display_name: str | None
    memory_enabled: bool          # 新增
    thinking_enabled: bool = False          # 新增
    reasoning_effort: str = "high"          # 新增

    model_config = {"from_attributes": True}


# 发码入参；turnstile_token 由前端 widget 产出，一次性
class SendCodeIn(BaseModel):
    email: EmailStr
    # 默认空字符串：关闭 Turnstile 时不传也能用，逻辑在 service 里判断
    turnstile_token: str = ""


# 发码出参：expires_in 给前端显示"5 分钟内有效"，
# resend_after 给前端做倒计时，避免两边各写死一个 60
class SendCodeOut(BaseModel):
    detail: str = "验证码已发送"
    expires_in: int
    resend_after: int


# 目前只有记忆开关；以后加别的偏好就往这里加字段
class UserSettingsIn(BaseModel):
    # 都为 None 表示不改，PATCH 只更新传了的字段
    memory_enabled: bool | None = None
    thinking_enabled: bool | None = None
    reasoning_effort: Literal["low", "high", "max"] | None = None



