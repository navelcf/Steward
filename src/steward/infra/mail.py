# 邮件发送。业务层只调 send_verification_code，不关心 SMTP 细节。
from __future__ import annotations

from email.message import EmailMessage
from email.utils import formataddr, formatdate

import aiosmtplib

from steward.core.config import settings
from steward.core.logging import get_logger

logger = get_logger(__name__)


# 纯文本兜底：邮件客户端不渲染 HTML 时看这个。
def _text_body(code: str, ttl: int) -> str:
    return (
        f"你正在注册 Steward，验证码是：{code}\n\n"
        f"{ttl} 分钟内有效，请勿转发给他人。\n"
        f"如果不是你本人操作，忽略这封邮件即可。"
    )


# HTML 正文：用内联样式 + 不用外部 CSS，QQ 邮箱/网易邮箱才认。
def _html_body(code: str, ttl: int) -> str:
    return f"""\
<div style="margin:0;padding:32px 24px;background:#ffffff;">
  <div style="max-width:480px;margin:0 auto;font-family:-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;color:#111111;">
    <p style="margin:0 0 20px;font-size:15px;">你好，</p>
    <p style="margin:0 0 16px;font-size:14px;line-height:1.7;color:#333333;">
      你正在注册 Steward，本次验证码是：
    </p>
    <p style="margin:0 0 20px;font-size:32px;font-weight:700;letter-spacing:10px;color:#111111;">{code}</p>
    <p style="margin:0 0 8px;font-size:13px;line-height:1.7;color:#666666;">
      {ttl} 分钟内有效，请勿转发给他人。
    </p>
    <p style="margin:0 0 24px;font-size:13px;line-height:1.7;color:#666666;">
      如果不是你本人操作，忽略这封邮件即可。
    </p>
    <p style="margin:0;padding-top:16px;border-top:1px solid #eeeeee;font-size:12px;line-height:1.7;color:#999999;">
      此邮件由系统自动发送，请勿直接回复。
    </p>
  </div>
</div>"""


async def send_verification_code(to: str, code: str) -> None:
    ttl = settings.mail.code_ttl_minutes

    message = EmailMessage()
    # formataddr 会处理中文显示名的编码，别自己拼 "名字 <地址>"
    message["From"] = formataddr((settings.mail.from_name, settings.mail.from_addr))
    message["To"] = to
    # 标题里带验证码：手机通知栏能直接看到，少切一次 App
    message["Subject"] = f"【Steward】注册验证码 {code}"
    message["Date"] = formatdate(localtime=True)
    # 先纯文本，再挂 HTML：邮件客户端会优先显示 HTML，不支持就回落纯文本
    message.set_content(_text_body(code, ttl))
    message.add_alternative(_html_body(code, ttl), subtype="html")

    # 不要在这里 try/except 吞掉异常：调用方需要知道失败，才能删掉刚写的码
    await aiosmtplib.send(
        message,
        hostname=settings.mail.host,
        port=settings.mail.port,
        username=settings.mail.username,
        password=settings.mail.password,
        use_tls=settings.mail.use_tls,
        timeout=settings.mail.timeout,
    )

    # 只记收件人，绝不记验证码本身
    logger.info("验证码邮件已发出", to=to)
