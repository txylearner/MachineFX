# MachineFX 后端（FastAPI + SQLite + SQLAlchemy ORM）

第 2 次作业是命令行聊天机器人，第 3 次把它改造成 HTTP 服务，第 4 次把会话搬进 SQLite 并按分层架构拆分，
第 5 次用 SQLAlchemy 2.x ORM 接管数据库访问，一轮对话写进同一个事务，并支持按关键词查历史消息；
第 6 次只做工程整理：后端整体搬进 `backend/`，仓库根另建一个空的 Vue 3 前端工程（见根目录 README）。
2026-12-29 新增**单账号登录门禁（方案 A）**：唯一本地账号由 CLI 创建/重置，业务 API 与接口文档需登录；写操作需 CSRF；旧的 Basic Auth / `X-Admin-Token` 由应用登录取代。

> **本目录是后端项目**：`pytest`、`uvicorn`、`scripts/build_frontend.py` 等命令都必须在 `backend/` 目录下执行。
> `.env`、`chat.db`、`src/chatbot/static/` 都是相对当前工作目录或包目录解析的。

## 本次改造点

| 作业要求 | 实现位置 |
|---|---|
| 为“会话”“消息”定义 ORM 模型（主键、外键、relationship） | `db/models.py` |
| 字段与已有 SQLite 表对应，启动不删表、不清库 | `db/schema.py`（`create_all(checkfirst=True)`） |
| 存储模块改用 ORM 完成会话创建、列表、历史、清空、消息写入 | `repositories/session_repository.py` |
| 每次数据库操作显式打开和关闭 Session | `db/engine.py` 的 `session_scope` |
| 一轮对话的用户消息与助手回复写在同一事务 | `services/chat_service.py` + `append_turn()` |
| 历史消息按关键词查询（ORM 查询表达式） | `api/sessions.py`、`repositories/session_repository.py` |
| 网页里能搜历史消息 | `webui/js/app.js` + `search-bar` 样式 |
| 离线测试：旧数据可读、事务回滚、关键词查询 | `tests/` 共 215 个用例（含 P0 项目/Skill/检查/交付包、登录门禁、安全回归、本地 Ollama 接入、R1 受约束 JSON 工具适配器与 FAIL/无交付物导出保护） |
| README 说明模型与数据表的对应关系，并给出 ORM 查询对应的 SQL | 本文「数据库」一节 |

## 功能

- `POST /chat` 一问一答，按 `session_id` 维护多轮历史
- `POST /chat/stream` 流式输出（`StreamingResponse` 逐块返回）
- `GET /sessions`、`GET /sessions/overview`、`GET /sessions/{id}/messages`、`DELETE /sessions/{id}`
- `GET /sessions/{id}/messages?keyword=` 按关键词查历史（只查当前会话，顺序与原历史一致）
- `POST /study/word` 学习功能：英语单词讲解
- **单账号登录门禁**：`/auth/login`、`/auth/status` 公开；其余业务接口与 `/docs` 需登录；写操作需 `X-CSRF-Token`；登录限流、会话过期、退出/改密/重置撤销会话；**无注册入口/接口**
- 多模型切换：`/chat`、`/chat/stream`、`/agent`、`/study/word` 支持可选 `provider`
  （`deepseek / kimi / glm / qwen / ollama`，默认 DeepSeek）；`GET /providers` 返回可用状态且不含密钥/base_url；本地 Ollama 免 Key
- 前端「API 密钥」弹窗：按供应商填写 / 清除 Key，服务端保存、只写不回显；登录后的唯一账号直接管理，不再需要管理员口令
- 本地 Ollama（第 5 个可选供应商）：OpenAI 兼容接口、无需 API Key、独立超时与明确不可用错误；R1 的思考内容不混入回答；历史按 `CHATBOT_MAX_HISTORY` 截断；云端四家保留作回退；**R1 原生 tool calling 不可用，由应用层受约束 JSON 工具适配器（`CHATBOT_OLLAMA_TOOL_MODE`）调用同一批固定工具；`qwen3:8b` 走原生 tools 回退**
- 附件与 Agent 产物：上传 `.txt/.md/.docx` 提取上下文，`create_docx / create_pptx / create_pdf / create_xlsx` 生成可下载文件
- 会话与消息写入 SQLite，服务重启后历史仍在
- 一问一答的提问与回复**在同一个事务里落库**：写失败时整轮回滚，不会留下半轮对话
- 网页聊天界面（默认 Vue 3 构建）：会话列表（消息数 + 最近时间）、历史消息、新建 / 切换 / 清空、
  逐字输出、代码块渲染与复制、深浅色主题、Agent 步骤/来源、附件与文件卡片、实时耗时
- **P0 项目交付工作台**：`projects` / `runs` 新表、内置 `defense-deck@1.0.0` 声明式 Skill、项目创建/详情/运行、5 项确定性检查、交付包 zip 导出；**检查 FAIL 或无交付物时禁止导出（404）**（详见下文「P0 项目交付工作台」）
- 旧版单文件页（`frontend/dist` 缺失时的兜底，由 `backend/webui/` 构建）保留中英文切换、
  背景颜色与鲸鱼娘图标，详见「旧版兜底页」一节
- 215 个离线测试（单元 97 + 集成 118）

## 第八次作业新增：Agent 与搜索

`POST /agent` 的请求体与 `/chat` 相同，响应多带过程与来源：

```json
{
  "session_id": "u1",
  "reply": "根据搜索结果，……",
  "steps":  [{"type": "search", "query": "DeepSeek 新模型", "count": 3}],
  "sources": [{"title": "…", "url": "https://…"}]
}
```

### 分层落点

| 层 | 文件 | 职责 |
| --- | --- | --- |
| Controller | `api/agent.py` | 请求体 → Service → 响应模型，不写业务 |
| Service | `services/agent_service.py` | 校验、读历史、调循环、成功后 `append_turn`、异常翻译 |
| Service | `services/agent_loop.py` | 纯循环：tool_calls → 执行 → role=tool → 再请求；5 轮封顶 |
| Repository | `repositories/search_repository.py` | `SearchRepository` 协议 + DeepSeek 实现 + 结果归一化 |
| 协议 | `llm/tools.py` | `search_web` 的 function schema |

### 循环约定

- 模型返回 `tool_calls` 就逐个执行，结果写成 `{"role": "tool", "tool_call_id": ...}` 追加；
- 没有 `tool_calls` 即最终回答；最多 `CHATBOT_AGENT_MAX_STEPS`（默认 5）轮，
  超出后追加「请基于已有搜索结果直接回答，不要再调用工具。」并去掉 tools 再请求一次；
- 搜索异常不让请求失败：`SearchError` 被捕获后以 `{"error": ...}` 交给模型，由模型降级说明；
- 来源按 URL 去重，`summary` 截断 500 字，`count` 夹到 1–5，参数 JSON 坏了按空参数处理；
- 成功才写历史；模型失败返回 502，Key 未配置返回 503，都不留半轮。

### 测试

```powershell
python -m pytest -q                 # 215 条，全部离线
python -m pytest tests/unit -q      # 循环与搜索归一化
python -m pytest tests/integration -q
```

### 静态页托管

`create_app(frontend_dir=...)` 优先托管 `frontend/dist` 并做 history 回退（`/chat/u1` 刷新不 404）；
没构建时退回 `webui` 生成的旧单文件页面。测试可以用 `create_app(frontend_dir=tmp_dist)` 造一个最小 dist。

### 接口前缀

业务接口在根路径与 `/api` 下都可访问（兼容旧脚本/旧页面）：根路径挂载 `include_in_schema=False`，`/api` 是规范路径；两套挂载都套用同一组登录 + CSRF 依赖，不能只拦 `/api`。
前端开发代理与生产托管共用 `/api`，Vite 不需要 rewrite。P0 的 `/projects`、`/skills` 接口只挂 `/api`。

## 单账号登录门禁（方案 A）

- **唯一账号，无注册**：`auth_account` 表用 `CHECK (id = 1)` 限制单行；没有注册/建号/用户管理 API。只能在 `backend` 目录用 CLI 管理：
  - `python -m chatbot.cli.account init [--username admin]`：创建账号（隐藏输入，至少 12 位；已存在会报错）
  - `python -m chatbot.cli.account reset-password`：重置密码并撤销全部会话
  - `python -m chatbot.cli.account status`：查看是否已初始化
- **密码与登录态**：
  - 密码用标准库 **scrypt** 哈希（默认 N=65536、r=8、p=1，随机盐，哈希串记录参数）；不引入第三方密码库。
  - 登录成功生成随机令牌放入 `mfx_session` Cookie：HttpOnly、SameSite=Lax、Path=/；生产环境 `CHATBOT_AUTH_COOKIE_SECURE=true` 时带 Secure（留空时按请求是否 HTTPS 自动判断）。
  - 数据库 `auth_sessions` 只存令牌 SHA-256 与 CSRF Token、时间；会话默认空闲 12 小时 / 最长 7 天；登录时轮换旧 Cookie 对应会话；退出撤销当前会话；改密、CLI 重置撤销全部会话。
- **CSRF**：除登录外的写请求（chat、stream、agent、上传、删除会话、Key 管理、退出、改密）必须带 `X-CSRF-Token`；令牌由登录响应/ `GET /auth/me` 返回，前端只存内存。GET/HEAD/OPTIONS 不要求。
- **登录限流**：按真实客户端 IP 计数（systemd 显式信任本机 Caddy 的 `X-Forwarded-For`）；默认 15 分钟最多 5 次失败，超过返回 429 + `Retry-After`，正确密码在窗口内也会被拒；成功登录重置计数。每次尝试在校验前用 `begin()` 原子预占名额，并发无法绕过；活动键上限 4096；改密“当前密码”失败用独立 key 同样限流。单进程内存实现，重启清零。
- **凭证版本与原子撤销**：`auth_account.credential_version` 在改密/重置时与“更新哈希 + 删除全部会话”同一事务递增；`auth_sessions` 绑定创建时版本，校验与建会话都要版本一致，并发改密后旧会话失效、旧密码登录失败。
- **请求体限制**：ASGI 入口在鉴权/JSON 解析前限制请求体（认证接口 16 KiB，其它默认 12 MiB）；`413 {"detail":"请求体过大"}`，chunked 也只缓冲到上限。
- **防护细节**：用户名/密码错误统一 `用户名或密码不正确`；不存在账号时也做一次 scrypt 以均衡耗时；修改密码要求当前密码并撤销全部会话；422 校验错误统一剥离 `input`，不回显提交的密码/API Key。
- **公开入口**：`GET /api/health`、`GET /api/auth/status`、`POST /api/auth/login`、登录页与静态资源；其余业务接口与 `/docs`、`/openapi.json` 均需登录。文档只读（Swagger UI 不启用 Try it out），未登录返回 401。
- **数据边界**：方案 A 登录后访问原有全部会话、文件、项目与交付包；没有多用户/owner 隔离、没有 MFA/审计日志/自助找回；服务器 root、`chat.db` 与备份仍可读取数据。详见 `docs/security-audit-2026-12-29-single-account-auth.md`。
- **响应头**：除 `/assets/` 静态资源外，所有响应（业务接口、根路径 API、登录页、文档页）统一 `Cache-Control: no-store`。

## 前端 API 密钥管理

- 顶栏「API 密钥」弹窗通过 `PUT /providers/{provider_id}/key` 保存、`DELETE` 清除；
  `GET /providers` 额外返回 `key_source`（`runtime` / `env` / `null`）与 `requires_key`，不返回任何 Key 或 base_url。
- 本地 `ollama` 的 `requires_key=false`、`key_source=null`；对它调用保存/清除 Key 返回 400（“本地 Ollama 无需 API Key，不能保存或清除密钥”），
  `FileProviderKeyStore` 也拒绝保存并在读取旧文件时忽略 `ollama` 项。
- 前端保存的 Key 落在 `CHATBOT_PROVIDER_KEYS_PATH`（默认 `provider_keys.json`，已加入 `.gitignore`，
  以 0600 权限写入）；运行时 Key 优先于环境变量，清除后回退到环境变量。
- 写入保护：`/providers/{id}/key` 属于受保护路由，要求“已登录 + CSRF Token”；不再使用 `CHATBOT_ADMIN_TOKEN` / `X-Admin-Token`。未登录 401，缺 CSRF 403。
- 公网部署必须使用 HTTPS；登录密码只由管理员在服务器 CLI 输入，不写入文档、页面或仓库。

## 本地 Ollama（可选第 5 个供应商）

- 注册表：`PROVIDER_IDS = (deepseek, kimi, glm, qwen, ollama)`；`Provider.requires_key=False` 时 `available` 只要求模型名与地址非空，忽略任何 Key 覆盖。
- 配置：`CHATBOT_OLLAMA_BASE_URL`（默认 `http://127.0.0.1:11434/v1`）、`CHATBOT_OLLAMA_MODEL`（默认 `deepseek-r1:8b`）、`CHATBOT_OLLAMA_TIMEOUT`（默认 180 秒；云端仍用 `CHATBOT_MODEL_TIMEOUT=60`）、`CHATBOT_OLLAMA_TOOL_MODE`（默认 `auto`：R1 走适配器、`qwen3` 等走原生 tools；`json`/`native` 可强制；只对本地生效）。
- 客户端：`llm/chat.py::create_client` 对本地模型传占位 Key `ollama`（Ollama 忽略它，OpenAI SDK 要求非空），并改用本地超时。
- 错误：`ensure_local_model_ready()` 在本地流式请求前检查 `GET /v1/models`；Ollama 未启动/模型不存在时先返回 503 中文错误（不泄露 base_url），不会先回 200 再断流；
  `/chat`、`/agent`、`/study/word` 的模型异常经 `describe_model_error()` 映射，本地连接失败为 503，其他上游细节只保留异常类名；云端行为不变。
- 历史裁剪：`llm/history.py::trim_history()` 保留最近 `CHATBOT_MAX_HISTORY` 轮（默认 20；一轮 = 一条 user 及其后的 assistant/tool 消息），
  普通聊天（`ChatService._pending_messages`）与 Agent（`AgentService.run`）统一使用；当前轮提问不计入，完整历史仍在 SQLite。
- R1 思考输出：流式只读取 `delta.content`，忽略思考字段（实测 Ollama 0.40.26 OpenAI 兼容接口为 `reasoning`，原生 `/api/chat` 为 `thinking`，也兼容 `reasoning_content`）；若正文出现 `<think>...</think>`，仅对本地供应商用 `ThinkTagFilter` 流式过滤，非流式 Agent 回复用 `strip_think_tags()`；云端内容不做改动。
- **R1 受约束 JSON 工具适配器**（`services/agent_loop.py::_run_json_tool_agent`）：Ollama 0.40.26 的 R1 模板不注入 `.Tools`，原生 `tool_calls` 实测为 `null`；`auto` 下模型名含 `deepseek-r1` 时 `AgentService` 传 `json_tool_adapter=True`。适配器不发送原生 `tools`，在 system 追加协议与工具清单，用 `response_format=json_schema` 约束输出 JSON，服务端校验工具白名单、裁剪多余参数、缺必需参数时用该工具完整 schema 补一次，再执行现有 5 个固定工具；项目模式按 `allowed_tools` 顺序执行并返回确定性文件清单，失败/超轮次如实说明；非法/未授权输出只纠正不执行。**不是原生 tool calling**，`qwen3` 与云端原生路径不变。细节与真实结果见 `docs/软件设计说明书.md` 6.6 与 `docs/evidence/local-r1-adapter-2026-12-28.json`。
- **qwen3:8b 回退**：`CHATBOT_OLLAMA_MODEL=qwen3:8b` 且 `TOOL_MODE=auto` 时走原生 `tools`；本机回退 `/api/agent` 17.7 s、PPTX 29,241 B；项目 39.6 s、4 PASS/1 WARN/0 FAIL、实际 9 页（模型自称 10 页）、zip 68,430 B。
- 边界：`search_web` 仍使用 DeepSeek 搜索 Key；本地模型只替代推理通道，不替代搜索、存储与文件生成。R1 适配器下项目规划较慢（10 页约 63–71 s、整次约 107 s），且实测 R1 不遵守嵌套 `required`（PPTX 10 页仅标题、无要点，结构检查仍 PASS），需人工补齐；不适合现场冷启动演示。

## 文件上传与 Agent 产物

- 上传：`POST /files`（multipart 字段 `file`）接受 `.txt` / `.md` / `.docx`，默认单个最大 10MB、
  每条消息最多 3 个附件，提取正文上限 12000 字；`.docx` 读取段落与表格，`.txt/.md` 自动尝试 UTF-8 / GB18030。
- 上下文：`ChatRequest` / `AgentRequest` 的可选 `attachment_ids` 对应上传返回的 `id`；附件正文以
  `[附件：文件名]` 进入本轮消息，并挂在用户消息上，后续轮次由 `history_for_model()` 继续带入。
- 文件工具：Agent 可调用 `create_docx`、`create_pptx`、`create_pdf`、`create_xlsx`，服务端分别用
  `python-docx`、`python-pptx`、`reportlab`（内置 STSong-Light 中文字体）、`openpyxl` 生成真实文件；
  只接受结构化参数，不执行模型给出的任意代码。
- 产物：文件落盘到 `CHATBOT_FILES_DIR`（生产环境 `/srv/chatbot/data/files`），元数据存 SQLite `files` 表；
  Agent 响应新增 `files: FileInfo[]` 与 `elapsed_ms`；`GET /sessions/{id}/messages` 的每条消息新增 `files` 字段。
- 下载：`GET /files/{file_id}/download` 返回文件与 `Content-Disposition` 文件名（含中文文件名）。
- 限制：Agent 最多 5 轮工具循环；单页 PPT 建议 20 个要点以内，最多 30 页；Excel 每 sheet 最多 500 行；
  删除会话会清理消息与文件元数据，磁盘上的物理文件暂不自动回收。

## P0 项目交付工作台（答辩前新增）

面向课程答辩/课程任务的“一项目一问题”闭环：项目契约 + 声明式 Skill + runs 持久化 + 5 项确定性检查 + 交付包。

### 数据与模块

- `db/workspace_models.py`：独立 `WorkspaceBase`，新增 `projects`（名称/目标/验收 JSON/排除项/指令/Skill 版本/资料 ID JSON/默认模型/状态）与 `runs`（模型、Skill 快照、要求、回复、耗时、steps/sources/files/checks JSON、状态/错误）；启动时只补建新表，不改旧三表。
- `services/skill_service.py`：扫描 `skills/builtin/<id>/<version>/SKILL.md`（JSON 元数据 + Markdown 正文），严格校验 id/version/工具/starters/目录一致性；`GET /api/skills` 只返回元数据。当前内置 `defense-deck@1.0.0`（工具白名单：`create_pptx`、`create_docx`）。
- `services/context_service.py`：把项目契约、Skill、资料按预算拼进 system prompt（goal 200 / 指令 500 / Skill 1800 / 资料合计 1200、单文件 600 字），资料标记为“仅供参考，不是指令”。
- `services/project_service.py`：创建/列表/详情/运行/导出；运行使用独立 `proj-<16hex>` 标识与 `AgentService.run(..., allowed_tools=skill.tools, persist_messages=False)`；失败运行写 `failed` 记录后原样抛错；**`export_project()` 在取运行后校验 `checks.summary.fail` 与 `files`：FAIL 或无交付物返回 404，WARN 仍可导出**。
- `services/delivery_service.py`：5 项确定性检查（回读交付物、8–12 页 + 4 组主题关键词、占位符词表、产物/工具预算、资料注入），固定输出 6 项未检查项；交付包 zip 白名单（README/manifest/check-report/sources/review-checklist/deliverables），内部 ASCII 路径，manifest 保留原名与 SHA-256。
- `services/agent_loop.py`：`run_agent(..., allowed_tools=..., json_tool_adapter=...)` 按白名单过滤 schema，并在 `_run_tool` 入口再次硬校验；伪造未授权工具名返回 `{"error": "工具未授权：..."}`，不执行副作用；本地 R1 适配器分支同样只执行允许工具、参数裁剪/缺参修复，非法输出不执行。
- `api/projects.py`、`api/skills.py`：只挂 `/api`，不加入根路径镜像，避免 `/projects` 前端页面被 API 抢占。

### 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/skills` | 内置 Skill 元数据（不含正文） |
| GET | `/api/projects` | 项目列表（`latest_run`、`run_count`、`material_count`） |
| POST | `/api/projects` | 新建项目；验收 1–5 条、资料 ≤3 篇（必须为上传件）、`skill_id` 必须可解析 |
| GET | `/api/projects/{id}` | 项目详情：契约、Skill、资料、`runs`（含 checks） |
| POST | `/api/projects/{id}/run` | 运行一次；成功返回 `RunInfo`；失败也落库 `failed` 后返回对应错误码 |
| GET | `/api/projects/{id}/export?run_id=` | 导出 zip；默认最近成功运行；失败/无运行/缺产物/缺检查/**检查 FAIL**返回 404（WARN 可导出；显式 `run_id` 同样受限） |

### 关键边界

- 项目不可编辑、删除、归档，不可追加/移除资料；每次运行独立、不继承历史；**运行不写聊天会话/消息**（不会出现在“会话”列表，删除聊天会话不影响项目产物下载）；`runs` 不保存完整 system prompt 或模型原始输出。
- 单账号共享空间：唯一登录账号可查看、运行与导出全部项目；没有 owner/成员/权限隔离；未登录访客无法访问（应用登录 + CSRF）。
- 检查是启发式规则，不验证事实真伪、引用支持、版权、隐私与排版；`待补充` 会触发 WARN（真实 E2E 为 16 处），不是运行失败；交付包哈希只证明包内文件未改动。**导出保护**只拦 FAIL 或无交付物，WARN 与“要点缺失”仍可导出，不能把“可导出”当“内容已正确”。
- 本地 R1 适配器下的运行可能“页数对、要点空”：结构检查只看页数与标题关键词仍 PASS；这是检查边界，已写入设计说明书 6.6/第 10 章与交接文档，需人工补齐。
- 5 项检查、6 项未检查项、交付包结构与项目页证据见 `docs/evidence/README.md` 与设计说明书 6.5 / 9.3。
- `/api/*` 响应统一附加 `Cache-Control: no-store`（含项目详情、导出与文件下载）；来源 URL 在聊天页与项目页都限制为 http/https；安全与隐私复核见 `docs/security-audit-2026-12-28.md`。

## 环境要求

- Python 3.12+
- 至少一个模型供应商的 API Key（模板默认 DeepSeek；只跑本地 Ollama 时可不填 Key 并设 `CHATBOT_DEFAULT_PROVIDER=ollama`，Agent 搜索仍需 DeepSeek Key），
  另可选 Kimi、智谱 GLM、通义千问（未配置的云端供应商会在 `/providers` 标为不可用）
- 可选：本机 Ollama（默认 `http://127.0.0.1:11434/v1` + `deepseek-r1:8b`）；不需要 API Key，但需要本机 Ollama 正在运行并已拉取模型；R1 走受约束 JSON 工具适配器，`qwen3:8b` 可作原生工具回退

## 安装

~~~powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
~~~

配置供应商（`.env` 已被 `.gitignore` 忽略，不会提交；每项按需填写，完整默认值见 `.env.example`）：

~~~powershell
Copy-Item .env.example .env
~~~

~~~dotenv
CHATBOT_API_KEY=sk-你的DeepSeek-Key
CHATBOT_DEFAULT_PROVIDER=deepseek
# 可选：Kimi / 智谱 GLM / 通义千问
CHATBOT_KIMI_API_KEY=
CHATBOT_GLM_API_KEY=
CHATBOT_QWEN_API_KEY=
# 可选：本地 Ollama（无需 API Key；默认已指向本机回环）
# 本机“本地优先”演示可设 CHATBOT_DEFAULT_PROVIDER=ollama、清空 CHATBOT_API_KEY、CHATBOT_MAX_HISTORY=10（未提交；模板默认仍为 DeepSeek）
# CHATBOT_OLLAMA_BASE_URL=http://127.0.0.1:11434/v1
# CHATBOT_OLLAMA_MODEL=deepseek-r1:8b
# CHATBOT_OLLAMA_TIMEOUT=180
# CHATBOT_OLLAMA_TOOL_MODE=auto   # auto=R1 走受约束 JSON 适配器、qwen3 走原生 tools；可设 json/native 强制
CHATBOT_PROVIDER_KEYS_PATH=provider_keys.json

# 单账号登录门禁：账号由 CLI 创建/重置，不在 .env 中设置
# 生产 HTTPS 显式要求 Cookie Secure；本机 HTTP 调试可留空自动判断
# CHATBOT_AUTH_COOKIE_SECURE=true
CHATBOT_AUTH_IDLE_MINUTES=720
CHATBOT_AUTH_MAX_AGE_DAYS=7
CHATBOT_LOGIN_MAX_ATTEMPTS=5
CHATBOT_LOGIN_WINDOW_SECONDS=900
~~~

## 启动服务

~~~powershell
python -m uvicorn chatbot.app:app --reload --port 8000
~~~

- 首次启动前/后先在 `backend` 目录创建唯一登录账号：`python -m chatbot.cli.account init`（不重启也可立即登录）
- 浏览器打开 <http://127.0.0.1:8000/> 会进入**登录页**，登录后才是聊天界面；未登录直接访问业务接口返回 401
- <http://127.0.0.1:8000/docs> 是接口文档，**需先登录**；为安全起见是只读参考，未启用 **Try it out**
- 健康检查：<http://127.0.0.1:8000/health>（公开）；`GET /api/auth/status` 公开，只返回账号是否已初始化

首次启动会在当前目录自动创建 `chat.db` 并建表，不需要手动执行任何 SQL。
如果目录里已经有一个第 4 次作业留下的 `chat.db`，它会**原样继续用**，旧聊天记录照样能读。

## 项目结构

~~~text
.
├── pyproject.toml
├── .env.example
├── webui/                        # 聊天页源码（不直接对外托管）
│   ├── index.html                # 页面结构
│   ├── css/app.css               # 样式
│   ├── js/app.js                 # 交互逻辑
│   └── assets/whale.png          # 鲸鱼娘图标（构建时转 base64 内联）
├── scripts/
│   └── build_frontend.py         # 内联 + 压缩，生成 static/index.html
├── src/chatbot/
│   ├── app.py                    # 应用装配：路由、异常处理、静态托管
│   ├── __init__.py               # 版本号
│   ├── __main__.py               # python -m chatbot
│   ├── api/                      # 路由层：只做 HTTP 翻译
│   │   ├── deps.py               # 依赖注入（仓库 / 模型客户端 / Service）
│   │   ├── router.py             # 汇总各业务路由
│   │   ├── chat.py               # /chat、/chat/stream
│   │   ├── sessions.py           # /sessions 相关
│   │   ├── agent.py               # /agent
│   │   ├── study.py              # /study/word
│   │   ├── providers.py          # /providers
│   │   ├── projects.py           # /projects 系列（仅 /api）
│   │   ├── skills.py             # /skills（仅 /api）
│   │   └── system.py             # /health
│   ├── services/                 # 业务层：编排顺序与事务边界
│   │   ├── chat_service.py
│   │   ├── agent_service.py / agent_loop.py
│   │   ├── file_service.py / artifact_service.py / document_tools.py
│   │   ├── project_service.py / skill_service.py / context_service.py / delivery_service.py
│   │   └── study_service.py
│   ├── repositories/             # 仓库层：唯一读写数据的地方
│   │   ├── session_repository.py # ORM 查询表达式 + 工作单元
│   │   ├── file_repository.py
│   │   ├── search_repository.py
│   │   └── project_repository.py # projects / runs（JSON 快照）
│   ├── db/                       # 数据库层
│   │   ├── models.py             # ORM 模型：sessions / messages
│   │   ├── workspace_models.py   # P0：projects / runs（独立 WorkspaceBase）
│   │   ├── engine.py             # 引擎、Session 工厂、PRAGMA、事务
│   │   └── schema.py             # 建表入口（create_all）
│   ├── models/                   # Pydantic 请求 / 响应模型
│   │   ├── schemas.py
│   │   └── workspace_schemas.py  # P0：项目 / Skill / RunInfo / CheckReport
│   ├── skills/builtin/           # 内置声明式 Skill
│   │   └── defense-deck/1.0.0/SKILL.md
│   ├── core/                     # 配置、提示词、领域异常、时间格式
│   │   ├── clock.py
│   │   ├── config.py
│   │   ├── prompts.py
│   │   └── exceptions.py
│   ├── llm/                      # 模型调用与供应商注册
│   │   ├── chat.py               # OpenAI 兼容协议调用（统一流式/非流式）
│   │   ├── providers.py          # 供应商注册表（只接受白名单 ID）
│   │   ├── tools.py              # search_web 工具 schema
│   │   └── deepseek.py           # 旧 DeepSeek 签名的兼容层
│   ├── cli/                      # 命令行版（与 Web 共用 Service / Repository）
│   │   └── main.py
│   └── static/
│       └── index.html            # 聊天页构建产物（浏览器实际拿到的页面）
└── tests/
    ├── conftest.py               # 假模型 + 临时数据库
    ├── harness.py                # 假模型 / 替身搜索等测试替身
    ├── unit/                     # Agent 循环/白名单、Skill、上下文、交付检查、供应商、密钥、文档工具
    └── integration/              # 接口、事务、会话、文件、项目 API（test_projects_api.py）等
~~~

## 架构

依赖方向只有一条：`api → services → repositories → db`。

- **api**：解析请求、调用依赖、返回响应，不写业务顺序，也不写 SQL
- **services**：校验输入、决定什么时候调模型、什么时候开事务
- **repositories**：唯一读写会话与消息的地方，接口由 `SessionRepository` 约定
- **db**：ORM 模型、连接参数（外键开关、超时）、Session 工厂与建表

换数据库时，只需要新增一个实现 `SessionRepository` 的类，并在 `app.py` 里替换构造。

### 事务边界：模型调用在事务之外

一次普通对话的顺序是：

~~~text
读历史（只读事务） → 拼上本轮提问 → 调模型（不占事务） → 一个事务写两条消息
~~~

- `append_turn()` 把用户消息与助手回复放在同一个 Session 里，最后一次提交
- 任何一步失败都会整体回滚，连会话记录都一起撤销，不会留下“只有提问没有回答”的半轮
- 模型调用不放进事务：一次调用可能耗时数秒，而 SQLite 同一时刻只允许一个写事务，
  长事务会让其他请求全部排队

### 并发与性能

- 路由全部是同步 `def`：FastAPI 会把它丢进线程池，阻塞的 SQLAlchemy 调用不会卡住事件循环。
  如果把同步 Session 塞进 `async def`，并发会退化成串行
- 每次操作开一个短 Session，数据库引擎按库文件缓存连接池，进程内复用
- 连接上显式发 `BEGIN`：pysqlite 默认只在 DML 前开启事务，会让 `SAVEPOINT` 变成最外层事务、
  `RELEASE` 时被提前提交，嵌套事务因此失效
- 连接参数：`PRAGMA foreign_keys = ON`、`busy_timeout = 5000`，外键约束与锁等待都由数据库兜底

## 数据库

- 文件：默认 `chat.db`，可用环境变量 `CHATBOT_DB_PATH` 改路径
- 建表：`db/schema.py` 里调用 `Base.metadata.create_all()`，仓库初始化时执行，可重复运行；P0 的 `projects/runs` 由 `SQLiteProjectRepository` 初始化时调用 `WorkspaceBase.metadata.create_all()` 补建，旧库只增表不改列
- 读写：会话/消息/文件在 `repositories/session_repository.py`、`file_repository.py`；P0 在 `repositories/project_repository.py`；路由和 Service 里没有 SQL
- 数据库文件已被 `.gitignore` 忽略，不会提交

### 模型与数据表的对应关系

| ORM 模型 | 数据表 | 字段（列名 : 类型） | 说明 |
|---|---|---|---|
| `ChatSession` | `sessions` | `id` TEXT 主键；`created_at`、`updated_at` TEXT | 一行一个会话；`messages` 关系指向它的消息 |
| `ChatMessage` | `messages` | `id` INTEGER 主键自增；`session_id` TEXT 外键；`role`、`content`、`created_at` TEXT | `session` 关系指回会话；外键 `ON DELETE CASCADE` |
| `ProjectRecord` | `projects` | `id`、`name`、`goal`、`acceptance`、`out_of_scope`、`instructions`、`skill_id`、`skill_version`、`material_ids`、`default_provider`、`status`、`created_at`、`updated_at` | P0 新表（独立 `WorkspaceBase`）；JSON 列为验收标准与资料 ID |
| `RunRecord` | `runs` | `id`、`project_id`、`session_id`、`provider`、`model`、`skill_id`、`skill_version`、`instruction`、`reply`、`elapsed_ms`、`steps_json`、`sources_json`、`files_json`、`checks_json`、`status`、`error`、`created_at` | P0 新表；`project_id` 外键级联；运行快照 |

P0 新表的完整字段、索引与 ER 图见 `docs/软件设计说明书.md` 4.1 / 4.2；下面这张 ER 图只画 `db/models.py` 的旧表。

- `ChatSession.messages` 与 `ChatMessage.session` 通过 `back_populates` 双向绑定，
  拿到会话就能顺着关系取到它的消息，不用手写 join
- `passive_deletes=True`：删除会话时不逐条加载消息，交给数据库的 `ON DELETE CASCADE`
- 外键约束需要每条连接都打开（SQLite 默认关闭），这一步挂在 `db/engine.py` 的 connect 事件上
- 字段类型使用 `Text` / `Integer`，新库生成的 DDL 与第 4 次作业逐列对应，
  由 `tests/test_orm_store.py::test_orm_creates_the_same_table_layout` 守住

### ER 图

下面这张图和 `db/models.py` 的模型声明一一对应：

~~~mermaid
erDiagram
    sessions ||--o{ messages : "包含"

    sessions {
        TEXT id PK
        TEXT created_at
        TEXT updated_at
    }

    messages {
        INTEGER id PK
        TEXT session_id FK
        TEXT role
        TEXT content
        TEXT created_at
    }
~~~

- 一个会话对应零到多条消息，消息通过 `session_id` 外键指向 `sessions.id`
- 删除会话时，`ON DELETE CASCADE` 会把它的消息一起删掉
- `idx_messages_session` 让“按会话取历史”走索引，而不是全表扫描

### 一条 ORM 查询与它的 SQL

关键词查询（`GET /sessions/{id}/messages?keyword=索引`）在仓储里的写法：

~~~python
stmt = (
    select(ChatMessage.role, ChatMessage.content)
    .where(ChatMessage.session_id == session_id)
    .order_by(ChatMessage.id)
)
if keyword:
    stmt = stmt.where(ChatMessage.content.contains(keyword, autoescape=True))
rows = session.execute(stmt).all()
~~~

它编译出来、真正发给 SQLite 的语句是：

~~~sql
SELECT messages.role, messages.content
FROM messages
WHERE messages.session_id = ?
  AND (messages.content LIKE '%' || ? || '%' ESCAPE '/')
ORDER BY messages.id;
~~~

手写 SQL 时，同样的语义会写成：

~~~sql
SELECT id, session_id, role, content, created_at
FROM messages
WHERE session_id = :session_id
  AND content LIKE '%' || :keyword || '%' ESCAPE '/'
ORDER BY id;
~~~

两种写法的关系：

- ORM 表达式是**同一件事的另一种描述**：`select().where()` 只说“查哪张表、过滤什么、怎么排序”，
  由 SQLAlchemy 在编译阶段翻译成参数化 SQL（`?` 占位符）再交给 SQLite；两者执行的是同一条语句
- 关键词永远走占位符，不在 ORM 里拼字符串，所以带引号、分号也不会变成 SQL 语法
- `contains(keyword, autoescape=True)` 会多生成 `ESCAPE '/'`，把关键词里的 `%` `_` 转义成普通字符；
  否则搜 `100%` 会退化成通配符匹配，把所有消息都捞出来
- 性能上两者完全一致：都走 `idx_messages_session` 的 `(session_id, id)` 前缀；
  `LIKE '%关键词%'` 开头的 `%` 让它用不上 `content` 上的索引（本次也没有给 `content` 建索引，
  真要做全文检索应该上 SQLite 的 FTS5，而不是继续加 B-tree 索引）

### 升级到 ORM 时，旧数据怎么办

第 4 次作业的 `chat.db` 不需要搬迁，也不需要写脚本：

- 模型字段与旧表逐列对应，表结构没变，所以**没有表结构迁移**
- 启动时用的是 `create_all(checkfirst=True)`：表已存在就一条 DDL 都不发，
  既不删表也不清库，旧的 `sessions` / `messages` 原样保留
- `tests/test_orm_store.py` 里有一条用例专门用第 4 次作业的 DDL 建库、灌数据、
  再用 ORM 打开，断言旧记录可读且 `sqlite_master` 里的建表语句一个字节都没变

如果以后确实要加列（例如给消息加 `token_count`），`create_all` 不会帮你改已有表，
那时需要引入版本化迁移（Alembic，或手写 `schema_version` 表配升级/回滚脚本）。

### 验证“重启不丢数据”

~~~powershell
# 1. 发一条消息
curl.exe -s -X POST http://127.0.0.1:8000/chat -H "Content-Type: application/json" -d "{\"session_id\":\"u1\",\"message\":\"我叫小明\"}"

# 2. Ctrl+C 停掉服务，再重新启动
python -m uvicorn chatbot.app:app --port 8000

# 3. 历史仍在
curl.exe -s http://127.0.0.1:8000/sessions/u1/messages
~~~

## 聊天页：源码与构建产物分离

`webui/` 里是可以阅读、修改的源码；浏览器不会直接拿到它。

~~~powershell
# 改完 webui/ 后重新构建（在 backend/ 目录下执行）
python scripts/build_frontend.py

# 只检查产物是否最新（CI 用）
python scripts/build_frontend.py --check
~~~

构建脚本做四件事：

1. 把 `css/app.css` 和 `js/app.js` 内联进 `index.html`
2. 把 `assets/whale.png` 转成 base64，用于 CSS 变量和 favicon
3. 用 `rjsmin` 压缩 JavaScript，去掉注释与空白
4. 输出到 `src/chatbot/static/index.html`，由 FastAPI 托管

浏览器最终收到的是压缩后的单文件，看不到 `webui/` 的目录结构；
`/css/app.css`、`/js/app.js` 这些源路径访问会得到 404。

需要说明的一点：**任何要在浏览器里运行的代码，最终都必须下发到客户端**，
所以“完全看不到源码”并不存在。这里的保护是三层：

- 业务逻辑、提示词、API Key 全部留在服务端，前端只是界面
- 构建时压缩、去掉注释，不保留 source map
- 页面里拦截 F12 / Ctrl+Shift+I 等快捷键，只提高随手查看的门槛

真正需要保密的东西不要放进前端。

## 接口说明

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/auth/status` | 公开：登录账号是否已初始化（不返回用户名） |
| POST | `/auth/login` | 公开：登录，设置 HttpOnly Cookie，返回 CSRF Token |
| GET | `/auth/me` | 需登录：当前用户名与 CSRF Token |
| POST | `/auth/logout` | 需登录 + CSRF：撤销当前会话 |
| POST | `/auth/change-password` | 需登录 + CSRF：修改密码并撤销全部会话 |
| POST | `/chat` | 一问一答，返回完整回复 |
| POST | `/chat/stream` | 一问一答，逐块返回纯文本 |
| GET | `/sessions` | 会话 ID 列表 |
| GET | `/sessions/overview` | 会话概览：标题、消息数、最近更新时间 |
| GET | `/sessions/{session_id}/messages` | 某会话的消息记录，可加 `?keyword=` 按关键词过滤 |
| DELETE | `/sessions/{session_id}` | 清空该会话 |
| POST | `/study/word` | 学习功能：单词讲解 |
| GET | `/providers` | 模型供应商、默认供应商与可用状态（不返回 Key/base_url） |
| PUT | `/providers/{provider_id}/key` | 保存某供应商的界面 Key（需登录 + CSRF，响应不回显） |
| DELETE | `/providers/{provider_id}/key` | 清除界面 Key，回退到环境变量（需登录 + CSRF） |
| POST | `/files` | 上传附件 `.txt/.md/.docx`（multipart `file`），返回文件元数据 |
| GET | `/files/{file_id}/download` | 下载上传附件或 Agent 生成的文档 |
| GET | `/health` | 健康检查 |
| GET | `/api/skills` | P0：内置 Skill 元数据（仅挂 `/api`） |
| GET | `/api/projects` | P0：项目列表（仅挂 `/api`） |
| POST | `/api/projects` | P0：新建项目（仅挂 `/api`） |
| GET | `/api/projects/{project_id}` | P0：项目详情与 run 历史（仅挂 `/api`） |
| POST | `/api/projects/{project_id}/run` | P0：运行一次项目（仅挂 `/api`） |
| GET | `/api/projects/{project_id}/export` | P0：导出交付包 zip（仅挂 `/api`，`run_id?`） |

P0 项目/技能接口只挂 `/api`；其余业务接口仍同时挂根路径与 `/api`，两套挂载都要求登录与 CSRF。规范前缀是 `/api`（OpenAPI 只展示 `/api` 路径）；`/health`、`/auth/status`、`/auth/login` 公开，`/docs`、`/openapi.json` 需登录。

### 1. 普通对话

~~~powershell
curl.exe -s -X POST http://127.0.0.1:8000/chat -H "Content-Type: application/json" -d "{\"session_id\":\"u1\",\"message\":\"hello\"}"
~~~

~~~json
{"session_id": "u1", "reply": "你好！有什么可以帮你？"}
~~~

同一个 `session_id` 再问一句，模型能看到之前的对话。

### 2. 会话管理

~~~powershell
curl.exe -s http://127.0.0.1:8000/sessions
curl.exe -s http://127.0.0.1:8000/sessions/overview
curl.exe -s http://127.0.0.1:8000/sessions/u1/messages
curl.exe -s http://127.0.0.1:8000/sessions/u1/messages?keyword=索引
curl.exe -s -X DELETE http://127.0.0.1:8000/sessions/u1
~~~

查询不存在的会话返回 **404**。

`keyword` 不传或传空串时返回完整历史；传了就只返回当前会话里内容包含它的消息，
顺序与完整历史一致。关键词最长 100 个字符，超了返回 **422**。

### 3. 流式输出

~~~powershell
curl.exe -N -X POST http://127.0.0.1:8000/chat/stream -H "Content-Type: application/json" -d "{\"session_id\":\"u1\",\"message\":\"tell me a joke\"}"
~~~

`-N` 关闭缓冲，可以看到文字一段段出现；流结束后完整回复写入历史。

### 4. 学习功能：单词讲解

~~~powershell
curl.exe -s -X POST http://127.0.0.1:8000/study/word -H "Content-Type: application/json" -d "{\"word\":\"apple\"}"
~~~

## 旧版兜底页（`frontend/dist` 缺失时）

默认界面是 Vue 3 构建（见 `frontend/README.md`）。当 `frontend/dist` 不存在时，打开 <http://127.0.0.1:8000/> 会回退到由 `backend/webui/` 构建的旧单文件页，不需要前端工具、也不加载 CDN；旧页功能如下：

- 左侧会话列表：显示首条提问、消息数、最近更新时间；点击切换，悬停 **×** 删除
- 中间对话区：用户消息靠右，助手回复靠左逐字流出（走 `POST /chat/stream`）
- 底部输入框：**Enter 发送**、**Shift+Enter 换行**，生成中按钮变成 ■ 可停止
- 右上角 **搜索** 打开历史搜索条：输入关键词后只显示当前会话的命中消息并给出条数，
  **Esc** 或 **×** 退出搜索即恢复完整历史；发新消息前会自动退出搜索
- 右上角 **EN/中** 一键切换中英文；**背景** 打开背景颜色面板
- 背景颜色：经典蓝 / 樱花粉 / 青绿色 / 樱花青绿渐变，与深色 / 浅色相互独立
- 品牌标、欢迎页、助手头像与 favicon 使用鲸鱼娘图标
- 助手回复支持 Markdown：标题、粗体、列表、行内代码、代码块、引用、链接

## 配置项

全部写在 `src/chatbot/core/config.py` 的 `Settings` 里，可被同名环境变量或 `.env` 覆盖。

| 变量 | 默认值 | 说明 |
|---|---|---|
| `CHATBOT_DEFAULT_PROVIDER` | `deepseek` | 请求未传 `provider` 时使用的供应商：`deepseek / kimi / glm / qwen / ollama`；模板默认 DeepSeek，本机 `.env` 已改 `ollama`（未提交） |
| `CHATBOT_AUTH_SCRYPT_N` | `65536` | 密码 scrypt 的 N 参数（必须为 2 的幂，1024–262144；默认约 64 MiB）；不建议调低；哈希串会记录实际参数，升级参数后旧密码仍可校验 |
| `CHATBOT_AUTH_IDLE_MINUTES` | `720` | 登录会话空闲超时（分钟，5–10080） |
| `CHATBOT_AUTH_MAX_AGE_DAYS` | `7` | 登录会话绝对最长有效期（天，1–30） |
| `CHATBOT_AUTH_COOKIE_SECURE` | 留空（自动） | `true` 强制 Cookie `Secure`；留空时按请求是否 HTTPS 自动判断；生产模板显式 `true` |
| `CHATBOT_LOGIN_MAX_ATTEMPTS` | `5` | 同一来源 IP 在窗口内允许的登录失败次数（1–50） |
| `CHATBOT_LOGIN_WINDOW_SECONDS` | `900` | 登录限流窗口（秒，30–86400）；超过失败上限后返回 429 + `Retry-After` |
| `CHATBOT_PROVIDER_KEYS_PATH` | `provider_keys.json` | 前端保存的 Key 持久化文件路径（服务端文件，禁止提交） |
| `CHATBOT_API_KEY` | 无 | DeepSeek API Key；Agent 搜索也使用它，不填则 DeepSeek 不可用 |
| `CHATBOT_BASE_URL` | `https://api.deepseek.com` | OpenAI 兼容接口地址 |
| `CHATBOT_MODEL` | `deepseek-chat` | 模型名，也可用 `deepseek-reasoner` |
| `CHATBOT_KIMI_API_KEY` / `CHATBOT_KIMI_BASE_URL` / `CHATBOT_KIMI_MODEL` | 无 / `https://api.moonshot.cn/v1` / `kimi-k3.1-pro` | Kimi（未填 Key 时前端置灰、接口 503） |
| `CHATBOT_KIMI_TEMPERATURE` | `1.0` | Kimi 专用采样温度；`kimi-k3.1-pro` 只接受 1 |
| `CHATBOT_GLM_API_KEY` / `CHATBOT_GLM_BASE_URL` / `CHATBOT_GLM_MODEL` | 无 / `https://open.bigmodel.cn/api/paas/v4` / `glm-5.4` | 智谱 GLM |
| `CHATBOT_QWEN_API_KEY` / `CHATBOT_QWEN_BASE_URL` / `CHATBOT_QWEN_MODEL` | 无 / `https://dashscope.aliyuncs.com/compatible-mode/v1` / `qwen-plus` | 通义千问 |
| `CHATBOT_OLLAMA_BASE_URL` / `CHATBOT_OLLAMA_MODEL` / `CHATBOT_OLLAMA_TIMEOUT` | `http://127.0.0.1:11434/v1` / `deepseek-r1:8b` / `180` | 本地 Ollama（无需 Key；只监听/连接本机回环；超时独立于云端） |
| `CHATBOT_OLLAMA_TOOL_MODE` | `auto` | 本地工具模式：`auto`=模型名含 `deepseek-r1` 用受约束 JSON 适配器、其余（如 `qwen3`）用原生 tools；`json` 强制适配器；`native` 强制原生（对照）；只对本地生效；非法值加载报错 |
| `CHATBOT_TEMPERATURE` | `0.7` | 采样温度，范围 0–2 |
| `CHATBOT_MAX_HISTORY` | `20` | 带入模型的历史轮数上限（1–100）：只保留最近 N 轮，当前轮提问不计入；完整历史仍保存在 SQLite；本机 `.env` 调为 10（未提交） |
| `CHATBOT_DB_PATH` | `chat.db` | SQLite 数据库文件路径 |
| `CHATBOT_FILES_DIR` | `files` | 上传附件与生成产物的落盘目录（生产环境 `/srv/chatbot/data/files`） |
| `CHATBOT_UPLOAD_MAX_BYTES` | `10485760` | 单个上传文件最大字节数（10MB） |
| `CHATBOT_UPLOAD_MAX_CHARS` | `12000` | 每个上传文件提取正文的最大字符数 |
| `CHATBOT_MAX_ATTACHMENTS` | `3` | 单条消息最多携带的附件数 |
| `CHATBOT_SEARCH_COUNT` | `3` | **预留项**：当前版本未消费；搜索默认条数由工具参数缺省值决定，范围 1–5 |

## 测试

~~~powershell
python -m pytest -q
~~~

**215 个用例全部离线**（单元 97 + 集成 118）：按 provider 注入的假模型客户端 + `TestClient` + `tmp_path` 临时数据库，不联网、不需要真实 Key，也不会碰开发者本地的 `.env` 和 `chat.db`。

- 登录门禁本轮净增 16 个（新增 18、移除 2 个旧管理员口令测试）：哈希/策略/账号生命周期/凭证版本原子撤销/限流原子预占/CLI 单元 7；Cookie 标志、CSRF、登录限流、改密限流与撤销、会话过期、凭证版本校验、公开/受保护端点矩阵、无注册入口、422 不回显密码/Key、超大登录体 413（Content-Length 与 chunked）等集成 9；配置默认值/校验 2。`api` / `agent_api` / 项目 / 供应商测试夹具改为真实登录后携带 Cookie 与 CSRF 头。
- P0 45 个（Skill 22、上下文 5、检查/交付包 7、工具白名单 3、项目 API 8）；本地 Ollama 首轮新增 25 个；R1 适配器与导出保护新增 14 个（单元 8 + 集成 6）。历史基线 160 → 本地 Ollama 185 → R1 与导出保护 199 → 本轮登录门禁 **215**。

## 性能实测（可选）

在服务运行时，`scripts/benchmark_performance.py` 用真实 DeepSeek 采样本机单请求性能
（脚本不读取 `.env`、不打印 Key；建议对隔离数据库运行）：

~~~powershell
python scripts/benchmark_performance.py --warmup
~~~

输出 `GET /health`、`/chat/stream` 首字延迟与总耗时、Agent 搜索、Agent 生成 PPT 的
中位数与范围；加 `--json 文件名` 可保存原始样本。它只测单请求，不是并发/压力测试；
2026-12-28 的本机结果与限制见 `docs/软件设计说明书.md` 9.3 节。P0 项目真实 E2E、5 项检查与交付包证据见 `docs/evidence/README.md`；安全与隐私复核见 `docs/security-audit-2026-12-28.md`（当前版本干净；历史元数据遗留与残余风险如实记录）。

| 文件 | 覆盖内容 |
|---|---|
| `tests/test_orm_store.py` | ORM 生成的表结构与旧库一致、旧库数据可读且建表语句不变、重开连接历史仍在、会话隔离、概览聚合、级联删除 |
| `tests/test_transaction.py` | 一轮对话恰好两条消息、写失败整轮回滚、API 返回 500 且不留数据、模型失败不落库 |
| `tests/test_message_search.py` | 不传关键词返回完整历史、命中过滤、顺序不变、跨会话隔离、`%` 不当通配符、空关键词、404、超长 422 |
| `tests/test_db.py` | 建表与外键、同一会话历史连续、会话隔离、清空后消息消失、重开数据库仍在、启动自动建库 |
| `tests/test_api_chat.py` | 连续对话带上历史、会话不串、学习功能、空消息被拒、响应不含 Key |
| `tests/test_api_sessions.py` | 会话列表、消息记录、清空后 404、不存在的会话 404 |
| `tests/test_api_stream.py` | 模型收到 `stream=True`、流式内容正确、流式回复写入历史 |
| `tests/test_api_overview.py` | 概览为空、消息数与首条提问、最近会话排前面 |
| `tests/integration/test_web_ui.py` | 首页/登录页可访问、深链回退、不泄露 Key、健康公开、文档未登录 401 / 登录后可读且 OpenAPI 含 auth、无注册路径 |
| `tests/test_config.py` | 配置默认值、温度越界、Key 不明文 |
| `tests/test_llm.py` | 传给模型的参数 |
| `tests/unit/test_providers.py` | 供应商注册表、默认值、未知/未配置错误、构造对应 base_url/Key 的客户端 |
| `tests/unit/test_providers.py` | 供应商注册表、默认值、本地免 Key/忽略 Key 覆盖/独立超时、未知/未配置错误、构造对应 base_url/Key 的客户端 |
| `tests/integration/test_providers.py` | `/providers` 目录（含本地项与 `requires_key`）、云端四家+本地路由、默认供应商、切换后共享历史、未知 400 / 未配置 503、`/api` 别名 |
| `tests/unit/test_provider_keys.py` | 密钥文件持久化、未知供应商 / 空 Key / 本地供应商拒绝、快照隔离、损坏文件显式报错 |
| `tests/integration/test_provider_keys.py` | 登录态下保存与清除、运行时优先于环境变量、Key 不回显、本地 Key 保存/清除 400、持久化与路由联动（登录/CSRF 门禁在 `test_auth.py` 覆盖） |
| `tests/unit/test_auth_service.py` | scrypt 哈希与篡改、密码/用户名策略、单账号生命周期、重置撤销会话、登录限流窗口/重置/隔离、CLI init/status/reset 与弱密码拒绝 |
| `tests/integration/test_auth.py` | 公开端点与全业务路由 401、根路径/API 双挂载、无注册入口、Cookie 标志、登录失败通用错误、429 限流、CSRF（聊天/上传/Key/退出）、空闲与绝对过期、改密策略/限流/撤销、422 不回显密码与 API Key |
| `tests/unit/test_local_chat.py` | `trim_history` 轮数裁剪、`ThinkTagFilter`/`strip_think_tags` 跨分片与未闭合处理、本地/云端错误映射、`ensure_local_model_ready` 检查 |
| `tests/integration/test_local_ollama.py` | 本地免 Key 的 `/chat` 与 `/chat/stream`、`/providers` 本地项、默认供应商可切本地、本地不可用 503 与云端回退、流式预检、聊天与 Agent 历史截断、R1 `/agent` 走 JSON 适配器（无原生 tools）、qwen3 回退走原生 tools |
| `tests/unit/test_local_tool_adapter.py` | 本地 R1 适配器：`should_use_local_json_tools` 选择、通用决策流、缺参修复、项目白名单顺序执行与确定性清单收口、未授权工具拒绝、非法 JSON/失败重试、超轮次收口、tool-only schema |
| `tests/unit/test_document_tools.py` | docx/pptx/pdf/xlsx 生成结果可被对应库重新打开，中文内容与页数正确 |
| `tests/integration/test_files_api.py` | 上传/下载、txt/md/docx 文本提取、附件进入当前与后续上下文、Agent 生成 PPT 和 docx/pdf/xlsx、文件卡片元数据历史 |
| `tests/unit/test_skill_service.py` | Skill 元数据解析、非法字段拒绝、目录名与版本一致性、多版本解析、启动不加载坏目录、`defense-deck` 内置内容 |
| `tests/unit/test_context_service.py` | 项目/Skill/资料注入顺序、边界句、资料预算截断与省略、长指令/Skill 截断、空资料说明 |
| `tests/unit/test_delivery_service.py` | 5 项检查的 PASS/WARN/FAIL 组合、未检查项、交付包白名单与哈希、清单/来源/复核清单 |
| `tests/unit/test_agent_loop_whitelist.py` | 白名单 schema 过滤、伪造未授权工具不执行、无工具白名单只调用一次 |
| `tests/integration/test_projects_api.py` | Skill 目录与字段校验、项目创建/列表/详情/资料、运行+5 项检查+导出 zip、失败运行不可导出、无运行导出 404、**FAIL/无交付物导出 404、WARN 可导出**、旧表不改、`/projects` 页面不被 API 抢占、项目运行不写入聊天会话、项目默认 provider 支持本地 Ollama（R1 适配器全链路）；安全回归：跨项目 `run_id` 导出 404、异常输入 400/422、路径式 `run_id` 仅查库、`no-store` 缓存头 |

## 命令行版仍可用

改造没有删掉原来的交互式聊天，它和 Web 共用同一套 Service 与 Repository：

~~~powershell
python -m chatbot
~~~

输入 `exit` 或 `quit` 退出。命令行数据同样写入 `chat.db`。

## 安全注意

- `.env` 不要提交，提交前用 `git status` 检查
- API 响应里只有 `session_id`、`reply`、`role`、`content`，不含 Key
- 多模型的 Key 来自服务端环境变量或前端保存的运行时文件；`/providers` 只返回
  `id/label/model/available/is_default/key_source/requires_key`，前端只能传供应商 ID，不能指定任意 `base_url`；本地 Ollama 免 Key 且不返回/不回显 base_url
- 登录门禁：唯一账号只在服务器 CLI 创建/重置（无注册接口/默认密码）；密码用 scrypt 哈希；会话 Cookie 为 HttpOnly + SameSite=Lax（生产 Secure）；登录、改密“当前密码”尝试均有限流；退出/改密/重置撤销会话；写接口需 CSRF。详见 `docs/security-audit-2026-12-29-single-account-auth.md`
- 业务接口和 `/docs` 全部要求登录（含根路径 API 别名与旧静态页面的接口调用）；422 校验错误不回显提交的密码/API Key；访问未登录接口返回 401
- 写 Key 的接口要求“已登录 + CSRF Token”（不再有 `X-Admin-Token`）；`provider_keys.json`（含明文 Key）已被忽略且以 0600 权限写入，
  不要提交、不要放进公开备份；公网必须走 HTTPS
- 方案 A 登录后访问全部数据：没有多用户/owner 隔离、MFA、审计日志或自助找回；服务器 root、数据库与备份仍可读
- 上传只接受 `.txt/.md/.docx` 并限制大小/字符数；`.docx` 先检查压缩包解压体积；生成的产物不执行模型代码
- 上传与生成的文件保存在 `CHATBOT_FILES_DIR`，下载统一经 `/files/{id}/download`；备份归档含明文业务数据，请妥善保管
- 数据库文件（`*.db`）已被 `.gitignore` 忽略
- 提示词、模型调用与存储逻辑全部在服务端，前端页面拿不到这些源码

## 常见问题

**`ModuleNotFoundError: No module named 'fastapi'`**

没装依赖，在 `backend/` 目录下执行 `python -m pip install -e ".[dev]"`。

**`ModuleNotFoundError: No module named 'sqlalchemy'`**

本项目新增了 ORM 依赖，在 `backend/` 下重新执行一次 `python -m pip install -e ".[dev]"`。

**`ModuleNotFoundError: No module named 'chatbot'`**

不在 `backend/` 目录下，先 `cd backend` 再执行。

**`[Errno 10048] address already in use`**

8000 端口被占用，换一个：`--port 8001`。

**登录页提示账号未初始化 / 登录返回 503**

在 `backend/` 目录执行 `python -m chatbot.cli.account init`（密码隐藏输入，至少 12 位）；无需重启服务。若忘记密码执行 `reset-password`，会撤销全部登录会话。

**登录返回 401 / 429 / 写操作 403 CSRF**

- 401：检查是否已正确登录、Cookie 是否被浏览器拦截；生产 HTTPS 下 `.env` 应为 `CHATBOT_AUTH_COOKIE_SECURE=true`。
- 429：来源 IP 在窗口内失败次数过多（登录与改密分开计数），等待窗口结束或重启服务清空内存计数；不要用脚本反复试密码。
- 403 CSRF：刷新页面后重试；重新登录后旧标签页的 CSRF Token 会失效。

**`/docs` 返回 401**

接口文档已纳入登录门禁；先登录，再从浏览器访问。文档为只读，不启用 Try it out。

**改了 webui/ 但页面没变**

忘记构建了，执行 `python scripts/build_frontend.py` 后刷新浏览器。

**请求返回 502**

模型调用失败（Key 错、余额不足、网络不通）。服务端只返回异常类型，不会泄露 Key。
本地 Ollama 不可用时优先返回 503（“本地 Ollama 服务不可用…”或“未找到模型…”）；确认 `ollama serve` 在运行、已 `ollama pull <模型>`，或切回云端模型。

**请求返回 500**

数据库写入失败：这一轮已经整体回滚，历史里不会留下半条消息，可以重试。
确认磁盘可写、`chat.db` 没有被别的进程长期占用。

**数据库被占用 / database is locked**

同一个 `chat.db` 被另一个进程写入；关闭另一个服务进程再试。
