# 部署指南：Ubuntu 22.04 云服务器

本目录提供把项目部署到一台 Ubuntu 22.04 云服务器（VPS）的脚本和配置模板。
目标拓扑：

```text
浏览器 ──HTTPS 443──> Caddy（自动证书 + 临时 Basic Auth）
                         └──HTTP 127.0.0.1:8000──> Uvicorn/FastAPI（1 个 worker）
                                                      ├── frontend/dist（Vue 构建产物）
                                                      ├── SQLite：/srv/chatbot/data/chat.db
                                                      └── 运行时 Key：/srv/chatbot/data/provider_keys.json
```

## 文件说明

| 文件 | 作用 |
| --- | --- |
| `package_release.py` | 在本地构建前端并把发布内容打成 tar.gz（包含 `frontend/dist/`） |
| `install.sh` | 服务器安装/更新：Python 3.12、Caddy、venv、systemd、备份定时器、首次 `.env` |
| `configure-caddy.sh` | 交互式生成 `/etc/caddy/Caddyfile`：域名、Basic Auth、HTTPS 反代 |
| `Caddyfile` | 带占位符的 Caddy 配置模板（不要直接复制到 `/etc/caddy`） |
| `env.production.example` | 生产 `.env` 模板（首次安装复制为 `backend/.env`，并写入随机管理员口令） |
| `chatbot.service` | systemd 服务单元（Uvicorn 只监听 127.0.0.1:8000，单 worker） |
| `backup.sh` + `chatbot-backup.*` | 每天备份 SQLite、`provider_keys.json`、上传/生成文件与 `.env`，保留 14 天 |

## 前置条件

- 服务器：Ubuntu 22.04 LTS 64 位，2 核 2GB / 50GB SSD 足够；本项目只调用云端模型，不做本地推理。
- 带宽 2 Mbps：前端在本地构建后随发布包上传，**服务器上不需要安装 Node.js**。
- 安全组 / 防火墙放行 `22`（SSH，建议限制来源）、`80`、`443`；不要开放 `8000`。
- 你自己的域名已添加 A 记录指向服务器公网 IP（例如 `chat.example.com`）。建议先不要开 Cloudflare 代理；
  若开代理，SSL/TLS 模式必须是 **Full (strict)**，或先用 DNS-only 等证书签发成功。
- 服务器能访问 Ubuntu 软件源、deadsnakes PPA、Caddy 官方 apt 源、PyPI、各模型 API。
- 本目录的脚本都**不包含真实 Key、域名口令或管理员口令**。

## 1. 本地构建并打包

在本地仓库根目录执行（Windows 示例）：

```powershell
cd 第8次作业
backend\.venv\Scripts\python.exe deploy\package_release.py
```

脚本会执行 `npm run build`，然后生成：

```text
release/chatbot-release-YYYYMMDD-HHMMSS.tar.gz
```

归档根目录就是发布内容，包含 `backend/`、`frontend/dist/`、`deploy/`、文档等；
不包含 `.env`、`provider_keys.json`、`*.db`、`.venv`、`node_modules`、`.git`。
工作区不干净时脚本会拒绝打包；如果临时需要打包未提交改动，可加 `--allow-dirty`。
只想复用已有构建产物时可加 `--skip-build`。

## 2. 上传并解压到服务器

把 `<用户>`、`<服务器IP>` 换成你的 SSH 登录用户和公网 IP：

```powershell
scp .\release\chatbot-release-<时间>.tar.gz <用户>@<服务器IP>:/tmp/
ssh <用户>@<服务器IP>
```

登录服务器后：

```bash
sudo mkdir -p /srv/chatbot/app
sudo tar -xzf /tmp/chatbot-release-<时间>.tar.gz -C /srv/chatbot/app
cd /srv/chatbot/app
```

目录约定固定为：`/srv/chatbot/app`（代码）、`/srv/chatbot/data`（数据库与运行时 Key）、
`/srv/chatbot/backups`（备份）。

## 3. 服务器安装

```bash
sudo bash deploy/install.sh
```

`install.sh` 会：

1. 安装基础软件，并通过 deadsnakes PPA 安装 **Python 3.12**（Ubuntu 22.04 默认只有 3.10）；
2. 从 Caddy 官方 apt 源安装最新版 Caddy（`basic_auth` 需要 Caddy 2.8+）；
3. 创建 `chatbot` 系统用户、数据目录和备份目录；
4. 仅在 `backend/.env` 不存在时，从 `deploy/env.production.example` 创建它，并生成随机
   `CHATBOT_ADMIN_TOKEN`（不会打印到终端；查看方式：`sudo grep '^CHATBOT_ADMIN_TOKEN=' /srv/chatbot/app/backend/.env`）；
5. 创建 `.venv` 并安装本项目依赖；把代码目录交给 `chatbot` 用户；
6. 安装并启动 `chatbot.service`，同时启用每天的 `chatbot-backup.timer`。

重复运行 `install.sh` 可用于更新版本：**已有的 `.env`、`data/`、`backups/` 不会被覆盖**。

## 4. 配置域名与临时访问账号

```bash
sudo bash deploy/configure-caddy.sh
```

脚本会询问：

- 站点域名，例如 `chat.example.com`；
- 临时 Basic Auth 用户名（默认 `lab`）；
- 临时 Basic Auth 密码（至少 12 位，输入时不回显）。

脚本用 `caddy hash-password` 生成 bcrypt 哈希，备份旧配置，写入 `/etc/caddy/Caddyfile` 并校验、重载 Caddy。
Caddy 会自动申请 Let's Encrypt 证书。首次签发需要 DNS 已生效、80/443 可从公网访问，通常需要几十秒。

**重要**：当前应用内账号系统尚未实现。Basic Auth 是在账号功能上线前保护整个站点/所有 API 的临时措施，
不要把 Basic Auth 密码和 `CHATBOT_ADMIN_TOKEN` 设成同一个。

## 5. 配置模型 API Key

两种方式任选其一：

**方式 A（推荐，网页填写）**

1. 打开 `https://你的域名`，输入 Basic Auth 用户名和密码；
2. 点击页面右上角 **「API 密钥」**；
3. 输入 `CHATBOT_ADMIN_TOKEN`（查看命令见上面第 3 步）；
4. 逐家填写 DeepSeek / Kimi / 智谱 GLM / 通义千问的 Key 并保存，立即生效。

保存的 Key 存在 `/srv/chatbot/data/provider_keys.json`（服务端文件，不会回显到页面；Linux 下权限 600）。

**方式 B（环境变量）**

```bash
sudo -u chatbot nano /srv/chatbot/app/backend/.env
# 填 CHATBOT_API_KEY、CHATBOT_KIMI_API_KEY 等
sudo systemctl restart chatbot
```

网页保存的运行时 Key 优先级高于 `.env`；网页「清除」后回退到环境变量。Agent 的搜索工具使用
DeepSeek 搜索接口，需要 DeepSeek 的 Key（无论来自网页还是环境变量）。

## 6. 验收

```bash
systemctl status chatbot --no-pager
systemctl status caddy --no-pager
ss -lntp | grep ':8000'          # 应只看到 127.0.0.1:8000
curl -i http://127.0.0.1:8000/health
curl -I https://chat.example.com   # 不带 Basic Auth 应是 401
journalctl -u chatbot -n 50 --no-pager
journalctl -u caddy -n 50 --no-pager
```

浏览器验收：

- Basic Auth 登录后能看到 Vue 聊天界面；
- 普通聊天逐字流出（确认 Caddy 没有把流式响应缓冲掉）；
- Agent 模式能完成一次真实搜索并显示步骤/来源；
- 模型下拉框能切换供应商，各候选模型的 Key 配置来源显示正确；
- 点击「API 密钥」输入管理员口令后，能保存、清除 Key；清除后回退到环境变量；
- 刷新 `/chat/xxx` 深链不 404；
- `sudo systemctl restart chatbot` 后历史消息仍存在；
- 从手机蜂窝网络（不是校园 Wi-Fi）访问一次，确认公网可达。

P0 项目交付回归（首次部署或升级后执行）：

- `curl -s http://127.0.0.1:8000/api/skills` 应返回包含 `defense-deck@1.0.0` 的 Skill 列表；注意 `/api/health` 版本仍为 1.0.0，**不能**单凭 health 判断 P0 是否上线；
- Basic Auth 登录后打开 `https://<你的域名>/projects`，新建项目（绑定 `defense-deck`、上传 1–2 篇小资料）→ 开始运行 → 应看到 5 项确定性检查与 6 项未检查项，成功后导出 zip；
- 刷新页面/重启服务后运行记录与导出仍可用；失败运行（例如选未配置 Key 的供应商）应显示错误但不提供导出；**存在确定性检查 FAIL 或没有交付物的运行，`GET /api/projects/{id}/export` 应返回 404（“该运行存在未通过的确定性检查（FAIL），不能导出交付包”/“该运行没有生成交付物，不能导出交付包”），页面隐藏导出按钮并显示阻断提示；仅 WARN 的运行仍可导出**；
- `sudo sqlite3 /srv/chatbot/data/chat.db '.tables'` 应包含 `projects runs`，旧 `sessions/messages` 仍可读；
- 共享工作区提示应显示；演示时不要上传真实敏感资料，也不要把 `/srv/chatbot/data` 或备份公开。

可选：本地 Ollama 通道（2026-12-28 晚已在线上验证；默认供应商仍为 DeepSeek；需先建反向隧道）：

- 台式机运行 Ollama（只监听 `127.0.0.1:11434`），用专用最小权限密钥建立反向 SSH 隧道（命令与授权步骤见 `docs/本地大模型部署与项目交接.md` 9.9）；
- 服务器 `curl -s http://127.0.0.1:11434/v1/models` 能看到模型后，在 `/srv/chatbot/app/backend/.env` 设 `CHATBOT_OLLAMA_BASE_URL=http://127.0.0.1:11434/v1`、`CHATBOT_OLLAMA_MODEL=deepseek-r1:8b`、`CHATBOT_OLLAMA_TIMEOUT=180`、`CHATBOT_OLLAMA_TOOL_MODE=auto`，**`CHATBOT_DEFAULT_PROVIDER` 保持 `deepseek`**，重启 `chatbot`；
- 验收：`/api/providers` 显示本地项可用；本地流式聊天可出字（R1 思考字段不入正文）；R1 `/api/agent` 约 35.6 s（受约束 JSON 适配器）；可选地跑一次本地 `defense-deck`（约 107 s；R1 生成的 PPTX 只有标题、要点需人工补齐），检查 FAIL/无产物导出 404、WARN 可导出；停掉隧道后本地请求返回 503，云端仍可用；
- 不开放 11434、不加 Caddy 路由、不使用 `OLLAMA_HOST=0.0.0.0`；验收完撤销临时密钥与隧道（当前为答辩演示保留受限隧道密钥，答辩后移除）。**R1 原生 tool calling 仍不可用，适配器是应用层协议，不要描述为原生工具调用；`qwen3:8b` 可作原生工具回退。**
- 升级旧 `.env` 时 `deploy/install.sh` 会自动追加 `CHATBOT_OLLAMA_BASE_URL`、`CHATBOT_OLLAMA_MODEL`、`CHATBOT_OLLAMA_TIMEOUT`、`CHATBOT_OLLAMA_TOOL_MODE` 默认项（不覆盖已有值）；`CHATBOT_DEFAULT_PROVIDER` 保持原值。仓库 `.gitattributes` 强制 `deploy/*.sh`、systemd 单元与 Caddyfile 为 LF；Windows 上打包后请确认脚本无 CRLF，否则 `install.sh` 会报 `set: pipefail` 错误（2026-12-28 部署时实际遇到并已修复）。

## 7. 日常运维

### 日志与服务控制

```bash
journalctl -u chatbot -f
journalctl -u caddy -f
sudo systemctl restart chatbot
sudo systemctl reload caddy
```

### 更新版本

1. 本地重新打包：`backend\.venv\Scripts\python.exe deploy\package_release.py`；
2. 上传新包到 `/tmp`，在服务器解压覆盖到 `/srv/chatbot/app`；
3. `cd /srv/chatbot/app && sudo bash deploy/install.sh`。

解压覆盖不会带上 `.env`、`data/`、`backups/`，这些路径独立于代码目录。
更新完成后 `install.sh` 会重新安装依赖并重启服务。

**P0 升级与之前相同**：无需新增环境变量、依赖、systemd 单元或 Caddy 配置；发布包里的 `backend/src/chatbot/skills/builtin/` 与最新 `frontend/dist` 会随解压一起更新，应用启动时自动补建 `projects/runs` 表（旧表与旧数据不动）。升级前建议先跑一次 `sudo systemctl start chatbot-backup.service`；升级后按上面“P0 项目交付回归”逐项确认。项目运行是同步请求，实测生成 10 页 PPT + 讲稿约需 10 秒，单 worker 下会占用请求，演示时避免同时发起多个项目运行。

### 备份与恢复

备份由 `chatbot-backup.timer` 每天 03:20（±10 分钟）执行：

```bash
sudo systemctl list-timers chatbot-backup.timer --no-pager
sudo systemctl start chatbot-backup.service
sudo ls -la /srv/chatbot/backups
```

每个备份目录包含 `chat.db`（SQLite 在线备份）、`provider_keys.json`、`backend.env`，以及 `files.tar.gz`（上传附件与 Agent 生成产物）。
备份目录默认 700、文件 600，但其中含明文密钥，请勿公开传播或提交到 Git；如需异地备份请先加密。

恢复示例（会覆盖当前数据，先停服务）：

```bash
sudo systemctl stop chatbot
sudo cp /srv/chatbot/backups/<时间戳>/chat.db /srv/chatbot/data/chat.db
sudo chown chatbot:chatbot /srv/chatbot/data/chat.db
sudo chmod 600 /srv/chatbot/data/chat.db
sudo systemctl start chatbot
```

如需同时恢复上传附件与生成文件：

```bash
sudo tar -xzf /srv/chatbot/backups/<时间戳>/files.tar.gz -C /srv/chatbot/data
sudo chown -R chatbot:chatbot /srv/chatbot/data/files
sudo systemctl restart chatbot
```

## 8. 安全与限制

- 公网必须走 HTTPS：`CHATBOT_ADMIN_TOKEN` 和供应商 Key 会通过请求提交到服务端，明文 HTTP 会泄露。
- 应用内账号系统尚未实现；Basic Auth 是临时措施。账号功能完成后可替换 Basic Auth，并给管理员单独的权限。
- 保持 **单 Uvicorn worker**：SQLite 写入和内存中的运行时 Key 存储都不适合多 worker。
- `provider_keys.json` 与 `.env` 含密钥，权限分别保持 600；不要提交；`provider_keys.json` 已在 `.gitignore` 中。
- `CHATBOT_ADMIN_TOKEN` 用于网页里保存/清除 Key，和 Basic Auth 是两套凭据；都用随机值并定期更换。
- P0 项目/运行/交付包数据位于同一个 `chat.db` 与 `files/`，同样只受 Basic Auth 保护；**共享工作区没有 owner 权限**，任何访问者都能查看、运行与导出全部项目；演示/上线时不要放真实敏感资料。
- P0 没有新增环境变量或系统服务；`/api/*` 响应统一 `Cache-Control: no-store`；来源链接在前端限制为 http/https。完整安全与隐私复核（含历史元数据遗留与残余风险）见 `docs/security-audit-2026-12-28.md`；`release/`、备份、`.env`、`provider_keys.json` 不要上传到网盘或聊天群。
- 服务器上不运行 `npm run dev`，也不要对外监听 5173；前端只由 FastAPI 托管构建产物。

## 常见问题

- **`frontend/dist/index.html` 不存在**：本地执行 `npm run build` 后重新运行 `package_release.py` 上传。
- **Caddy 报 `basic_auth` 未知指令**：装的是旧版 Caddy，请用官方源升级到 2.8+。
- **证书签发失败**：检查域名 A 记录、80/443 安全组、`journalctl -u caddy`；不要先开代理。
- **聊天返回 503**：对应供应商没有配置 Key；检查网页「API 密钥」或 `.env`。
- **网页无法保存 Key / 提示锁定**：`CHATBOT_ADMIN_TOKEN` 未设置或未在弹窗输入；查看 `.env` 并重启服务。
- **Agent 搜索失败**：搜索接口使用 DeepSeek Key；确认 DeepSeek Key 已配置。
- **页面打开慢**：2 Mbps 带宽下首屏资源约 150KB 压缩体积，一般需要 1–3 秒；如仍异常，先在浏览器开发者工具确认是带宽还是接口等待。
- **接口 502**：看 `journalctl -u chatbot -n 100`，检查模型 API 网络与 Key 额度。
