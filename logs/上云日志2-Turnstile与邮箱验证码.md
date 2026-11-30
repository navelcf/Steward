# 上云日志 2 · Turnstile + 邮箱验证码 + 酒馆预设

> 时间：2026-11-30 03:50 ~ 04:00（CST）
> 方式：**文件同步**（云端不是 git 仓库）
> 结果：一次成功，8 步全绿，3 个探针通过
> 备份：`/opt/backup/20261130-0350/`

---

## 0. 这次到底做了什么

不是"重新部署"，是**增量更新**。把本地 3 个提交的代码一次性推到云端：

| 提交 | 内容 |
|---|---|
| `970bfb1` | 邮箱验证码注册 |
| `4318845` | 酒馆预设与角色模式 |
| `d2b0258` | Cloudflare Turnstile 保护发码 |

同时补了 4 样东西：

| 补什么 | 数量 |
|---|---|
| 已有表的新列 | 2（`chat_threads.preset_id` / `prompt_mode`） |
| 新表 | 2（`email_verifications` / `prompt_presets`，`create_all` 自动建） |
| 后端 `.env` 键 | 14（SMTP/MAIL 10 个 + TURNSTILE 4 个） |
| 前端构建变量 | 1（`NEXT_PUBLIC_TURNSTILE_SITE_KEY`） |

---

## 1. 部署前盘点（这一步决定后面所有顺序）

### 1.1 本地 git

```
git status --short          → 空（干净）
git status -sb              → ## main...origin/main [ahead 1]
git log origin/main -1      → 4318845（远端停在这里）
```

**注意：`d2b0258` 还没 push。** 云端虽然不靠 git，但 GitHub 是唯一版本记录，收尾必须补 push。

### 1.2 云端真实状态

```
cd /opt/steward && git log     → fatal: not a git repository     ← 关键
systemctl is-active ...        → 四个服务全 active
```

云端文件缺失清单：

```
[缺] src/steward/infra/mail.py
[缺] src/steward/infra/turnstile.py
[缺] src/steward/common/net.py
[缺] src/steward/modules/preset/
```

云端 `.env` 键名里：**没有 `SMTP_*`、`MAIL_*`、`TURNSTILE_*`**。
云端 `frontend/.env.production`：只有 `NEXT_PUBLIC_API_BASE=`。
云端 `pyproject.toml`：没有 `httpx`。

### 1.3 数据库差异（最关键）

| 项 | 本地 | 云端 |
|---|---|---|
| 表数量 | 17 | 15 |
| 缺的表 | — | `email_verifications`、`prompt_presets` |
| `chat_threads` 列数 | 8 | 6（缺 `preset_id`、`prompt_mode`） |

**结论：**

- 新表 → `Base.metadata.create_all` 启动时自动建，不用管
- **已有表的新列 → `create_all` 不会补！** 必须手动 `ALTER TABLE`

为什么顺序不能反：

```
代码里 ChatThread 有 preset_id 字段
        ↓
任何 SELECT 都会带上 preset_id
        ↓
表里没有这一列 → UndefinedColumn → 所有会话接口 500
        ↓
而服务是 Restart=always，会一直重启失败
```

所以：**先 ALTER，再传代码，再重启。**

---

## 2. 三个坑（下次一定会再遇到）

### 坑 1：云端不是 git 仓库

```
fatal: not a git repository (or any of the parent directories): .git
```

说明 `/opt/steward` 是 scp/tar 传上去的，不是 clone。
→ 部署方式只能是**打包 + scp + 解压**，不能用 `git pull`。

### 坑 2：`chat_threads` 缺列

见 1.3。云端原来只有：

```
id | user_id | title | active_workflow | created_at | updated_at
```

本地多了：

```
preset_id     | bigint                      | 可空
prompt_mode   | varchar(20) NOT NULL DEFAULT 'assistant'
```

### 坑 3：云端 `.env` 是 CRLF

`grep -c $'\r' .env` → 51 行含 CR。

风险：`\r` 会被某些工具当成值的一部分（`docker compose` 会，`python-dotenv` 会 strip）。

**本次顺手清了：**

```bash
sed -i 's/\r$//' .env
```

清理后 67 行、0 个 CR。清理前已备份 `.env.bak`。

> 教训：以后往 `.env` 追加内容，一定要用 **LF** 写入，别用 PowerShell 的 `Set-Content`（默认 CRLF）。
> 本次生成增量文件用的是 `[IO.File]::WriteAllText(..., UTF8Encoding($false))`，无 BOM、纯 LF。

---

## 3. 八步操作（完整可复用）

### 第 0 步：备份（不可跳过）

```bash
cd /opt/steward
D=/opt/backup/$(date +%Y%m%d-%H%M)
mkdir -p "$D"

# 数据库
docker compose exec -T postgres pg_dump -U steward -d steward -Fc > "$D/steward.dump"

# .env
cp .env "$D/.env.bak"

# 代码
tar --exclude="__pycache__" -czf "$D/code-before.tar.gz" \
    src pyproject.toml uv.lock frontend/app frontend/components frontend/lib
```

本次产出：`steward.dump 202K`、`.env.bak 1.4K`、`code-before.tar.gz 356K`。

### 第 1 步：给已有表加列

```bash
docker compose exec -T postgres psql -U steward -d steward -c "
ALTER TABLE chat_threads
  ADD COLUMN IF NOT EXISTS preset_id bigint,
  ADD COLUMN IF NOT EXISTS prompt_mode varchar(20) NOT NULL DEFAULT 'assistant';
"
```

`IF NOT EXISTS` 保证重复执行不报错。
加带默认值的 NOT NULL 列，PG 11+ 是瞬间完成的，不重写表。

### 第 2 步：打包 + 上传 + 解压

本地（PowerShell）：

```powershell
cd E:\Steward
$tar = "$env:TEMP\steward-update.tar.gz"
tar --exclude="__pycache__" -czf $tar src pyproject.toml uv.lock frontend/app frontend/components frontend/lib

$key = "$env:USERPROFILE\.ssh\steward_rsa"
scp -i $key $tar root@47.114.112.71:/tmp/steward-update.tar.gz
```

云端：

```bash
cd /opt/steward
tar -xzf /tmp/steward-update.tar.gz
```

本次包大小 **374 KB**。

**禁传清单（永远别进包）：**

```
.env
frontend/.env.production
frontend/.next/
frontend/node_modules/
.venv/
volumes/
storage/
docker-compose.yml
```

### 第 3 步：补 `.env`（14 个键）

本地生成增量文件（**必须 LF**）：

```powershell
$lines = Get-Content .env -Encoding UTF8 | Where-Object { $_ -match '^(SMTP_|MAIL_|TURNSTILE_)' }
$content = "`n# ===== 增量 =====`n" + ($lines -join "`n") + "`n"
[IO.File]::WriteAllText("$env:TEMP\env-add.txt", $content, (New-Object System.Text.UTF8Encoding $false))
```

云端追加：

```bash
cat /tmp/env-add.txt >> /opt/steward/.env
rm -f /tmp/env-add.txt
```

14 个键：

```
SMTP_HOST  SMTP_PORT  SMTP_USER  SMTP_PASSWORD  SMTP_USE_TLS  SMTP_TIMEOUT
MAIL_FROM  MAIL_FROM_NAME  MAIL_CODE_TTL_MINUTES  MAIL_RESEND_SECONDS
TURNSTILE_ENABLED  TURNSTILE_SECRET_KEY  TURNSTILE_TIMEOUT  TURNSTILE_ACTION
```

### 第 4 步：装依赖

```bash
cd /opt/steward
/root/.local/bin/uv sync
```

结果：`+ aiosmtplib==5.1.3`，`～ steward==0.1.0` 重建。
（`httpx` 由 langchain-openai 间接带入，已在 109 个包里。）

### 第 5 步：前端构建变量

```bash
cd /opt/steward/frontend
printf "NEXT_PUBLIC_TURNSTILE_SITE_KEY=0x4AAAAAAGYp_sI9Sxya3PAN\n" >> .env.production
cat .env.production
# NEXT_PUBLIC_API_BASE=
# NEXT_PUBLIC_TURNSTILE_SITE_KEY=0x4AAAAAAGYp_sI9Sxya3PAN
```

**`NEXT_PUBLIC_*` 是构建期内联的**，改了必须全量重建，否则页面里还是旧值。

### 第 6 步：停服务 + 清缓存 + 重建

```bash
cd /opt/steward/frontend
systemctl stop steward-frontend
rm -rf .next
npm run build
```

本次耗时 **2 分 13 秒**，输出：

```
✓ Compiled successfully in 60s
✓ Finished TypeScript in 62s
✓ Generating static pages (6/6)
```

内存只有 1.7G，build 前可用 721M + 2G swap，扛住了。

### 第 7 步：重启后端

```bash
systemctl restart steward-backend
sleep 10
systemctl is-active steward-backend
tail -40 /opt/steward/uvicorn.log
```

期望看到：

```
应用启动                      app=Steward port=8001
数据库连接池初始化成功           database=steward host=127.0.0.1 pool_size=5
待建表  tables=[..., 'email_verifications', 'prompt_presets']
数据表已就绪 tables=[..., 'email_verifications', ..., 'prompt_presets', ...]
Checkpointer 就绪
工具注册表就绪                  total=3
模型客户端就绪                  model=deepseek-flash
Milvus 客户端就绪
Application startup complete.
```

**注意：后端日志不在 journald，在 `/opt/steward/uvicorn.log`。**
`journalctl -u steward-backend` 只看得到 systemd 自己的启动/停止记录。

### 第 8 步：启动前端 + 验证

```bash
systemctl start steward-frontend
sleep 4

curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:3100/login          # 200
curl -s -o /dev/null -w "%{http_code}\n" https://thestewardly.com/login       # 200
curl -s http://127.0.0.1:8001/health                                          # {"status":"ok"}

# sitekey 是否内联进产物
grep -rl "0x4AAAAAAGYp_sI9Sxya3PAN" frontend/.next/static | wc -l             # ≥1
```

四个服务：`steward-backend / steward-frontend / cloudflared / nginx` 全 active。

---

## 4. 验收

### 4.1 接口级（服务器上跑，不消耗邮件额度）

```bash
# ① 发码不带 token → 应 400
curl -s -X POST http://127.0.0.1:8001/api/v1/auth/email-code \
  -H "Content-Type: application/json" \
  -d '{"email":"probe-1@example.com"}'
# {"detail":"人机验证未通过，请刷新页面重试"}

# ② 发码带假 token → 应 400（证明真 secret 会拒绝，不是永远通过）
curl -s -X POST http://127.0.0.1:8001/api/v1/auth/email-code \
  -H "Content-Type: application/json" \
  -d '{"email":"probe-2@example.com","turnstile_token":"fake-token-123"}'
# {"detail":"人机验证未通过，请刷新页面重试"}

# ③ 注册不带 token → 应走到"请先获取验证码"（证明注册没被堵）
curl -s -X POST http://127.0.0.1:8001/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"probe-3@example.com","password":"12345678","code":"123456"}'
# {"detail":"请先获取邮箱验证码"}
```

三条全部符合预期。

### 4.2 浏览器级（人工）

```
无痕窗口（Ctrl+Shift+N）
→ https://thestewardly.com/login
→ 切「注册」→ 等 1~2 秒看 Turnstile
→ 填真实邮箱 → 获取验证码
→ 收信 → 填码 + 密码 → 注册
```

**必须用无痕**：普通窗口的浏览器扩展会拦 `challenges.cloudflare.com` 的 iframe，
表现为 widget 卡在"正在验证"然后消失。这是本地/线上都会发生的，不是代码问题。

---

## 5. 遗留项

| # | 事项 | 状态 | 说明 |
|---|---|---|---|
| 1 | `git push` | ❌ 待做 | 本地 ahead 1（`d2b0258`），必须推到 GitHub |
| 2 | `.env` 里 `RAG_FINALLY_K` 拼写 | ⚠️ 已知 | 代码 alias 是 `RAG_FINAL_K`，云端写成了 `RAG_FINALLY_K`（多了 LY），所以线上 RAG 一直用默认值 6。不影响功能，但和预期配置不符 |
| 3 | 酒馆预设 8 个验收用例 | ❌ 待做 | 代码已上线，端到端验收未跑 |

> 曾误判为 bug 的 `switchMode` 少一句 `reset`：**核实后不存在**。
> 因为 `<Turnstile>`（page.tsx:310）在 `{mode === "register" && (...)}` 块内，
> 切到登录 tab 时组件卸载、`useEffect` cleanup 会 `window.turnstile.remove()`，
> 切回来重新挂载重新渲染，token 会重新回调。**不需要手动 reset。**

---

## 6. 回滚

```bash
cd /opt/steward

# 代码
tar -xzf /opt/backup/20261130-0350/code-before.tar.gz
systemctl restart steward-backend steward-frontend

# .env
cp /opt/backup/20261130-0350/.env.bak .env

# 数据库（整库恢复，会覆盖新数据，慎用）
docker compose exec -T postgres pg_restore -U steward -d steward --clean --if-exists \
  < /opt/backup/20261130-0350/steward.dump

# 只撤那两列
docker compose exec -T postgres psql -U steward -d steward -c \
  "ALTER TABLE chat_threads DROP COLUMN preset_id, DROP COLUMN prompt_mode;"
```

---

## 7. 复盘：这次的 5 条教训

**① 先看数据库，再看代码。**
代码可以回滚，数据结构错了会让服务起不来。`create_all` 只建表，不改表。

**② 云端不是 git，别假设 `git pull` 能用。**
每次部署前先 `git log` 一下，报 `not a git repository` 就说明是文件同步模式。

**③ `NEXT_PUBLIC_*` 改了就一定要 `rm -rf .next`。**
构建期内联，缓存里永远是旧值，重启服务没用。

**④ `.env` 只写 LF。**
PowerShell 的 `Set-Content` 默认 CRLF，会让 `\r` 混进值里。
用 `[IO.File]::WriteAllText($path, $text, (New-Object System.Text.UTF8Encoding $false))`。

**⑤ 后端日志在 `uvicorn.log`，不在 journald。**
`systemctl is-active` = active 只代表进程活着，要 `tail uvicorn.log` 看 `Application startup complete` 才算真起来。

---

## 8. 附：本次涉及的文件清单

**后端**

```
src/steward/core/config.py                 +TurnstileSettings + Settings 挂载 + 启动守卫
src/steward/infra/turnstile.py             新增（siteverify 调用）
src/steward/infra/mail.py                  新增（aiosmtplib 发信）
src/steward/common/net.py                  新增（client_ip 取真实 IP）
src/steward/modules/auth/models.py         EmailVerification
src/steward/modules/auth/security.py       hash_code / verify_code / generate_code
src/steward/modules/auth/repository.py     验证码仓储
src/steward/modules/auth/service.py        send_register_code / _consume_code / register
src/steward/modules/auth/router.py         /email-code /register
src/steward/modules/auth/schemas.py        SendCodeIn + turnstile_token
src/steward/modules/preset/*               新增 6 个文件
src/steward/modules/thread/*               preset_id / prompt_mode
src/steward/modules/chat/service.py        preset 逻辑
src/steward/infra/agent.py                 extra_system
src/steward/main.py                        preset_router / PromptPreset 注册
pyproject.toml / uv.lock                   aiosmtplib / httpx
```

**前端**

```
frontend/app/login/page.tsx          Turnstile 接入 + 发码带 token
frontend/components/Turnstile.tsx     新增（?render=explicit 手动渲染）
frontend/components/PresetDialog.tsx  预设导入
frontend/lib/api.ts                   sendEmailCode(email, token) / preset 接口
frontend/lib/types.ts
```
