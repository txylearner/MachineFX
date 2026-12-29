# MachineFX · 多模型 Agent（Vue 3 + FastAPI）

第八次作业：把聊天机器人升级成**能调用搜索工具的 Agent**，并为它重写一套带路由与状态管理的 Vue 前端。
第 2～7 次的演进（CLI → FastAPI → SQLite → ORM → Vue → 提交板）保留在仓库历史里。
答辩前又加上了 **P0 项目交付工作台**：一项目一问题、版本化 Skill、运行台账、确定性检查与可解压交付包。

2026-12-29 新增 **单账号登录门禁（方案 A，PR #33 已合并）**：不开放注册；唯一账号由服务器 CLI 创建/重置；登录后才能访问会话、文件、项目、交付包与接口文档；生产环境用应用登录替代 Basic Auth 与旧的 `X-Admin-Token`。该版本已于 2026-12-29 部署上线并完成账号初始化（用户确认，使用正常；助手未直接连接服务器复验）。

- `backend/`：FastAPI + SQLAlchemy + SQLite；`search_web` 搜索工具、`POST /agent` 最多 5 轮的循环，以及四个 Office/PDF 文档生成工具；支持 5 个供应商（4 家云端 + 本地 Ollama）；本地 R1 走应用层受约束 JSON 工具适配器（非原生 tool calling）
- `frontend/`：Vue 3 + Vite + Vue Router + Pinia + Naive UI；`/login`、`/chat/:sessionId?`、`/about`、`/projects`、`/projects/:id` 与 404 页
- 访问控制（单账号门禁）：`/login` 登录页、HttpOnly 会话 Cookie、服务端会话、CSRF Token、scrypt 密码哈希、登录失败限流；没有注册入口/接口、没有默认密码、没有多用户隔离
- 多模型切换：DeepSeek / Kimi / 智谱 GLM / 通义千问 + 本地 Ollama；顶栏“API 密钥”由登录账号直接管理（只写不回显，不再需要额外管理员口令）；本地 Ollama 免 Key
- P0 项目交付：`projects` / `runs` 新表、内置 `defense-deck@1.0.0` Skill、5 项确定性检查与 6 项未检查项、zip 交付包；**确定性检查 FAIL 或没有交付物时禁止导出（404，前端隐藏按钮并提示，WARN 仍可导出）**
- 本地 R1 适配器：`deepseek-r1:8b` 原生 tool calling 不可用，应用层用 `response_format=json_schema` 受约束 JSON 调用固定工具；`qwen3:8b` 作为原生工具回退；限制与实测见相关文档

## 仓库与设计文档

- GitHub 仓库：<https://github.com/txylearner/MachineFX>
- 软件设计说明书（公开脱敏版）：[docs/软件设计说明书.md](docs/软件设计说明书.md)
- **单账号登录上线与服务器部署步骤（含 Basic Auth 切换、备份、验收与回滚）**：[docs/单账号登录上线与服务器部署步骤.md](docs/单账号登录上线与服务器部署步骤.md)
- 部署指南（安装、账号初始化、运维与恢复）：[deploy/README.md](deploy/README.md)
- 登录门禁安全复核：[docs/security-audit-2026-12-29-single-account-auth.md](docs/security-audit-2026-12-29-single-account-auth.md)
- P0 真实运行证据：[docs/evidence/README.md](docs/evidence/README.md)（E2E、浏览器记录、本地 R1 适配器与线上部署证据；不含 Key/服务器地址）
- 真实交付包样本：[docs/examples/machinefx-defense-deck-delivery.zip](docs/examples/machinefx-defense-deck-delivery.zip)（10 页 PPT + 讲稿 + 检查报告 + 清单）
- 安全与隐私复核（2026-12-28，历史与残余风险）：[docs/security-audit-2026-12-28.md](docs/security-audit-2026-12-28.md)
- 本地大模型（Ollama）部署与项目交接：[docs/本地大模型部署与项目交接.md](docs/本地大模型部署与项目交接.md)

> 当前版本与文档不包含真实服务器地址、域名、API Key、登录密码或个人账号；部署使用占位符与服务器本地生成配置。Git 旧提交历史中的本机路径（已移除）与作者邮箱遗留、以及历次加固见安全复核记录。

后端是一个标准的 **src 布局** Python 项目：`backend/src/chatbot/` 是包，`backend/tests/` 与它平级，
`backend/pyproject.toml` 是唯一配置源；先 `pip install -e ".[dev]"` 才能 import。

## 快速开始

### 1. 后端（8000）与登录账号

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env        # 至少填一个供应商的 Key（模板默认 DeepSeek）；只跑本地可清空 Key 并设 CHATBOT_DEFAULT_PROVIDER=ollama

# 创建唯一的登录账号（密码隐藏输入，至少 12 位；账号只在服务器/本机 CLI 创建）
python -m chatbot.cli.account init

# 启动服务
python -m uvicorn chatbot.app:app --reload --port 8000
```

- 登录页：<http://127.0.0.1:8000/login>（首次打开会自动出现；不提供注册入口）
- 健康检查：<http://127.0.0.1:8000/health>（公开）；接口文档：<http://127.0.0.1:8000/docs>（**需先登录**，只读）
- 账号管理（在 `backend` 目录运行，才能读取当前 `.env`）：
  - `python -m chatbot.cli.account init`：创建唯一账号（已有账号时报错）
  - `python -m chatbot.cli.account reset-password`：重置密码并撤销全部登录会话
  - `python -m chatbot.cli.account status`：查看是否已初始化
- 本机 HTTP 调试：`.env` 中 `CHATBOT_AUTH_COOKIE_SECURE` 留空会自动按请求协议判断；生产模板已显式设为 `true`。

### 2. 前端（开发 5173）

```powershell
cd frontend
npm install
npm run dev                        # http://localhost:5173/login
```

开发期 Vite 把 `/api` 原样转发到 `127.0.0.1:8000`（见 `vite.config.js`），前端只认一个 base；登录 Cookie 与 CSRF 在代理下同源工作。

### 3. 生产（8000 同时托管前后端）

```powershell
cd frontend
npm run build                      # 产物在 frontend/dist
cd ../backend
python -m uvicorn chatbot.app:app --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000> 会进入登录页；`/chat/u1`、`/projects/p1` 这类深链由后端回退到 `index.html`，刷新不会 404；未登录访问会先跳登录页，登录后回到原路径。
项目交付工作台在 `/projects`；项目/技能接口只在 `/api` 下（`/api/projects`、`/api/skills`），不会抢占页面路由。

也可以直接 `start.ps1` 起后端 + 前端开发服务器；首次使用前同样需要在 `backend` 目录执行一次 `account init`。

## 部署到服务器

面向 Ubuntu 22.04 云服务器的部署文件在 [deploy/README.md](deploy/README.md)；**已有 Basic Auth 的线上服务器升级请按 [单账号登录上线与服务器部署步骤](docs/单账号登录上线与服务器部署步骤.md) 操作**，顺序是：

> **当前线上状态（2026-12-29）**：用户确认已在服务器完成单账号版本部署与登录账号初始化、使用正常；助手未直接连接服务器复验。具体发布包 commit、Caddyfile 是否已切换为无 Basic Auth、Cookie `Secure` 与线上验收细节以服务器记录和用户浏览器验收为准。

1. 备份数据库、`files/`、`.env` 与旧应用目录；
2. 本地构建并生成发布包 `release/chatbot-release-<时间>.tar.gz`；
3. 上传、核对 SHA-256 与 `RELEASE.txt`，解压到 `/srv/chatbot/app` 并运行 `deploy/install.sh`（此时先保留旧 Basic Auth）；
4. 在服务器运行 `python -m chatbot.cli.account init` 创建唯一账号；
5. **在 Basic Auth 仍开启时验证应用登录、旧数据与 Key 管理**；
6. 用新版 `configure-caddy.sh` 移除 Basic Auth；验证公网登录页、401 门禁与原有功能；
7. 保留旧应用/Caddy/数据备份用于回滚；稳定后再清理旧配置。

发布与运维要点：

- `deploy/package_release.py`：本地构建前端并打包，发布包不包含 `.env`、`chat.db`、`provider_keys.json`、`.venv`、`node_modules`、`.git`；
- `deploy/install.sh`：安装 Python 3.12、依赖、systemd 服务与备份定时器；首次生成 `.env`；升级时补齐缺失的登录门禁/Ollama 默认配置，**不覆盖已有 `.env`/数据/备份**；检查登录账号并提示创建命令；
- `deploy/configure-caddy.sh`：生成“域名 + HTTPS + 反向代理”的 Caddy 配置，**不再配置 Basic Auth**；先校验新配置，再备份旧 Caddyfile 并替换，支持失败恢复；
- `deploy/backup.sh`：每天备份 SQLite（含账号/登录会话表）、运行时 Key、上传/生成文件与生产 `.env`；
- 单程序单 worker：SQLite、登录限流内存与 Key 存储都按单进程设计；systemd 显式信任本机 Caddy 的 `X-Forwarded-*` 头（真实客户端 IP 与 HTTPS 判断）。

## 目录结构

```text
第8次作业/
├── backend/                    # Python 项目根（src 布局）
│   ├── pyproject.toml          # 元数据 / 依赖 / entry / pytest / ruff / mypy
│   ├── src/chatbot/
│   │   ├── api/                # auth / chat / sessions / study / system / agent / providers / files / projects / skills
│   │   ├── services/           # auth_service / chat / agent / file / document_tools / artifact / study / project / skill / context / delivery
│   │   ├── repositories/       # auth_repository / session_repository / file_repository / search_repository / project_repository
│   │   ├── models/             # Pydantic 出入参：schemas.py + auth_schemas.py + workspace_schemas.py
│   │   ├── skills/builtin/     # 内置声明式 Skill：defense-deck/1.0.0/SKILL.md
│   │   ├── core/               # config / exceptions / prompts / clock
│   │   ├── db/ llm/            # ORM 引擎与模型（含 auth_models、workspace_models、文件元数据、供应商注册表）
│   │   ├── cli/                # account.py（单账号 init / reset-password / status）、main.py（交互式聊天）
│   │   └── app.py              # 应用装配（登录门禁、路由、受保护文档、静态托管）
│   ├── tests/unit/             # 登录核心、Agent、Skill、上下文、检查/交付包、搜索/供应商、文档生成器
│   ├── tests/integration/      # 接口链路（TestClient），含登录门禁与越权入口安全回归
│   └── webui/                  # 旧聊天页源码；未构建 dist 时的兜底（正式使用请构建 Vue）
├── frontend/                   # Vue 3 工程
│   └── src/
│       ├── api/                # client.js（base/错误/CSRF/401 处理）+ stream.js
│       ├── stores/             # auth.js（登录态）、chat.js（会话/消息/Agent）、ui.js（主题/侧栏）
│       ├── router/index.js     # 路由表与登录守卫（login / chat / about / projects / projects/:id / 404）
│       ├── views/              # LoginView / ChatView / SessionsView / ProjectsView / ProjectDetailView / NotFoundView
│       ├── utils/              # format.js、projects.js、url.js（http(s) 白名单与站内 redirect 校验）
│       └── components/         # 侧栏、头部、消息、输入、AgentSteps、FileCards、ProviderKeyModal、ProjectFormModal、ChangePasswordModal
├── deploy/                     # 服务器部署脚本、systemd、Caddy 模板与部署说明
├── docs/                       # 脱敏设计说明书、登录上线步骤、截图、证据、样例、安全复核
└── README.md
```

## 接口与访问控制

**公开端点**只有：`GET /api/health`、`GET /api/auth/status`、`POST /api/auth/login`，以及登录页/静态资源。其余接口均需登录；所有 `POST/PUT/PATCH/DELETE`（除登录外）还需请求头 `X-CSRF-Token`。

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/auth/status` | 公开：登录账号是否已初始化（不返回用户名） |
| POST | `/api/auth/login` | 公开：登录，设置 HttpOnly 会话 Cookie，返回 CSRF Token |
| GET | `/api/auth/me` | 当前账号与 CSRF Token（刷新后恢复前端状态） |
| POST | `/api/auth/logout` | 退出并撤销当前会话（需登录 + CSRF） |
| POST | `/api/auth/change-password` | 修改密码，撤销全部会话（需登录 + CSRF） |
| POST | `/agent`、`/chat`、`/chat/stream` | Agent 循环 / 一问一答 / 流式回复 |
| GET / DELETE | `/sessions`、`/sessions/overview`、`/sessions/{id}/messages`、`/sessions/{id}` | 会话与历史 |
| POST | `/study/word` | 单词讲解 |
| GET | `/providers` | 模型供应商与可用状态（不含密钥） |
| PUT / DELETE | `/providers/{id}/key` | 保存 / 清除某供应商的界面 Key（需登录 + CSRF，不再需要管理员口令） |
| POST / GET | `/files`、`/files/{id}/download` | 上传附件 / 下载上传附件或生成产物 |
| GET | `/api/skills` | 内置 Skill 元数据列表 |
| GET / POST | `/api/projects` | 项目列表 / 新建项目 |
| GET | `/api/projects/{id}` | 项目详情 |
| POST | `/api/projects/{id}/run` | 运行一次项目（同步返回 RunInfo + checks） |
| GET | `/api/projects/{id}/export?run_id=` | 导出交付包 zip（默认最近成功运行） |
| GET | `/api/health` | 健康检查（公开） |
| GET | `/docs`、`/openapi.json` | 接口文档与 OpenAPI 描述（需登录；只读，不在文档内启用 Try it out） |

- 原有业务接口在根路径与 `/api` 前缀下各挂一份（兼容旧页面/旧脚本），**两份都受登录与 CSRF 保护**；OpenAPI 只展示规范的 `/api` 路径。P0 项目/技能接口只挂 `/api`，避免 `GET /projects` 抢占页面。
- 未登录返回 401 JSON；登录限流触发返回 429 + `Retry-After`；CSRF 缺失/错误返回 403；错误响应不包含密码、会话令牌、Key 或数据库细节。
- 登录后所有原有数据（会话、文件、项目、运行与交付包）对本账号可见；这是方案 A 的单账号共享空间，不是多用户隔离。

## 单账号登录与安全边界（方案 A）

- **账号来源**：只有服务器 CLI 能创建/重置唯一账号；无注册页面、无注册 API、无默认密码、无自助找回。账号由 `init` 创建、`reset-password` 重置（会撤销全部会话）。
- **密码**：使用 Python 标准库 scrypt（随机盐，默认 N=65536/r=8/p=1，约 64 MiB；无需新增 pip 依赖）保存哈希；策略为 12–128 位、首尾不能为空白、不能与登录名相同。
- **会话**：服务端 `auth_sessions` 表只存随机令牌的 SHA-256；浏览器 Cookie `mfx_session` 为 HttpOnly、SameSite=Lax、Path=/，生产环境显式 Secure；默认空闲 12 小时、最长 7 天；改密/重置在**同一事务**内更新密码、递增 `credential_version` 并撤销全部会话，退出撤销当前会话；登录写会话前核对凭证版本，并发改密后旧密码不能再建会话。`auth_sessions` 与旧聊天 `sessions` 表分离。
- **CSRF**：登录后 `/auth/me` 返回与会话绑定的 CSRF Token，前端只在内存中保存；写请求通过 `X-CSRF-Token` 提交；聊天、流式、multipart 上传、退出、改密和 Key 管理都覆盖。
- **登录限流**：按来源 IP 统计失败次数，默认 15 分钟窗口内最多 5 次失败，超过返回 429；达到上限时即使密码正确也暂时拒绝。每次尝试在校验前**原子预占名额**，并发请求无法绕过上限；活跃 IP 键最多 4096 个，内存有界；改密“当前密码”使用独立计数。单进程内存实现，重启清零；生产必须单 worker，并通过 systemd 的 `--proxy-headers --forwarded-allow-ips=127.0.0.1` 获取真实 IP。
- **请求体限制**：ASGI 入口在鉴权/JSON 解析前限制请求体：认证接口 16 KiB、其它接口默认 12 MiB（上传上限 + 2 MiB）；有 `Content-Length` 直接拒绝，chunked 写请求最多缓冲到上限后返回 413。登录/改密的 422 不变量不回显提交的密码或 API Key。
- **旧机制移除**：`CHATBOT_ADMIN_TOKEN` / `X-Admin-Token` 不再使用；`/api/providers/{id}/key` 由“登录 + CSRF”保护。浏览器不再保存管理员口令；旧 `.env` 中残留变量会被忽略。
- **数据**：`auth_account`、`auth_sessions` 与聊天/项目表同库；首次启动自动建表，旧表不改列；升级无需迁移旧数据。登录成功后访问全部现有聊天、文件、项目与交付包。
- **明确不做/边界**：仅 1 个账号，没有多用户、角色或 owner/成员隔离；服务器 root、`chat.db`、备份和 `.env` 仍可读数据；没有 MFA、登录审计日志、自助找回、注册或会话管理 UI（仅当前会话退出）；登录限流内存态重启清零。详见 [登录门禁安全复核](docs/security-audit-2026-12-29-single-account-auth.md) 与设计说明书第 10 章。

## Agent 怎么跑

```text
用户问题
  → 模型（带 5 个工具定义：search_web 与 4 个 create_* 文件工具）
  → 有 tool_calls：Repository 调 DeepSeek 搜索，或由文件服务生成文档，结果作为 role=tool 追加
  → 再次请求模型
  → 没有 tool_calls：得到最终回答，写库并返回
  → 最多 5 轮；超出后追加“直接回答”指令，去掉 tools 再请求一次
```

- 搜索失败不 500：`SearchError` 被循环捕获，以 `{"error": ...}` 交给模型降级回答；来源按 URL 去重；
- 一轮成功才写历史，失败不留半轮；生成的文件写入 `CHATBOT_FILES_DIR`，随 `AgentResponse.files` 返回并可在回复下方下载；
- 未知工具、坏 JSON 参数不抛异常；
- **本地 R1 适配器**：当 `should_use_local_json_tools()` 为真（本地 + `deepseek-r1` 且 `CHATBOT_OLLAMA_TOOL_MODE=auto/json`），`run_agent()` 不发送原生 `tools`，改用“system 注入协议 + `response_format=json_schema` → 服务端校验/执行固定工具 → 普通消息回传结果”；项目模式按白名单顺序执行并返回确定性文件清单。`qwen3` 与云端仍走原生 `tool_calls`；细节见设计说明书 6.6。

## 多模型切换与本地 Ollama

支持 `deepseek`、`kimi`、`glm`、`qwen` 四家云端与本地 `ollama`（第 5 个可选供应商）。请求体可带可选 `provider`；不传时使用 `CHATBOT_DEFAULT_PROVIDER`（模板默认 `deepseek`）。旧请求无需修改。

- 服务端 Key 来源：登录后在“API 密钥”弹窗保存的运行时 Key 优先，其次环境变量。DeepSeek 沿用 `CHATBOT_API_KEY`，其余为 `CHATBOT_KIMI_API_KEY`、`CHATBOT_GLM_API_KEY`、`CHATBOT_QWEN_API_KEY`；模型名与接口地址可在 `.env` 覆盖。
- 前端只传供应商 ID；`GET /providers` 只返回展示名、模型名、是否可用与 Key 来源，不含 Key 或 base_url；未配置 Key 的供应商置灰。
- 本地 Ollama 默认：`CHATBOT_OLLAMA_BASE_URL=http://127.0.0.1:11434/v1`、`CHATBOT_OLLAMA_MODEL=deepseek-r1:8b`、`CHATBOT_OLLAMA_TIMEOUT=180`、`CHATBOT_OLLAMA_TOOL_MODE=auto`。`/providers` 返回 `requires_key=false`；Key 弹窗显示“无需 Key”，保存/清除本地 Key 返回 400。未启动/未拉取/隧道断开时返回明确 503，可切回云端。
- 本地 R1 的思考字段（`reasoning` / `thinking` / `reasoning_content`）不混入最终回答；`<think>` 流式过滤只对本地供应商生效。
- **本地 R1 适配器**：原生请求不返回 `tool_calls`，故不发送原生 `tools`；由 system 协议 + `json_schema` 约束输出，服务端校验并执行固定工具，未授权/非法输出只纠正不执行。它是应用层协议，**不是原生 tool calling**。10 页项目实测约 107 s，PPTX 仅标题无要点（结构检查 PASS 不等于内容完整），需人工补齐；`qwen3:8b` 原生 tools 可作回退。
- `CHATBOT_MAX_HISTORY` 已生效：只把最近 N 轮（默认 20）发给模型，完整历史仍存 SQLite；本地上下文有限时可调小（如 8–10）。
- Agent 的 `search_web` 仍使用 DeepSeek 搜索接口，需要 DeepSeek Key；本地 Ollama 只省推理 API 费用，聊天/项目数据仍存在云服务器，台式机需开机联网。
- 部署到云服务器时，用受限 SSH 反向隧道把服务器 `127.0.0.1:11434` 转发到台式机；不开放 11434，不新增 Caddy 路由；真实配置与限制见 [本地大模型部署与项目交接](docs/本地大模型部署与项目交接.md)。

## 文件上传与产物生成

- 聊天与 Agent 支持可选 `attachment_ids`（最多 3 个）；输入框回形针上传 `.txt` / `.md` / `.docx`（单个默认 ≤10MB），服务端提取文本后以 `[附件：文件名]` 加入上下文。
- Agent 提供 `create_docx`、`create_pptx`、`create_pdf`、`create_xlsx` 四个服务端生成工具（python-docx / python-pptx / reportlab / openpyxl），不执行模型代码。
- 生成文件在回复下方可下载；`files` 元数据在 SQLite，刷新/重启后仍可下载；上传接口 `POST /api/files`，下载接口 `GET /api/files/{id}/download`，均需登录（写操作还需 CSRF）。
- 文件保存在 `CHATBOT_FILES_DIR`（生产 `/srv/chatbot/data/files`），随备份打包。方案 A 不区分文件归属，任何登录后的操作者都可下载全部文件。

## 项目交付工作台（P0）

- `/projects`：列表与新建（名称、一个问题、1–5 条验收标准、可选排除项/指令/默认模型、最多 3 篇资料）；`/projects/:id`：契约、Skill、资料、运行历史与检查。
- 内置 Skill：`defense-deck@1.0.0`（答辩 PPT 教练：8–12 页 PPT + 逐页讲稿/预判问答）；只允许 `create_pptx`、`create_docx`，工具白名单由服务端硬校验。
- 每次运行独立 `proj-*` 标识，**不写入聊天会话/消息**；模型、Skill 版本、耗时、步骤、来源、产物与检查保存在 `runs`。
- 交付包 zip：`README.md`、`manifest.json`、`check-report.md`、`sources.md`、`review-checklist.md`、`deliverables/`；白名单、SHA-256，不含 `.env`、Key、数据库、完整聊天或原始资料全文。
- 5 项确定性检查 + 6 项未检查项；真实 E2E 证据见 [docs/evidence/README.md](docs/evidence/README.md)；**FAIL 或无交付物导出返回 404，页面隐藏按钮；WARN 可导出**，但“可导出”不等于“可提交”。
- 边界：项目不可编辑/删除/归档、不可追加资料、无项目内连续聊天/侧栏分组；仅 1 个内置 Skill、无导入；不验证事实真伪与要点完整性；单账号共享所有权，不支持多人隔离。

## 测试与验证

```powershell
cd backend
python -m pytest -q          # 215 条，全部离线（假模型 + 替身搜索 + 本地生成文档）；单元 97 + 集成 118
```

- `tests/unit`：登录核心（scrypt 哈希/策略/账号生命周期/限流/CLI）、Agent 循环与工具白名单、本地 R1 适配器、Skill、上下文预算、5 项确定性检查与交付包、搜索/供应商/密钥、思考标签过滤与文档生成器。
- `tests/integration`：登录/退出/改密、Cookie 标志、CSRF、429 限流、会话过期、未登录与无注册入口、根路径与 `/api` 双挂载门禁、受保护文档、原有会话/文件/项目/导出/ Ollama 调用链路与旧库兼容。
- 前端：`npm run build` 通过（含登录页、改密弹窗、认证 store 与路由守卫）；本次还用无头 Edge 对登录页/错误密码/登录/API 密钥弹窗/改密/退出/未登录跳转/登录回跳/移动端与浅色主题做了本地走查。
- 真实 DeepSeek E2E 与本地 Ollama 证据见 [docs/evidence/README.md](docs/evidence/README.md)；本次登录门禁的本地检查记录见 [docs/security-audit-2026-12-29-single-account-auth.md](docs/security-audit-2026-12-29-single-account-auth.md)。
- 安全与隐私复核（2026-12-28）见 [docs/security-audit-2026-12-28.md](docs/security-audit-2026-12-28.md)：当前版本与文档无真实 Key、服务器地址或姓名学号；历史中未发现凭据或服务器地址，但 5 个早期提交的本机路径（含姓名，已移除）与旧提交作者邮箱仍在 Git 元数据中（是否重写历史待决定）。

## 分支与版本

| 分支/版本 | 内容 |
| --- | --- |
| `main`（`cb1cd42`） | 合入 PR #32：本地 Ollama、R1 受约束 JSON 适配器、FAIL/无交付物导出保护、部署脚本 LF 修复、199 项测试 |
| `main`（PR #33 合并提交 `8156704`：<https://github.com/txylearner/MachineFX/pull/33>；后续仅文档同步） | 单账号登录门禁、登录页与路由守卫、CSRF/限流/会话、账号 CLI、受保护文档、部署脚本与文档；测试 215 项；**已合并到 `main`，并于 2026-12-29 部署上线、完成账号初始化（用户确认，使用正常；助手未直接复验）** |
| 线上上一版 | 按上游记录为 `52d8bcc`（含本地 Ollama 通道；PR #32 合并后的 `cb1cd42` 以文档/合并记录为主）；2026-12-29 已部署单账号登录门禁版本并完成账号初始化（用户确认，使用正常） |

历史分支：`feat/agent-loop`、`feat/vue-ui`、`feat/multi-provider`、`feat/local-ollama`（PR #32 已合并）。

## 几个有意的取舍

- **方案 A（单账号）而不是多用户**：先解决“公网没有登录门禁”的核心风险，保持改动范围小、现有共享数据不迁移；代价是没有用户级隔离、成员权限和审计。多用户需要 owner/成员模型、全量接口归属校验与迁移，留作后续独立升级。
- **不引入密码库新依赖**：采用标准库 scrypt（64 MiB）而非 Argon2；部署不增加 PyPI 依赖，哈希串自带参数便于未来调整。安全边界与理由见登录门禁安全复核。
- **登录态用服务端会话 Cookie**：不用 localStorage 中的 JWT；方便退出、改密/重置后即时撤销、禁用/过期控制；代价是每请求查一次 SQLite（单机小规模可接受）并需 CSRF 防护。
- **第二页用 `/about`**：`/sessions` 是后端旧接口路径，前端管理页放 `/about` 避免冲突。
- **项目 API 只挂 `/api`**：`/projects` 同时是页面路径，避免刷新被 API 抢占。
- **项目运行不写聊天会话**：只写 `runs`，不污染会话列表。
- **检查只做确定性规则**：5 项检查不调用模型；WARN 如实展示；交付包 hash 只证明文件未改动；导出保护只拦 FAIL/无交付物，不宣称内容正确。
- **R1 适配器不冒充原生工具调用**：受约束 JSON 适配器服务端校验白名单与参数；PPTX 要点缺失与约 107 s 耗时如实写入文档与界面。

## 仓库卫生

`.gitignore` 忽略 `node_modules/`、`frontend/dist/`、`.env`、`*.db`、`__pycache__/`、`pytest-of-*/`、`provider_keys.json` 等。`.env`、`chat.db`、`provider_keys.json`、备份、`.venv`、旧 Caddyfile（含 Basic Auth 哈希）和登录密码不得提交或外传。`docs/examples/` 中的交付包样本来自公开资料的真实运行，已扫描确认不含 Key、服务器地址或完整聊天记录。上线与回滚步骤见 [单账号登录上线与服务器部署步骤](docs/单账号登录上线与服务器部署步骤.md)。
