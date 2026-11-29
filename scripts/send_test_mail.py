# send_test_mail.py# 一次性连通性测试：验证 SMTP 配置对不对。验证完可以删掉这个文件。
# 账号密码从环境变量读，不写死在代码里。
import asyncio
import os
import sys
from email.message import EmailMessage

import aiosmtplib


async def main() -> None:
    if len(sys.argv) < 2:
        print("用法：uv run python scripts/send_test_mail.py 你的邮箱@qq.com")
        raise SystemExit(1)

    to = sys.argv[1]
    sender = os.environ["SMTP_USER"]

    message = EmailMessage()
    message["From"] = sender
    message["To"] = to
    message["Subject"] = "Steward SMTP 连通性测试"
    message.set_content("如果你看到这封邮件，说明 SMTP 配置是对的。")

    await aiosmtplib.send(
        message,
        hostname="smtpdm.aliyun.com",
        port=465,
        username=sender,
        password=os.environ["SMTP_PASSWORD"],
        use_tls=True,       # 465 端口是「连上就 TLS」，不是先明文再升级
        timeout=10,
    )
    print("发送成功，去收件箱看看（也在垃圾箱里找一下）")


asyncio.run(main())