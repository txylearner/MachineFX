# 部署指南：Ubuntu 22.04 云服务器

本目录提供把 MachineFX 部署到 Ubuntu 22.04 云服务器的脚本与模板。目标拓扑：

```text
浏览器 ──HTTPS 443──> Caddy（自动证书 + 安全响应头 + 反向代理）
                         └──HTTP 127.0.0.1:8000──> Uvicorn/FastAPI（单 worker）
                                                      ├── 应用内登录页（单账号门禁，无公开注册）
                                                      ├── frontend/dist（Vue 构建产物）
                                                      ├── SQLite：/srv/chatbot/data/chat.db
                                                      └── 运行时 Key：/srv/chatbot/data/provider_keys.json
```

> 从“线上已在运行、Caddy 仍有 Basic Auth”的旧服务器升级到单账号登录，请直接按
> [docs/单账号登录上线与服务器部署步骤.md](../docs/单账号登录上线与服务器部署步骤.md) 操作：先备份 → 上传安装 → 创建账号 → 在 Basic Auth 下验证登录 → 再移除 Basic Auth。本文是安装与日常运维总览。

## 文件说明

| 文件 | 作用 |
| --- | --- |
| `package_release.py` | 在本地构建前端并打成可上传的 tar.gz（包含 `frontend/dist/`） |
| `install.sh` | 服务器安装/更新：Python 3.12、Caddy、venv、systemd、备份定时器、首次 `.env`；升级时补齐认证默认配置 |
| `configure-caddy.sh` | 生成 `/etc/caddy/Caddyfile`：域名 + HTTPS 反代；**不再配置 Basic Auth**；自动备份旧配置 |
| `Caddyfile` | 带 `__DOMAIN__` 占位符的 Caddy 模板（不要直接复制到 `/etc/caddy`） |
| `env.production.example` | 生产 `.env` 模板（含登录门禁默认项）；首次安装复制为 `backend/.env` |
| `chatbot.service` | systemd 单元：只监听 `127.0.0.1:8000`，单 worker；显式信任本机 Caddy 的代理头 |
| `backup.sh` + `chatbot-backup.*` | 每天备份 SQLite（含登录会话表）、`provider_keys.json`、`files/` 与 `.env`，保留 14 天 |

## 前置条件

- 服务器：Ubuntu 22.04 LTS 64 位，2 核 2GB / 50GB 足够。
- 带宽 2 Mbps：前端在本地构建后随包上传，**服务器不需要 Node.js**。
- 安全组/防火墙放行 `22`（建议限制来源）、`80`、`443`；**不要开放 `8000`**。
- 域名 A 记录指向服务器公网 IP（例如 `chat.example.com`）。首次申请证书前不要开 Cloudflare 代理；若开代理，SSL/TLS 应为 **Full (strict)**。
- 服务器能访问 Ubuntu 软件源、deadsnakes PPA、Caddy apt 源、PyPI、各模型 API。
- 脚本与文档不含真实 Key、域名、密码或服务器地址；登录密码只在服务器交互式终端输入。

## 1. 本地构建并打包

在本地仓库根目录执行（Windows 示例）：

```powershell
cd 第8次作业
backend\.venv\Scripts\python.exe deploy\package_release.py
```

产物：`release/chatbot-release-YYYYMMDD-HHMMSS.tar.gz`。归档根目录就是发布内容（`backend/`、`frontend/dist/`、`deploy/`、`docs/` 等）；不包含 `.env`、`provider_keys.json`、`*.db`、`.venv`、`node_modules`、`.git`。工作区不干净时拒绝打包；仅临时需要时才可加 `--allow-dirty`。只复用已有构建产物可加 `--skip-build`。

记录包文件名、`RELEASE.txt` 中的 commit 与 `Get-FileHash ... -Algorithm SHA256`，上传后核对。

## 2. 上传、解压并安装

把 `<用户>`、`<服务器IP>`、`<时间>` 换成你的值：

```powershell
scp .\release\chatbot-release-<时间>.tar.gz <用户>@<服务器IP>:/tmp/
ssh <用户>@<服务器IP>
```

服务器上：

```bash
sha256sum /tmp/chatbot-release-<时间>.tar.gz
tar -xzf /tmp/chatbot-release-<时间>.tar.gz -O RELEASE.txt
# 核对 SHA-256 与 commit 后再继续
sudo tar -xzf /tmp/chatbot-release-<时间>.tar.gz -C /srv/chatbot/app
cd /srv/chatbot/app
sudo bash deploy/install.sh
```

`install.sh` 会：

1. 安装基础软件与 Python 3.12（Ubuntu 22.04 默认只有 3.10），从 Caddy 官方源安装 Caddy；
2. 创建 `chatbot` 系统用户、`/srv/chatbot/app`、`data/`、`backups/`；
3. 仅在 `backend/.env` 不存在时从 `deploy/env.production.example` 创建它；
4. 对已有 `.env` 追加缺失的新默认项（不覆盖已有值）：`CHATBOT_AUTH_COOKIE_SECURE=true`、会话超时与登录限流参数，以及本地 Ollama 默认项；
5. 安装依赖（本版本没有新增第三方依赖；密码哈希使用标准库 scrypt）、启动/重启 `chatbot`、启用每日备份；
6. 检查是否已有登录账号；没有则打印创建命令。

**不要把登录密码写入 `.env` 或脚本**（登录账号由 CLI 写入数据库）；API Key 可放 `.env` 或登录后在网页“API 密钥”填写。`.env`、`provider_keys.json` 权限保持 600，禁止提交。旧版本可能残留 `CHATBOT_ADMIN_TOKEN`，新版已不读取，可保留（无害）或稳定后清理。

## 3. 创建唯一登录账号

登录账号不使用网页注册；在服务器上通过 CLI 创建。**必须在 `backend` 目录运行**，以便读取正确的 `.env` 与 `chat.db`：

```bash
cd /srv/chatbot/app/backend
sudo -u chatbot .venv/bin/python -m chatbot.cli.account init
```

按提示输入登录名（默认 `admin`）和两次隐藏密码（至少 12 位）。无需重启服务。

```bash
sudo -u chatbot .venv/bin/python -m chatbot.cli.account status
curl -s http://127.0.0.1:8000/api/auth/status
# 预期：已初始化登录账号：...；{"initialized":true}
```

- 忘记密码：`sudo -u chatbot .venv/bin/python -m chatbot.cli.account reset-password`（同样在 backend 目录）；会撤销全部登录会话。
- 没有默认密码，没有自助找回，没有注册接口；不要重复运行 `init`（已有账号会报错）。
- 登录名允许 1–32 位字母、数字或 `._-`；密码 12–128 位，首尾不能有空格。

## 4. 配置 HTTPS 反代

**全新服务器**（Caddy 尚未配置）：先完成第 3 步再运行：

```bash
sudo bash /srv/chatbot/app/deploy/configure-caddy.sh <域名>
# 也可以不带参数，按提示输入域名
```

脚本先用临时文件校验新配置，再备份旧 `/etc/caddy/Caddyfile`（`Caddyfile.bak.<时间戳>`，权限 600），替换为“仅 HTTPS + 反代、无 basic_auth”的配置，重载 Caddy；重载失败会恢复旧配置。首次证书签发通常几十秒。

> **已有服务器仍在使用 Basic Auth？** 不要直接跳到这一步。请先按
> [docs/单账号登录上线与服务器部署步骤.md](../docs/单账号登录上线与服务器部署步骤.md) 第 6 步，在旧 Basic Auth 仍开启时验证应用登录；通过后再运行本脚本移除 Basic Auth，并保留旧 Caddyfile 备份用于回滚。

## 5. 配置模型 API Key

两种方式任选其一：

**方式 A（推荐，网页填写）**

1. 打开 `https://<域名>`，使用第 3 步创建的账号登录；
2. 点击右上角 **「API 密钥」**；
3. 逐家填写 DeepSeek / Kimi / 智谱 GLM / 通义千问的 Key 并保存，立即生效；
   - 不再需要 `CHATBOT_ADMIN_TOKEN` 或 `X-Admin-Token`；登录后的唯一账号直接拥有该权限；
   - 本地 Ollama 显示“无需 Key”；
   - 保存/清除写操作要求登录 Cookie + `X-CSRF-Token`。
4. 保存的 Key 落在 `/srv/chatbot/data/provider_keys.json`（600，页面与接口都不回显明文）。

**方式 B（环境变量）**

```bash
sudo -u chatbot nano /srv/chatbot/app/backend/.env
# 填写 CHATBOT_API_KEY、CHATBOT_KIMI_API_KEY 等
sudo systemctl restart chatbot
```

网页运行时 Key 优先于环境变量；在网页“清除”后回退到环境变量。Agent 的 `search_web` 使用 DeepSeek 搜索接口，需要 DeepSeek 的 Key。

## 6. 验收

```bash
systemctl is-active chatbot caddy
ss -lntp | grep ':8000'          # 应只看到 127.0.0.1:8000
curl -s http://127.0.0.1:8000/api/health; echo
curl -s http://127.0.0.1:8000/api/auth/status; echo
curl -s -o /dev/null -w 'sessions(no login)=%{http_code}\n' http://127.0.0.1:8000/api/sessions
curl -s -o /dev/null -w 'docs(no login)=%{http_code}\n' http://127.0.0.1:8000/docs

curl -s -o /dev/null -w 'login page=%{http_code}\n' https://<域名>/login
curl -s -o /dev/null -w 'api(no login)=%{http_code}\n' https://<域名>/api/sessions
journalctl -u chatbot -n 50 --no-pager
journalctl -u caddy -n 50 --no-pager
```

预期：服务 active；`/api/auth/status` 为 `{"initialized":true}`；未登录时 sessions/docs 均 401；公网 `/login` 为 200；公网 API 未登录为 401；**不再出现浏览器 Basic Auth 弹窗**。

浏览器验收（用无痕窗口或 Ctrl+F5）：

- 访问 `https://<域名>` 直接看到登录页；错误密码显示统一错误；正确登录后进入聊天界面；
- 未登录直接访问 `/projects` 会先到登录页，登录后回到 `/projects`；
- 普通聊天逐字流出（Caddy 未缓冲流式响应）；刷新 `/chat/xxx` 深链不 404；
- 刷新后保持登录；退出后 API 变为 401；修改密码会退出全部会话，旧密码失效；
- 模型下拉切换正常；点击“API 密钥”无需额外口令，保存/清除后 Key 来源正确；
- 登录后访问 `/docs` 可查看只读接口文档（未登录 401；文档不启用 Try it out）；
- 重启 `chatbot` 后历史消息仍存在；从手机蜂窝网络访问确认公网可达。

P0 项目交付回归：

- 登录后打开 `/projects`，新建项目（绑定 `defense-deck`、上传 1–2 篇小资料）→ 开始运行 → 应看到 5 项确定性检查与 6 项未检查项；无 FAIL 且成功时可导出 zip（WARN 仍可导出）；
- 失败运行（如未配置 Key 的供应商）显示错误且不提供导出；检查 FAIL 或无交付物时导出接口返回 404、页面隐藏按钮；
- 刷新/重启后运行记录与导出仍可用；旧会话、旧项目数据仍在；
- 登录后访问 `/api/skills` 应包含 `defense-deck@1.0.0`；`/api/health` 版本号仍为 1.0.0，不能单凭 health 判断升级；
- 单账号模式所有历史会话/项目归当前唯一账号；**没有多用户/owner 隔离**，不要把账号借给不受信任的人。

可选本地 Ollama：配置与实测见 [docs/本地大模型部署与项目交接.md](../docs/本地大模型部署与项目交接.md)；默认供应商仍为 DeepSeek。服务器通过受限 SSH 反向隧道访问台式机 `127.0.0.1:11434`，不要开放 11434，也不要新增 Caddy 路由。

## 7. 日常运维

### 日志与服务控制

```bash
journalctl -u chatbot -f
journalctl -u caddy -f
sudo systemctl restart chatbot
sudo systemctl reload caddy
```

### 更新版本

1. 本地重新打包并记录 SHA-256；
2. 上传新包到 `/tmp`，核对哈希与 `RELEASE.txt`；
3. 建议先 `sudo systemctl start chatbot-backup.service`；必要时备份 `/srv/chatbot/app`；
4. 解压覆盖到 `/srv/chatbot/app`，然后 `cd /srv/chatbot/app && sudo bash deploy/install.sh`。

解压覆盖不会改动 `.env`、`data/`、`backups/`；`install.sh` 会补齐缺失默认项、重装依赖并重启服务。**登录账号与密码保存在 `chat.db`，升级不会丢失**；`init` 不需要每次重跑。Caddy 配置在登录门禁上线后不需要随版本改变。

### 备份与恢复

`chatbot-backup.timer` 每天 03:20（±10 分钟）执行：

```bash
sudo systemctl list-timers chatbot-backup.timer --no-pager
sudo systemctl start chatbot-backup.service
sudo ls -la /srv/chatbot/backups
```

每个备份目录包含 `chat.db`（SQLite 在线备份，含账号与登录会话表）、`provider_keys.json`、`backend.env`、`files.tar.gz`。备份目录默认 700、文件 600，但含明文密钥与登录会话表；不要公开传播或提交；异地备份请先加密。

恢复（会覆盖当前数据，先停服务）：

```bash
sudo systemctl stop chatbot
sudo cp /srv/chatbot/backups/<时间戳>/chat.db /srv/chatbot/data/chat.db
sudo chown chatbot:chatbot /srv/chatbot/data/chat.db
sudo chmod 600 /srv/chatbot/data/chat.db
sudo systemctl start chatbot
```

文件目录恢复：

```bash
sudo tar -xzf /srv/chatbot/backups/<时间戳>/files.tar.gz -C /srv/chatbot/data
sudo chown -R chatbot:chatbot /srv/chatbot/data/files
sudo systemctl restart chatbot
```

> 恢复旧备份会把登录账号、密码与会话一并回退到备份时刻；必要时用 CLI `reset-password` 重置。

## 8. 安全与限制

- 公网必须 HTTPS。**不再使用 Basic Auth 或 `X-Admin-Token`**；访问控制由单账号门禁负责：唯一账号 + scrypt 密码哈希 + 服务端会话（HttpOnly/Secure/SameSite=Lax Cookie）+ 写操作 CSRF Token + 登录失败限流。改密/重置在单事务中更新密码、递增凭证版本并撤销全部会话；登录与建会话校验凭证版本，避免并发撤销竞态。登录限流在验证前原子预占，改密独立计数；认证接口请求体 16 KiB、其它接口默认 12 MiB 上限，413 在鉴权/解析前返回。
- 未登录时只有 `/api/health`、`/api/auth/status`、`/api/auth/login` 公开；业务接口与 `/docs` 均需登录。接口路由同时在根路径与 `/api` 挂载，二者都受保护。
- **不提供注册**：没有注册页面/接口/默认密码；账号只通过服务器 CLI 创建或重置。没有多用户、角色或 owner 隔离；同一个账号可访问全部数据。
- 登录会话默认空闲 12 小时、最长 7 天；改密/重置密码撤销全部会话；退出撤销当前会话。登录限流按来源 IP，在单进程内存中计数（重启清零），固定窗口默认 15 分钟 5 次失败。
- 单 Uvicorn worker：SQLite、登录限流内存与运行时 Key 存储都按单进程设计，不要加 `--workers`。systemd 已显式设置 `--proxy-headers --forwarded-allow-ips=127.0.0.1`，只信任本机 Caddy 转发的真实 IP/HTTPS 协议。
- `/api/*` 与根路径业务接口、登录页、文档页统一 `Cache-Control: no-store`（`/assets/` 带哈希静态资源除外）。
- 密码哈希使用 Python 标准库 **scrypt**（默认 N=65536、r=8、p=1，随机盐；不需要新增 pip 依赖）。可通过 `CHATBOT_AUTH_SCRYPT_N`（2 的幂，1024–262144）调整；不建议调低。修改密码策略为 12–128 位、首尾不含空格、不能与登录名相同。
- `.env` 含 API Key 等密钥；`provider_keys.json`、备份、`chat.db`（含会话与密码哈希）都必须限制访问，不进 Git/网盘。服务器 root、数据库与备份仍可读取数据；登录门禁不等于对服务器管理员的保密。
- 单账号模式无法区分用户行为，没有 owner 权限、没有审计日志、没有 MFA、没有自助找回密码；需要多人隔离时应在后续单独实现多用户方案。不要上传真实敏感资料作演示。
- 完整安全与隐私复核见 [docs/security-audit-2026-12-28.md](../docs/security-audit-2026-12-28.md) 与本次登录门禁复核记录；发布包、备份、`.env`、`provider_keys.json` 不要外传。
- 服务器上不运行 `npm run dev`，不对外监听 5173；前端由 FastAPI 托管构建产物。

## 常见问题

- **`frontend/dist/index.html` 不存在**：本地 `npm run build` 后重新 `package_release.py` 上传。
- **打开页面仍弹 Basic Auth**：旧 Caddyfile 仍在生效；确认第 6 步应用登录通过后重新运行 `configure-caddy.sh`；检查 `grep basic_auth /etc/caddy/Caddyfile`；用无痕窗口。
- **登录页提示账号未初始化 / 登录 503**：在 `/srv/chatbot/app/backend` 运行 `sudo -u chatbot .venv/bin/python -m chatbot.cli.account init`；确认 `.env` 中 `CHATBOT_DB_PATH` 是当前 `/srv/chatbot/data/chat.db`。
- **登录 429**：同一 IP 失败次数达到 5 次（15 分钟窗口）；等待后重试，或重启 `chatbot` 清空内存限流计数。
- **登录后又回到登录页**：确认走 HTTPS；`.env` 中 `CHATBOT_AUTH_COOKIE_SECURE=true` 与实际访问协议一致；浏览器未禁用 Cookie；必要时清站点 Cookie 再试。
- **写操作 403 CSRF**：刷新页面；重新登录后旧标签页的 CSRF 令牌会失效，关闭旧标签页。
- **API 密钥仍提示管理员口令**：浏览器仍是旧前端缓存/旧页面；强制刷新或确认发布包前端已更新。新版无此输入项。
- **`/docs` 401**：预期行为，请先登录；文档只读。
- **忘记登录密码**：`cd /srv/chatbot/app/backend && sudo -u chatbot .venv/bin/python -m chatbot.cli.account reset-password`（会撤销所有登录会话）。
- **聊天返回 503**：对应供应商未配置 Key；在网页“API 密钥”或 `.env` 中配置；重启后生效仅针对环境变量。
- **Caddy 配置失败 / 证书签发失败**：脚本会自动恢复旧配置；检查域名 A 记录、80/443 安全组与 `journalctl -u caddy`；首次签发前不要开代理。
- **升级后服务启动失败**：查看 `journalctl -u chatbot -n 100 --no-pager`；回滚参考 [单账号登录上线与服务器部署步骤](../docs/单账号登录上线与服务器部署步骤.md)（回滚旧应用时必须同时恢复旧 Caddyfile，避免旧版无门禁暴露）。
- **Agent 搜索失败**：`search_web` 使用 DeepSeek Key；确认 DeepSeek Key 已配置。
