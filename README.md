# MachineFX · 多模型 Agent（Vue 3 + FastAPI）

第八次作业：把聊天机器人升级成**能调用搜索工具的 Agent**，并为它重写一套带路由与状态管理的 Vue 前端。
第 2～7 次的演进（CLI → FastAPI → SQLite → ORM → Vue → 提交板）保留在仓库历史里。
答辩前又加上了 **P0 项目交付工作台**：一项目一问题、版本化 Skill、运行台账、确定性检查与可解压交付包。

- `backend/`：FastAPI + SQLAlchemy + SQLite；`search_web` 搜索工具、`POST /agent` 最多 5 轮的循环，以及四个 Office/PDF 文档生成工具；支持 5 个供应商（4 家云端 + 本地 Ollama）；本地 R1 走应用层受约束 JSON 工具适配器（非原生 tool calling）
- `frontend/`：Vue 3 + Vite + Vue Router + Pinia + Naive UI；`/chat/:sessionId?`、`/about`、`/projects`、`/projects/:id` 与 404 页
- 多模型切换：DeepSeek / Kimi / 智谱 GLM / 通义千问 + 本地 Ollama 通过服务端配置接入，前端模型选择器切换；示例/生产模板默认仍为 DeepSeek，本机 `.env` 已按“本地优先”改为 `ollama`（未提交）；
  顶栏“API 密钥”按钮可在网页填写云端各家 Key（服务端保存、只写不回显、需管理员口令）；本地 Ollama 免 Key
- P0 项目交付：`projects` / `runs` 新表、内置 `defense-deck@1.0.0` Skill、5 项确定性检查与 6 项未检查项、zip 交付包（`manifest.json`、`check-report.md`、`review-checklist.md`、交付物等）；**确定性检查 FAIL 或没有交付物时禁止导出（404，前端隐藏按钮并提示，WARN 仍可导出）**；真实 DeepSeek E2E 证据在 `docs/evidence/`
- 本地 R1 适配器（已上线 `52d8bcc`，PR #32 待合并；2026-12-28 晚）：`deepseek-r1:8b` 原生 tool calling 不可用（Ollama 0.40.26 模板不注入 tools），应用层用 `response_format=json_schema` 受约束 JSON 调用同一批固定工具，服务端校验白名单/裁剪参数/缺参修复；本地 `defense-deck` 约 107 s（PPTX 仅标题无要点，需人工补齐）；`qwen3:8b` 保留为原生工具回退；线上经受限 SSH 反向隧道作为可选通道，默认供应商仍为 DeepSeek
  zip 交付包（`manifest.json`、`check-report.md`、`review-checklist.md`、交付物等）；真实 DeepSeek E2E 证据在 `docs/evidence/`

## 仓库与设计文档

- GitHub 仓库：<https://github.com/txylearner/MachineFX>
- 软件设计说明书（公开脱敏版）：[docs/软件设计说明书.md](docs/软件设计说明书.md)
- P0 真实运行证据：[docs/evidence/README.md](docs/evidence/README.md)（E2E、浏览器记录、本地 R1 适配器与线上部署证据；不含 Key/服务器地址）
- 真实交付包样本：[docs/examples/machinefx-defense-deck-delivery.zip](docs/examples/machinefx-defense-deck-delivery.zip)（10 页 PPT + 讲稿 + 检查报告 + 清单）
- 安全与隐私复核：[docs/security-audit-2026-12-28.md](docs/security-audit-2026-12-28.md)（当前版本核对、历史元数据遗留、本地适配器/导出保护增量复核、残余风险）
- 本地大模型（Ollama）部署与项目交接（**已 push、PR #32、部署线上 `52d8bcc`；反向隧道与本地 R1 已验证；记录见交接文档 9.9**）：[docs/本地大模型部署与项目交接.md](docs/本地大模型部署与项目交接.md)

> 说明：当前版本（HEAD）与文档不包含真实服务器地址、域名、API Key、管理员口令或个人信息；部署用占位符与本地生成配置。Git 旧提交历史中的本机路径（已移除）与作者邮箱遗留、以及本轮安全加固见 [安全与隐私复核记录](docs/security-audit-2026-12-28.md)。

后端是一个标准的 **src 布局** Python 项目：`backend/src/chatbot/` 是包，`backend/tests/` 与它平级，
`backend/pyproject.toml` 是唯一配置源；先 `pip install -e ".[dev]"` 才能 import（不再用 `pythonpath` 兜底）。

## 快速开始

### 1. 后端（8000）

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env        # 至少填一个供应商的 Key（模板默认 DeepSeek）；只跑本地可清空 Key 并设 CHATBOT_DEFAULT_PROVIDER=ollama
python -m uvicorn chatbot.app:app --reload --port 8000
```

- 接口文档：<http://127.0.0.1:8000/docs>
- 健康检查：<http://127.0.0.1:8000/health>

### 2. 前端（开发 5173）

```powershell
cd frontend
npm install
npm run dev                        # http://localhost:5173
```

开发期 Vite 把 `/api` 原样转发到 `127.0.0.1:8000`（见 `vite.config.js`），前端只认一个 base，不需要 rewrite。

### 3. 生产（8000 同时托管前后端）

```powershell
cd frontend
npm run build                      # 产物在 frontend/dist
cd ../backend
python -m uvicorn chatbot.app:app --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000> 就是新界面；`/chat/u1` 这类深链由后端回退到 `index.html`，刷新不会 404。
还没 `npm run build` 时，8000 会自动退回旧的单文件聊天页，保证服务可用。
项目交付工作台在 <http://127.0.0.1:8000/projects>；项目/技能接口只在 `/api` 下（`/api/projects`、`/api/skills`），不会抢占 `/projects` 页面。

也可以直接 `start.ps1` 一键起后端 + 前端开发服务器。

## 部署到服务器

面向 Ubuntu 22.04 云服务器的部署文件在 [deploy/README.md](deploy/README.md)：

- `deploy/package_release.py`：本地构建前端并打包上传用的发布 tar.gz；
- `deploy/install.sh`：安装 Python 3.12、依赖、systemd 服务与备份定时器；
- `deploy/configure-caddy.sh`：生成 Caddy 配置，自动申请 HTTPS 证书并启用临时 Basic Auth；
- `deploy/backup.sh`：每天备份 SQLite、运行时 Key、上传/生成文件与生产 `.env`。

本地打包示例：

```powershell
backend\.venv\Scripts\python.exe deploy\package_release.py
```

## 目录结构

```text
第8次作业/
├── backend/                    # Python 项目根（src 布局）
│   ├── pyproject.toml          # 元数据 / 依赖 / entry / pytest / ruff / mypy
│   ├── src/chatbot/
│   │   ├── api/                # Controller：chat / sessions / study / system / agent / providers / projects / skills
│   │   ├── services/           # Service：chat / agent / file / document_tools / artifact / study / project / skill / context / delivery
│   │   ├── repositories/       # Repository：session_repository / file_repository / search_repository / project_repository
│   │   ├── models/             # Pydantic 出入参：schemas.py + workspace_schemas.py
│   │   ├── skills/builtin/     # 内置声明式 Skill：defense-deck/1.0.0/SKILL.md
│   │   ├── core/               # config / exceptions / prompts / clock
│   │   ├── db/ llm/            # ORM 引擎与模型调用（含 workspace_models、文件元数据、供应商注册表与工具 schema）
│   │   └── app.py              # 应用装配（create_app / app）
│   ├── tests/unit/             # Agent 循环/白名单、Skill、上下文、检查与交付包、搜索/供应商/密钥、文档生成器
│   ├── tests/integration/      # 接口链路（TestClient），含项目 API 8 项
│   └── webui/                  # 旧聊天页源码，作为 dist 缺失时的兜底
├── frontend/                   # Vue 3 工程
│   └── src/
│       ├── api/                # client.js（统一 base/错误/项目接口）+ stream.js
│       ├── stores/             # chat.js（会话/消息/Agent）、ui.js（主题/侧栏）
│       ├── router/index.js     # 路由表（chat / about / projects / projects/:id / 404），视图全部懒加载
│       ├── views/              # ChatView / SessionsView / ProjectsView / ProjectDetailView / NotFoundView
│       ├── utils/              # format.js、projects.js（时间/耗时/检查汇总/安全链接）
│       └── components/         # 侧栏、头部、消息、气泡、输入、空状态、AgentSteps、FileCards、ProviderKeyModal、ProjectFormModal
├── deploy/                     # 服务器部署脚本、systemd 单元、Caddy 模板与部署说明
├── docs/                       # 脱敏设计说明书、images/ 截图、benchmarks/ 性能样本、evidence/ P0 证据、examples/ 交付包样本
└── README.md
```

## 接口

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| POST | `/agent` | Agent 循环，返回 `reply + steps + sources` |
| POST | `/chat` | 一问一答（原有） |
| POST | `/chat/stream` | 流式回复（原有） |
| GET | `/sessions`、`/sessions/overview`、`/sessions/{id}/messages?keyword=` | 会话与历史（原有） |
| DELETE | `/sessions/{id}` | 删除会话（原有） |
| POST | `/study/word` | 单词讲解（原有） |
| GET | `/providers` | 模型供应商与可用状态（不含密钥） |
| PUT / DELETE | `/providers/{id}/key` | 保存 / 清除某供应商的界面 Key（需 `X-Admin-Token`） |
| POST | `/files` | 上传 `.txt` / `.md` / `.docx` 附件，提取文本供后续提问使用 |
| GET | `/files/{id}/download` | 下载上传附件或 Agent 生成的文档 |
| GET | `/api/skills` | 内置 Skill 元数据列表 |
| GET | `/api/projects` | 项目列表（含 run_count / latest_run） |
| POST | `/api/projects` | 新建项目（契约 + Skill + 资料 ID） |
| GET | `/api/projects/{id}` | 项目详情（契约、Skill、资料、runs） |
| POST | `/api/projects/{id}/run` | 运行一次项目（Agent；同步返回 RunInfo + checks） |
| GET | `/api/projects/{id}/export?run_id=` | 导出交付包 zip（默认最近成功运行） |
| GET | `/health`、`/docs`、`/openapi.json` | 系统 |

原有接口在 `/api` 前缀下再挂一份（`/api/agent`、`/api/sessions` …，不重复进 OpenAPI），
这样开发代理和生产托管用同一个 base；**P0 项目与技能接口只挂 `/api`**，避免 `GET /projects` 抢占 `/projects` 页面。

## Agent 怎么跑

```text
用户问题
  → 模型（带 5 个工具定义：search_web 与 4 个 create_* 文件工具）
  → 有 tool_calls：Repository 调 DeepSeek 搜索，或由文件服务生成文档，结果作为 role=tool 追加
  → 再次请求模型
  → 没有 tool_calls：得到最终回答，写库并返回
  → 最多 5 轮；超出后追加“直接回答”指令，去掉 tools 再请求一次
```

- 搜索失败不 500：`SearchError` 被循环捕获，以 `{"error": ...}` 交给模型，由模型降级回答；
- 来源按 URL 去重，`summary` 截断到 500 字，`count` 夹到 1–5；
- 一轮成功才写历史，失败不留半轮；
- 生成的文件写入 `CHATBOT_FILES_DIR`，随 `AgentResponse.files` 返回并在回复下方展示；
- 未知工具、坏 JSON 参数都不抛异常。
- **本地 R1 适配器**：当 `should_use_local_json_tools()` 为真（本地 + `deepseek-r1` 且 `CHATBOT_OLLAMA_TOOL_MODE=auto/json`），`run_agent()` 不发送原生 `tools`，改用“system 注入协议 + `response_format=json_schema` → 服务端校验/执行固定工具 → 普通消息回传结果”；项目模式按白名单顺序执行并返回确定性文件清单，不再调模型总结。`qwen3` 与云端仍走原生 `tool_calls`。细节见设计说明书 6.6。

## 多模型切换

支持 `deepseek`、`kimi`、`glm`、`qwen` 四家云端与本地 `ollama`（第 5 个可选供应商）。请求体可以带可选的 `provider` 字段，
不传时使用 `CHATBOT_DEFAULT_PROVIDER`（模板默认 `deepseek`；本机 `.env` 已改为 `ollama` 做本地演示）；旧请求无需修改。
不传时使用 `CHATBOT_DEFAULT_PROVIDER`（默认 `deepseek`；本地 Ollama 是可选通道，不改变默认值）；旧请求无需修改。

- 服务端 Key 来源：前端弹窗保存的运行时 Key 优先，其次环境变量。DeepSeek 沿用 `CHATBOT_API_KEY`，其余为
  `CHATBOT_KIMI_API_KEY`、`CHATBOT_GLM_API_KEY`、`CHATBOT_QWEN_API_KEY`；
  模型名与接口地址也都能用 `.env` 覆盖，完整清单见 `backend/.env.example`。
- 前端只传供应商 ID，`GET /providers` 只返回展示名、模型名和是否可用，不含 Key 或 base_url。
  输入区上方的“模型”下拉框把未配置的供应商置灰，选择写入 localStorage；普通聊天、流式与 Agent 共用这次选择。
- 本地 Ollama：默认 `CHATBOT_OLLAMA_BASE_URL=http://127.0.0.1:11434/v1`、`CHATBOT_OLLAMA_MODEL=deepseek-r1:8b`、`CHATBOT_OLLAMA_TIMEOUT=180`、`CHATBOT_OLLAMA_TOOL_MODE=auto`（`auto`=R1 用受约束 JSON 适配器、`qwen3` 等用原生 tools；`json`/`native` 可强制；云端始终原生）；
  `/providers` 返回 `label="本地 Ollama"`、`requires_key=false`、`key_source=null`，不返回 base_url。前端“API 密钥”弹窗对本地项显示“无需 Key”，
  保存/清除本地 Key 的接口返回 400。Ollama 未启动、模型未拉取或隧道断开时，聊天/Agent/项目运行会返回明确的 503 中文错误，可切回云端。
  `/providers` 返回 `label="本地 Ollama"`、`requires_key=false`、`key_source=null`，不返回 base_url。前端“API 密钥”弹窗对本地项显示“无需 Key”，
  保存/清除本地 Key 的接口返回 400。Ollama 未启动、模型未拉取或隧道断开时，聊天/Agent/项目运行会返回明确的 503 中文错误，可切回云端。
- 本地 R1 的思考字段（Ollama 0.40.26 OpenAI 兼容接口为 `reasoning`，原生接口为 `thinking`；也兼容 `reasoning_content`）不会混入最终回答；正文中若出现 `<think>...</think>`，仅对本地供应商做流式过滤并保留最终答案。
- 本地 R1 适配器（`CHATBOT_OLLAMA_TOOL_MODE=auto` 默认启用）：原生请求不返回 `tool_calls`，因此不发送原生 `tools`，改由 system 协议 + `json_schema` 约束输出 JSON、服务端校验并执行 5 个固定工具；未授权/非法输出只纠正不执行。项目模式按 `allowed_tools` 顺序执行，成功返回确定性文件清单，失败/超轮次如实说明（检查 FAIL 且导出被拦）。它**不是原生 tool calling**；细节与实测见设计说明书 6.6。
- `CHATBOT_MAX_HISTORY` 已生效：只把最近 N 轮（一轮 = 一条用户消息及其后的助手消息，默认 20 轮）历史发给模型，完整历史仍保存在 SQLite；
  本地模型上下文有限时可调小（例如 8–10）。
- 顶栏“API 密钥”打开配置弹窗：逐家填写 Key、保存或清除（清除后回退到环境变量），接口和页面都不回显明文。
  写入接口要求管理员口令：先在服务端 `.env` 设置 `CHATBOT_ADMIN_TOKEN`，弹窗里输入同一口令；
  未设置时密钥管理锁定。前端保存的 Key 落在 `backend/provider_keys.json`（已加入 `.gitignore`）。
- 未知供应商返回 400，未配置 Key 的供应商返回 503，且都不会写入历史；切换供应商后同一会话仍共享历史。
- Agent 的搜索工具仍走 DeepSeek 搜索接口，因此使用 Agent 时还需要 `CHATBOT_API_KEY`。
- 本地 Ollama 的推理不产生模型 API 费用，但聊天/项目数据仍存在云服务器；`search_web` 仍用 DeepSeek Search API；台式机需持续开机联网。

## 本地 Ollama（可选第 5 个供应商）

在本机安装 Ollama 并拉取模型后，MachineFX 可以直接把本地模型作为聊天通道；四家云端继续作为回退。本地 R1 的工具调用走应用层受约束 JSON 适配器；项目演示也可用 `qwen3:8b` 原生回退或云端。

```powershell
# 仅监听 127.0.0.1:11434；不要设置 OLLAMA_HOST=0.0.0.0，也不要把 11434 暴露到公网
ollama serve
ollama pull deepseek-r1:8b
ollama run deepseek-r1:8b "用三句话介绍你自己"
```

- 默认配置已指向 `http://127.0.0.1:11434/v1` + `deepseek-r1:8b`；`CHATBOT_OLLAMA_TOOL_MODE` 默认 `auto`（R1 走适配器、`qwen3` 走原生；`json`/`native` 强制）；如需覆盖模型/地址/超时，在 `backend/.env` 设置 `CHATBOT_OLLAMA_BASE_URL`、`CHATBOT_OLLAMA_MODEL`、`CHATBOT_OLLAMA_TIMEOUT`。
- 启动后端后，聊天页模型下拉与项目新建弹窗都会出现“本地 Ollama · deepseek-r1:8b”；普通聊天可流式回复，Key 弹窗显示“无需 Key”。
- 项目 `defense-deck` 需要模型真实发起 `create_pptx` / `create_docx` 调用：`deepseek-r1:8b` **原生 tool calling 不可用**，但应用层受约束 JSON 适配器已跑通本地项目（约 107 s、4 PASS/1 WARN/0 FAIL；PPTX 10 页只有标题、没有要点，结构检查仍 PASS，需人工补齐）；`qwen3:8b` 走原生 tools 作为回退（约 39.6 s、实际 9 页）；**模板项目默认仍保持 DeepSeek**，不要把纯文本或“页数对、要点空”的回答当成完整交付。
- 部署到云服务器时，用反向 SSH 隧道把服务器 `127.0.0.1:11434` 转发到本机 Ollama（详见交接文档）；服务器 `.env` 设 `CHATBOT_OLLAMA_BASE_URL=http://127.0.0.1:11434/v1`、`CHATBOT_OLLAMA_MODEL=deepseek-r1:8b`、`CHATBOT_OLLAMA_TIMEOUT=180`、`CHATBOT_OLLAMA_TOOL_MODE=auto`，`CHATBOT_DEFAULT_PROVIDER` 保持 `deepseek`；不新增 Caddy 路由、不开放 11434。**该线上步骤尚未执行，待授权。**
- **本机实测摘要**（RTX 5070 12GB / 16GB RAM、Windows 11、Ollama 0.40.26）：`deepseek-r1:8b`（Q4_K_M，5.2 GB）暖机 CLI eval 约 99–105 tokens/s；暖机流式 3–5 s、冷启动 CLI 7.29 s（加载 4.22 s）；加载后显存约 9,977–10,085 / 12,227 MiB；首次拉取后的第一次非流式请求曾 76.5 s（离群）。`ollama show` capabilities 虽含 `tools`，但模板不注入 `.Tools`，三组原生请求均**未返回 `tool_calls`**；受约束 JSON 适配器下真实 R1 `/api/agent` 35.6 s 生成 2 页 PPTX（29,214 B），本地 `defense-deck` 107.1 s、**4 PASS / 1 WARN / 0 FAIL**（WARN=9 处待补充），PPTX 10 页（**仅标题与默认副标题、没有要点**）36,313 B、DOCX 38,175 B，zip 67,717 B、导出 200。**`qwen3:8b`** 原生 `tool_calls` 正常：回退 `/api/agent` 17.7 s、项目 39.6 s、**4 PASS / 1 WARN / 0 FAIL**（WARN=5 处待补充）、实际 9 页（模型自称 10 页）、zip 68,430 B。失败运行（`TOOL_MODE=native`，R1 无产物）导出 404、页面隐藏导出按钮。证据 `docs/evidence/local-r1-adapter-2026-12-28.json`、`docs/images/ui-project-export-blocked.png` 与 `docs/images/ui-local-r1-adapter-chat.png`；完整数据、边界与建议见 [docs/本地大模型部署与项目交接.md](docs/本地大模型部署与项目交接.md) 第 9 节、`docs/evidence/local-ollama-2026-12-28.json`（适配器前诊断）与设计说明书 6.6、9.3 节。

## 文件上传与产物生成

聊天与 Agent 请求支持可选的 `attachment_ids` 字段（由上传接口返回的 file_id 组成，最多 3 个）。

- 输入框左侧回形针可上传 `.txt`、`.md`、`.docx`（单个默认不超过 10MB）；服务端提取文本后以
  `[附件：文件名]` 的形式加入对话上下文，后续追问仍然保留；
- Agent 模式提供四个文件工具：`create_docx`、`create_pptx`、`create_pdf`、`create_xlsx`，
  分别用 `python-docx`、`python-pptx`、`reportlab`、`openpyxl` 在服务端生成真正的 Office/PDF 文件；
  不执行模型给出的任意代码；
- 生成的文件在回复下方以文件卡片展示，可点击下载；文件元数据存在 SQLite `files` 表，
  刷新会话或重启服务后仍可下载；上传接口为 `POST /api/files`，下载接口为 `GET /api/files/{id}/download`；
- Agent 响应新增 `files` 与 `elapsed_ms` 字段；前端运行期间实时显示“正在处理… X.Xs”，
  完成后在消息下方显示最终用时；
- 文件默认保存在 `CHATBOT_FILES_DIR`（生产环境 `/srv/chatbot/data/files`），备份脚本会一并打包。

## 项目交付工作台（P0，答辩前新增）

定位：面向课程答辩/课程任务的“一项目一问题”交付闭环——项目契约 + 声明式 Skill + runs 持久化 + 5 项确定性检查 + 交付包。

- `/projects`：项目列表与新建弹窗。创建时必填名称、一句话问题、1–5 条验收标准，可选排除项/项目指令/默认模型，最多 3 篇资料（复用 `POST /api/files` 上传）。
- `/projects/:id`：展示契约、绑定 Skill、资料与运行历史；点击“开始运行”触发一次真实 Agent（`POST /api/projects/{id}/run`），完成后保存 `runs` 并显示 5 项检查与 6 项未检查项；**仅当运行成功、检查无 FAIL 且有交付物时才渲染“导出交付包”按钮**，否则显示阻断提示（WARN 仍可导出）。
- 内置 Skill：`backend/src/chatbot/skills/builtin/defense-deck/1.0.0/SKILL.md`（答辩 PPT 教练：8–12 页 PPT + 逐页讲稿/预判问答）；只允许 `create_pptx`、`create_docx`，工具白名单在 Agent 循环内服务端硬校验。
- 每次项目运行使用独立 `proj-*` 标识，**不写入聊天会话/消息**；模型、Skill 版本、耗时、步骤、来源、产物与检查结果保存在 `runs`，刷新/重启后仍可查看。
- 交付包 zip 内容：`README.md`、`manifest.json`、`check-report.md`、`sources.md`、`review-checklist.md`、`deliverables/artifact-01.*` 等；不包含 `.env`、Key、数据库、完整聊天或原始资料全文。
- 确定性检查 5 项：交付物可读取、答辩 PPT 结构（8–12 页 + 4 组主题关键词）、占位符/待补充扫描、产物与工具预算、项目资料使用；报告同时列出 6 项未检查项。真实 E2E：DeepSeek 生成 10 页 PPT + 讲稿，检查 4 PASS / 1 WARN / 0 FAIL，WARN 为 16 处“待补充”。**导出保护**：检查 FAIL 或无交付物返回 404，WARN 可导出；前端不可导出时隐藏按钮并提示。
- 边界：项目不可编辑/删除/归档、不可追加资料，无项目内连续聊天/侧栏分组；仅 1 个内置 Skill、无导入；共享工作区无 owner/权限；检查不验证事实真伪。详见设计说明书 6.5 与第 10 章。

真实运行证据见 [docs/evidence/README.md](docs/evidence/README.md) 与 [docs/examples/](docs/examples/machinefx-defense-deck-delivery.zip)；本地 R1 适配器与 FAIL 导出拦截见 `docs/evidence/local-r1-adapter-2026-12-28.json`；快速演示：`/projects` → 新建项目（绑定 `defense-deck`、上传 README/简介等小资料）→ 开始运行 → 查看检查 → 导出交付包。

## 测试

```powershell
cd backend
python -m pytest -q          # 199 条，全部离线（假模型 + 替身搜索 + 本地生成文档）；单元 90 + 集成 109
```

`tests/unit` 覆盖 Agent 循环与工具白名单、**本地 R1 受约束 JSON 工具适配器（8 项：决策、缺参修复、项目顺序执行、确定性收口、白名单拒绝、失败/超轮次）**、Skill 解析/校验、项目上下文预算、5 项确定性检查与交付包、搜索/供应商/密钥存储、本地模型历史裁剪/思考标签过滤/错误映射与文档生成器；`tests/integration` 覆盖接口、事务、会话、静态托管、多模型路由、密钥权限、上传/下载/文件工具链路、本地 Ollama 免 Key/流式/不可用错误、R1 `/agent` 适配器与 qwen3 原生回退，以及项目工作台（创建/校验/运行/失败运行/检查/导出/FAIL 与无交付物导出 404/WARN 可导出/旧库兼容、跨项目 `run_id` 404、异常输入与 `no-store` 缓存头）。

真实交付端到端（需要真实 DeepSeek Key 与运行中的隔离服务）与浏览器走查的脱敏证据在 [docs/evidence/](docs/evidence/README.md)：2026-12-28 用 `defense-deck@1.0.0` 生成 10 页 PPT + 逐页讲稿，5 项检查 4 PASS / 1 WARN / 0 FAIL（WARN 为 16 处“待补充”），导出 zip 71,121 B；该项目同时不写入聊天会话。本地 Ollama 证据：R1 适配器 `/agent` 35.6 s、`defense-deck` 107 s、4 PASS/1 WARN/0 FAIL、zip 67,717 B（PPTX 仅标题无要点需人工补齐）；qwen3 回退项目 39.6 s、实际 9 页、zip 68,430 B；FAIL 运行导出 404 且页面隐藏按钮。样包见 [docs/examples/](docs/examples/machinefx-defense-deck-delivery.zip)。

安全与隐私复核（2026-12-28）见 [docs/security-audit-2026-12-28.md](docs/security-audit-2026-12-28.md)：当前版本/文档无真实 Key、服务器地址或姓名学号；历史中未发现凭据或服务器地址，但 5 个早期提交的本机路径（含姓名，已移除）与旧提交作者邮箱仍在 Git 元数据中（是否重写历史待决定）；已加固来源 URL 白名单与 `/api/*` `Cache-Control: no-store`；第 11 节补充本地 Ollama、R1 适配器白名单/参数裁剪与 FAIL/无交付物导出保护的增量复核；`npm audit` 公共源 0 漏洞。

性能采样（需要真实 Key 与运行中的服务）：`backend\.venv\Scripts\python.exe backend\scripts\benchmark_performance.py --warmup`。
2026-12-28 的本机单请求实测（首字 753 ms、Agent 搜索 3.00 s、3 页 PPT 2.41 s）与边界见设计说明书 9.3 节；它不是并发/压力测试。

## 分支与 PR

| 分支 | 内容 |
| --- | --- |
| `feat/agent-loop` | 后端：搜索仓库、Agent 循环、`/agent`、`/api` 别名、离线测试 |
| `feat/vue-ui` | 前端：Router + Pinia + 三个视图 + Agent UI；后端托管 `frontend/dist` 与深链回退 |
| `feat/local-ollama`（**已 push / PR #32 待合并**） | 本地 Ollama 供应商、R1 受约束 JSON 工具适配器、FAIL/无交付物导出保护、`install.sh` 追加 Ollama 默认项、`.gitattributes` 强制部署脚本 LF、199 项测试；**已部署线上 `52d8bcc`**；2026-12-28 晚备份后完成升级与隧道验收 |

答辩前的 P0 直接提交在 `feat/multi-provider` 并推送到 `main`：性能采样 `d3f8983`、项目工作台 `c7c0eb0`、项目运行不写聊天会话的修复 `9cba372`；本 README、说明书、截图与证据随后续文档提交加入。`feat/local-ollama` 已 push 并创建 PR #32（Open、待合并）；2026-12-28 晚已备份新服务器、升级到 `52d8bcc` 并完成反向隧道与 R1 聊天/流式/适配器验收（见交接文档 9.9 与 `docs/evidence/online-deploy-2026-12-28.json`）。

## 几个有意的取舍

- **第二页用 `/about`**：作业允许 `/sessions` 或 `/about`，而 `/sessions` 是后端接口路径；
  生产环境前端与接口同源，访问 `/sessions` 会先命中 API，所以管理页放在 `/about`。
- **错误体保持 `{"detail": ...}`**：课程书里讲了统一信封 `{code,data,msg}`，但第八次作业把响应形状写死了，
  这里以作业验收为准，只保留“全局异常处理器统一收敛”的做法。
- **保持 JavaScript**：作业与既有工程都是 JS，不引入 TypeScript 迁移成本。
- **`backend/` 作为 Python 项目根**：等价于书里的 `myproject/`，包在 `backend/src/chatbot/`，符合 src 布局。
- **项目 API 只挂 `/api`**：`/projects` 同时是前端页面路径；若把项目 API 镜像到根路径，刷新项目页会先命中 API 返回 JSON，和 `/about` 的取舍同源。
- **项目运行不写聊天会话**：每次运行只写 `runs`，不创建 `sessions/messages`；这样不会污染“会话”列表，删除聊天会话也不会连带删掉交付物元数据。代价是项目运行不能从聊天页继续追问（P0 本来也不做项目内连续聊天）。
- **检查只做确定性规则**：5 项检查不调用模型、不评价内容好坏，同时固定列出 6 项未检查项；WARN（如“待补充”）如实展示，不包装成“AI 质检通过”。交付包 hash 只证明文件未被改动。
- **项目 A Lite 的边界**：不可编辑/删除/归档、不可追加资料、无项目内连续聊天与侧栏分组、仅 1 个内置 Skill；优先保证在答辩前把“创建 → 运行 → 检查 → 导出”闭环做可靠。
- **R1 适配器不冒充原生工具调用**：`deepseek-r1:8b` 模板不注入 tools，我们不改模型，也不把文本里的伪 JSON 当成功；应用层以受约束 JSON 调用同一批固定工具、服务端校验白名单与参数，并在文档/界面标注限制（PPTX 要点缺失、约 107 s）。这比“宣称原生支持”更慢一点，但边界可审计。
- **导出保护只拦 FAIL / 无交付物**：WARN 与“要点缺失”仍可导出，因为检查不能证明内容正确；可导出不等于可提交，报告仍列 6 项未检查项并要求人工复核。

## 仓库卫生

`.gitignore` 已忽略 `node_modules/`、`dist/`、`.env`、`*.db`、`__pycache__/`、`pytest-of-*/`，以及前端保存密钥的 `provider_keys.json`。`docs/examples/` 中的交付包样本来自公开资料的真实运行，已扫描确认不含 Key、服务器地址或完整聊天记录。2026-12-28 安全与隐私复核的详细结果与残余风险见 [docs/security-audit-2026-12-28.md](docs/security-audit-2026-12-28.md)。
