# 安全与隐私复核记录（2026-12-28）

> **2026-12-29 更新**：访问控制已通过 PR #33 合并到 `main`（merge commit `8156704`）并升级为单账号登录门禁（方案 A，无公开注册，单账号共享数据），且已于 2026-12-29 部署上线、完成账号初始化（用户确认，使用正常；助手未直接连接服务器复验）；旧的 Basic Auth/管理员口令/`sessionStorage` 描述仅适用于本文 2026-12-28 基线，已被 `docs/security-audit-2026-12-29-single-account-auth.md` 取代。本文作为 2026-12-28 的安全复核与历史遗留记录保留。
>
> 复核对象：`feat/multi-provider` / `main`（安全加固提交 `574f154`，随后是本次文档提交）
> 范围：全部 Git 跟踪文件、全部 108 个历史提交、11 张截图、真实交付包样本、发布包、前端构建产物、P0 新代码与部署流程。
> 结论先行：**当前版本（HEAD）与文档未检出真实 Key、服务器地址、域名、姓名/学号等敏感值**；发现 **2 项历史/元数据遗留**（旧提交中的本机路径含姓名、全部旧提交的作者邮箱为个人邮箱）与若干已知残余风险；本轮补了 3 项低风险加固并加回归测试。历史是否重写需你决定，本次未改写。
>
> **增量更新（2026-12-28 晚）**：本地分支 `feat/local-ollama` 按路径 B 接入本地 Ollama 后，对新增/修改范围做了增量复核；随后同一分支又实现了 **R1 受约束 JSON 工具适配器**与 **FAIL/无交付物导出保护**。之后分支已 push 并创建 **PR #32**，并在用户新服务器上完成备份、升级（`52d8bcc`）、反向隧道与线上验收；`main` 仍未合并。第 11 节已合并两轮增量与部署复核；前 10 节的结论仍是当时 `main` 的复核基线，除增量复核明确指出的变化外继续适用。

---

## 11. 本地 Ollama 接入的增量复核（2026-12-28 晚，feat/local-ollama，已部署 52d8bcc，PR #32 待合并）

> 范围：相对 `main`（`c51bbc2`）的本地改动——本地 Ollama 接入、第二轮增量（`services/agent_loop.py` 的本地 R1 JSON 适配器、`services/agent_service.py`、`services/project_service.py` 的导出保护、`frontend/src/views/ProjectDetailView.vue`、`tests/unit/test_local_tool_adapter.py`、测试/配置模板、文档与 2 张截图），以及第三轮部署改动（`deploy/install.sh` 升级时追加 `CHATBOT_OLLAMA_*` 默认项、`.gitattributes` 强制部署脚本 LF、发布包 198 文件、用户新服务器备份与升级到 `52d8bcc`、反向隧道与线上验收）。已获用户授权登录新服务器并部署；**未合并 `main`**；未改表结构、未改 Caddy 路由、未开放 11434；仓库仍不写服务器地址、域名、密码或 Key。
>
> 结论：**未发现新增真实 Key、服务器地址、个人本机路径或密钥回显；本地 Ollama 免 Key 且只连回环；本地 Key 保存/清除被明确拒绝；错误提示不泄露 base_url；R1 适配器不发送原生 tools、只允许现有 5 个固定工具且服务端校验/裁剪参数、非法或未授权输出不执行；FAIL/无交付物运行导出返回 404、前端隐藏按钮；`/api/*` 的 `Cache-Control: no-store` 与原有 P0/安全边界未退化**。线上部署已完成备份、SHA 校验、`52d8bcc` 升级与验收；服务器 11434 仅监听回环，断隧道 503、云端 200；临时 GitHub/运维密钥已清理，受限隧道密钥保留至答辩后。残余风险见本节末尾。

| 检查项 | 结论与依据 |
| --- | --- |
| 凭据与仓库卫生 | 未新增任何真实 Key、口令或私钥；`.env.example` / `deploy/env.production.example` 只写本地回环 URL、模型名、超时、工具模式与占位值；测试只用 `sk-test` 等假值；`.env`、`chat.db`、`provider_keys.json` 仍被忽略且未提交；本机 `.env` 按批准改为本地优先（清空占位 DeepSeek Key、`DEFAULT_PROVIDER=ollama`、`MAX_HISTORY=10`、`TOOL_MODE=auto`），未入库；新增证据 JSON 与 2 张截图已检查，不含 Key、账号、服务器地址或本地绝对路径；`docs/evidence/online-deploy-2026-12-28.json` 只记录部署/验收的非敏感数据。部署收尾已移除临时 GitHub deploy key 与服务器运维密钥、删除本地对应私钥；仅保留受限隧道密钥至答辩后。 |
| 本地供应商免 Key | `Provider.requires_key=False` 时 `available` 只要求模型名/地址非空，忽略运行时或环境变量 Key 覆盖；`/providers` 返回 `requires_key`，仍不返回 Key/base_url；测试断言响应无 `sk-`、无 `127.0.0.1`/base_url。 |
| Key 写入保护 | 本地 `ollama` 的 `PUT/DELETE /providers/ollama/key` 在管理员口令校验通过后返回 400（“本地 Ollama 无需 API Key，不能保存或清除密钥”）；`FileProviderKeyStore` 拒绝写入并在读取旧文件时忽略 `ollama` 项；未降低云端 Key 的 401/403 保护。 |
| 网络暴露面 | 本机实测 `Get-NetTCPConnection -LocalPort 11434` 仅显示 `127.0.0.1:11434`；没有设置 `OLLAMA_HOST=0.0.0.0`；线上实测服务器 11434 仅监听 `127.0.0.1:11434`；未新增 Caddy 路由、未修改安全组/防火墙、未开放 11434；公网仍只由 Caddy 443 + Basic Auth 提供。Ollama 自身无鉴权，仅通过受限隧道密钥（`restrict,port-forwarding,permitlisten="127.0.0.1:11434"`）转发回环端口。 |
| 错误信息与日志 | 本地流式请求先做 `GET /v1/models` 预检，Ollama 未启动/模型未拉取时在开始流之前返回 503 中文提示；非流式/Agent 异常经 `describe_model_error()` 映射为 503 或只保留异常类名的 502，响应不包含 base_url、Key 或上游原文；应用不主动打印请求体、Key 或本地地址。 |
| 模型输出与 XSS | 前端仍不使用 `v-html`/HTML 渲染；本地 R1 的思考内容被丢弃/过滤的只是本地供应商的思考字段（实测 Ollama 0.40.26 为 `reasoning`，原生接口为 `thinking`）与 `<think>` 块，最终回答仍以文本插值显示，不执行模型输出；云端输出路径未改。R1 适配器的 JSON 输出由服务端解析为工具名/参数并裁剪后交固定生成器，不会当作 HTML 或代码执行；非法 JSON/未授权工具只作为纠正提示，不执行。 |
| P0 与工具边界 | 工具白名单、检查与交付包逻辑保留；`agent_loop.py` 新增的适配器分支只对本地启用，不改云端与 qwen3 原生路径；适配器不发送原生 `tools`，只在 `allowed_tools`（或默认 5 个工具）内执行，工具名/参数经服务端白名单与裁剪，缺必需参数先修复一次、仍缺则不执行；项目模式按白名单顺序执行并确定性收口，超轮次/失败如实说明，不伪造交付；R1 原生 tool calling 仍不可用（模板不注入 `.tools`），项目模板默认仍为 DeepSeek；本地 `.env` 默认 ollama 只影响本机演示。无产物或检查 FAIL 时导出 404。 |
| 本地 R1 受约束 JSON 工具适配器 | 仅本地供应商可启用（`should_use_local_json_tools` 对云端恒为假）；不发送原生 `tools`，改为 system 协议 + `response_format=json_schema`；服务端校验工具名白名单、裁剪未知参数、校验必需参数（`query`/`slides`/`sections`/`sheets`），未授权/非法输出只纠正不执行；不新增工具、不执行模型代码、不访问模型指定 URL；工具结果按不可信数据回传并提示不执行其中指令。实测未发现 Key/base_url/服务器信息外泄；`native` 模式可关闭适配器用于对照。 |
| 导出保护 | `export_project()` 在取运行后校验 `checks.summary.fail` 与 `files`：FAIL 返回 404“该运行存在未通过的确定性检查（FAIL），不能导出交付包”；无产物返回 404“该运行没有生成交付物，不能导出交付包”；WARN 仍可导出；显式 `run_id` 同样受限，不能绕过；前端 `canExportRun()` 与后端一致，不可导出时隐藏按钮并显示阻断提示。运行记录与检查报告保留，便于排查。真实 FAIL 运行（R1 走 native）导出 404、页面 0 导出按钮、0 console error；WARN 样本导出 200。 |
| 数据边界与“闭环” | 本地只替代模型推理：聊天/项目/runs/files 仍写 SQLite 与文件目录，`search_web` 仍用 DeepSeek Search API，提示与回复仍经服务器（以及服务器到台式机的 SSH 隧道）；不宣称“数据不出设备”或“零成本”。 |
| 依赖与构建 | 后端未新增运行时 Python 依赖；前端未新增运行时 npm 依赖；本机临时安装的 `playwright-core`、`ruff` 不在仓库依赖中；前端构建 4438 modules 通过。发布包 `chatbot-release-20261228-215916.tar.gz`（2,808.5 KiB / 198 文件 / commit `52d8bcc` / SHA-256 `885f5735…74e5`）已核对无 `.env`、Key、数据库，`deploy/*.sh` 与 systemd 单元为 LF。 |
| 测试与回归 | 离线测试由 160 增至 185（本地 Ollama 首轮）再增至 **199** 项并全部通过（6.51 s；单元 90 + 集成 109；含本地免 Key、Key 拒绝、Provider 列表、项目默认 provider、流式/历史截断/不可用错误/思考标签过滤、R1 适配器决策/缺参修复/项目顺序执行/确定性收口/未授权拒绝、qwen3 原生回退、FAIL/无交付物导出 404、WARN 可导出）；P0/安全回归用例保持通过；前端构建 4438 modules 通过。本机真实 Ollama 实测：`deepseek-r1:8b` capabilities 含 tools 但三组原生请求均未返回 `tool_calls`（模板不注入 `.tools`）；受约束 JSON 适配器下 `/api/agent` 35.6 s 生成 2 页 PPTX，`defense-deck` 107 s、4 PASS / 1 WARN / 0 FAIL、zip 67,717 B（PPTX 10 页但仅标题无要点，需人工补齐）；FAIL 运行导出 404 且页面隐藏按钮；`qwen3:8b` 原生 `tool_calls` 正常，回退 `/api/agent` 17.7 s、项目 39.6 s（实际 9 页 vs 模型自称 10 页）；详见 `docs/evidence/local-r1-adapter-2026-12-28.json` 与 `local-ollama-2026-12-28.json`（后者为适配器前诊断）。**线上验收**：R1 非流式 200/8.19 s、流式 200（首块 2.63 s、无 `<think>`）、`/api/agent` final-only 200/5.73 s、DeepSeek 回退 200/0.60 s；断隧道后本地 503（0.05 s）、云端 200；`deploy-smoke-*` 测试会话已删除；未创建项目/运行/产物。 |
| 部署状态 | `feat/local-ollama` 已 push 并创建 **PR #32**（Open、待合并；`main` 仍 `c51bbc2`）。新服务器（Ubuntu 22.04.5、2GB 内存、50GB 磁盘）已先备份（`20261228-215744` + 回滚包 `rollback-pre-local-ollama-20261228-215746.tar.gz`）再升级到 **`52d8bcc`**；`chatbot`/`caddy`/`chatbot-backup.timer` 均 active，`/health` 200；`.env` 追加 `CHATBOT_OLLAMA_*`，默认仍 `deepseek`、`MAX_HISTORY=20`；旧数据与 Key 未改动。公网 401（Caddy Basic Auth）+ 308→HTTPS 正常；登录 UI 由用户验收。 |
| 部署过程与回滚 | 首次升级因 Windows `core.autocrlf=true` 使发布包内 `deploy/*.sh` 带 CRLF，`install.sh` 第 5 行 `set: pipefail` 报错中止；当时未改数据、未重启服务。已新增 `.gitattributes` 强制部署脚本/单元 LF（`52d8bcc`），重新打包校验后升级成功。备份与旧应用回滚包保留在 `/srv/chatbot/backups`；回滚步骤见交接文档 9.9。 |

**残余风险（本地通道）**

1. **PR 未合并、隧道无自动重连**：`feat/local-ollama` 已 push 并通过 PR #32 待审，`main` 尚未合并；SSH 反向隧道、服务器本机 `127.0.0.1:11434` 与断隧道 503 已实测，但当前隧道进程无自动重连/开机自启/健康告警；服务器重启或台式机休眠后需重启隧道。部署后 GitHub/运维临时密钥已清理，仅保留受限隧道密钥（答辩后移除）。
2. **回环信任与隧道权限**：Ollama 服务没有登录鉴权，任何能访问本机 11434 的进程/用户都可调用；本机与服务器实测均只监听回环；隧道使用专用最小权限密钥并限制 `permitlisten`，当前为演示保留、答辩后必须撤销；不要设置 `OLLAMA_HOST=0.0.0.0` 或开放 11434。
3. **本地模型能力/稳定性**：`deepseek-r1:8b` 是蒸馏版，思考输出较长（暖机首正文约 2–4 s）；**原生 tool calling 不可用**（模板不注入 `.tools`，三组原生请求均为伪工具文本）；本轮受约束 JSON 适配器使其可调用固定工具并跑通本地 `defense-deck`，但 R1 不遵守嵌套 `required`（`slides[].bullets` 缺失），10 页 PPTX 只有标题、没有要点，结构检查仍 PASS；规划阶段长思考无法关闭（10 页约 63–71 s/次，整次约 107 s），`/api/agent` 约 35.6 s；`qwen3:8b` 原生工具可用，但项目输出页数与模型自述不一致（实际 9 页 vs 自称 10 页），内容/验收仍需人工核对；14B 未继续验证，32B 不适合 12GB 显存；首轮首次加载曾出现 76.5 s 离群值，后续冷启动约 7 s、暖机 3–5 s；模型驻留占用约 7.4 GB 显存（总量 12 GB，空闲基线约 2.6 GB），切换模型/长时间不用后需要重新加载。
4. **可用性依赖台式机**：休眠、断网、隧道断开会使本地通道不可用；系统返回 503 并保留云端回退，但不会自动切换，需要用户手动选择云端模型。
5. **数据与成本边界**：聊天/项目数据仍存云服务器，搜索仍消耗 DeepSeek API；本地只省模型推理费用；台式机电费、宽带与持续开机的可用性成本未计入。
6. **项目交付**：默认仍用 DeepSeek（本机 `.env` 已改为默认 ollama，仅本地演示；生产模板保持 DeepSeek）；R1 原生路径不可用但适配器已跑通本地项目，**质量与耗时仍需人工把关**（PPTX 无要点、约 107 s），答辩现场不建议冷启动直接演示 R1 项目；本地项目也可显式切到 `qwen3:8b` 并预热（实际 9 页、WARN 5 处“待补充”），或继续用云端；不要把项目默认切到本地。失败/超轮次的本地运行会因无产物或检查 FAIL 被导出保护拦下，但 WARN 与“页数对、要点空”仍可能导出，需人工复核。
7. **适配器的协议边界**：适配器是应用层 JSON 协议，不是原生 tool calling；未按完整 JSON Schema 复验嵌套字段（`slides[].bullets` 缺失仍会执行），服务端参数裁剪只覆盖已知顶层键；项目模式确定性收口不调用模型总结，回复只列文件与提示；`reasoning_effort="none"` 不能真正关闭思考。上述限制已在 6.6、9.3、第 10 章与交接文档如实写明，并在界面/文档中避免使用“原生工具调用”表述。
8. **导出保护的边界**：只拦截确定性检查 FAIL 或无交付物；WARN、要点缺失、内容低质量仍可导出（导出包不是“内容正确”证明）；保护作用于 API 与前端按钮，不改变运行记录与检查报告的保留，也不替代人工复核；显式 `run_id` 同样受校验，测试覆盖 FAIL/WARN/无产物三类。

> 本节为增量复核，不替代后续针对线上部署的完整复核；历史元数据遗留与既有残余风险仍以第 1–10 节为准。


## 1. 结论摘要

| 项目 | 结果 |
| --- | --- |
| 当前工作树与文档 | **干净**：未检出真实姓名、学号/手机号、个人邮箱、旧服务器地址/域名、内网地址、真实 API Key、私钥、Basic Auth 哈希或本地绝对路径 |
| 测试与占位 Key | 仅 `sk-test` / `sk-your-deepseek-api-key` 等测试/占位值；`.env.example` 为空或占位值 |
| 敏感文件是否入库 | `.env`、`chat.db`、`provider_keys.json`、`files/`、`release/` 均未跟踪且被 `.gitignore` 忽略；历史中也从未提交过 `.env`、数据库或 `provider_keys.json` |
| Git 历史（凭据/地址） | 全部历史未发现旧服务器公网 IP、域名、内网地址、真实 Key、数据库或私钥 |
| Git 历史（身份信息） | **遗留 1**：5 个 2026-10-28 至 2026-11-09 的早期提交在旧 README / PR_GUIDE 中写入过带姓名的本机路径，后续提交已移除；**遗留 2**：全部 108 个历史提交的作者邮箱为个人邮箱 |
| 截图/交付包/发布包元数据 | 11 张 PNG 无 EXIF/文本块；交付包无本地路径、无用户名、无材料正文；发布包 `uname/gname` 为空、无安全排除项遗漏；前端 `dist` 无 sourcemap/本地路径 |
| 生成文档的默认属性 | 交付物 `docProps/core.xml` 带模板/库默认作者（`python-pptx`、`python-docx`、`Steve Canny`），**不含个人身份信息**；属可选改进项 |
| 本轮代码加固 | 来源链接改为两页统一 `safeHttpUrl` 白名单（仅 http/https）；外链补 `noopener noreferrer`；`/api/*` 响应统一 `Cache-Control: no-store`；新增安全回归测试 |
| 复测结果 | 后端 **160 passed, 1 warning in 11.49s**；前端构建通过（4438 modules）；实机响应头与 `/projects` 页面核验通过 |
| 依赖扫描 | `npm audit`（公共 registry）：**0 vulnerabilities**（prod 50 / dev 44）；`pip check` 无冲突；未安装 `pip-audit`，未做完整 Python CVE 扫描 |
| 服务器 | **P0 复核时点未上传、未部署**；P0 部署方式与之前相同（见第 7 节），P0 不新增环境变量、系统服务、Caddy 配置或依赖；本地 Ollama 与 `52d8bcc` 的部署见第 11 节 |

## 2. 核对范围与方法

| 范围 | 方法 |
| --- | --- |
| 当前文件（文本） | 扫描真实姓名、学号/手机号、邮箱、旧服务器 IP/域名、内网地址、Key/私钥/Bearer/bcrypt 模式、`.env` 赋值、本机路径、公共 IP 与外链域名；对命中项人工复核 |
| 当前文件（二进制） | 11 张 PNG 读元数据与 EXIF；交付包逐条目检查路径/时间/注释，并解析内嵌 PPTX/DOCX 的 `docProps` 及全部 XML；发布包检查条目路径、`uname/gname`、排除项与 `RELEASE.txt` |
| Git 历史 | 遍历全部提交的补丁与文件名；单独扫描提交说明；对早期提交的敏感命中逐条确认引入/移除时点 |
| 代码审查 | 逐项检查认证/授权、输入校验、Skill 与工具白名单、提示词注入、XSS/URL、SQL 注入、路径穿越/zip-slip、SSRF、导出白名单、错误信息、缓存、CSRF、限流、数据留存 |
| 动态验证 | TestClient 回归测试 + 隔离服务实测（`127.0.0.1:18768`）：响应头、`/api/skills`、`/projects`、导出响应头；另验证 `safeHttpUrl` 对 `javascript:`/`data:`/相对路径的拒绝 |
| 依赖 | `npm audit --omit=dev --registry=https://registry.npmjs.org --json`（默认 npmmirror 不提供 audit API）、`pip check` |

> 说明：复核脚本（仓库/历史扫描、产物检查）仅保存在本地 `最终答辩/_draft/security/`，不随仓库提交；文档中不复写被判定为敏感的实际值。

## 3. 当前版本与文档：未发现敏感数据

- 当前全部跟踪文件未命中：真实姓名、学号/手机号、个人邮箱、旧服务器 IP/域名、内网地址、真实 API Key/私钥、Basic Auth 哈希、`.env` 真实赋值、本机绝对路径。
- `backend/.env` 与 `backend/chat.db` 只存在于本机，均被 `.gitignore` 忽略且未跟踪；`.env` 未被读取、打印或打包；`provider_keys.json` 与 `backend/files/` 本机不存在。
- 测试中出现的 `sk-test`、`sk-kimi`、`sk-deepseek`、`sk-runtime-deepseek` 等均为假值；文档/样例中的 `sk-your-deepseek-api-key`、`<PROVIDER_API_KEY>`、`<ADMIN_TOKEN>` 均为占位符。
- 外链域名仅为：GitHub、模型供应商官方 API、本机回环、测试用 `.example`/`example.test` 域名、依赖的 registry/赞助/文档站点；未发现真实个人域名或服务器地址。
- `release/` 目录、`frontend/dist/`、`pytest-of-*/` 均被忽略；`docs/examples/*.zip` 是唯一入库的二进制交付样例，已单独检查（第 5 节）。

## 4. Git 历史与提交元数据（需要你决定）

### 4.1 未发现的内容

- 全部历史中没有 `.env`（除 `.env.example`）、`chat.db`、`provider_keys.json`、`*.key`、`*.pem`、`*.docx`、`*.pdf`、备份或 `files/` 文件被提交。
- 对全部历史检索：**未发现**旧服务器公网 IP、真实域名、内网地址、真实 API Key、私钥或 bcrypt 哈希；提交说明中也没有。
- 旧 Vite 脚手架图标文件中曾被 IP 正则误报的两段数字是 SVG 路径数据，不是 IP。

### 4.2 发现的两项遗留

| 遗留 | 具体事实 | 当前状态 |
| --- | --- | --- |
| 本机路径含姓名 | 2026-10-28 至 2026-11-09 的 5 个早期文档提交（README / docs/PR_GUIDE.md）曾写入以用户目录开头、带用户姓名的本机命令路径；后续文档清理时已删除 | 当前 HEAD 与全部文档已无该路径；但旧提交仍可在历史中查看 |
| 提交作者邮箱 | 108 个既有提交的 Git 作者元数据为 `txylearner <个人 Outlook 邮箱>`；Git 历史元数据不受 `.gitignore` 控制 | 仍可被查看；本次安全加固提交 `574f154` 已改用 GitHub noreply 邮箱，历史未改写 |

**处理建议（二选一，均需你确认）**：

1. **接受并记录（推荐答辩前）**：不改写历史；在文档/答辩中如实说明当前版本已清理，历史仅剩旧本地路径与作者邮箱，无凭据/服务器地址/学号。优点：零风险，不改提交哈希与 `v1.0.0` tag；缺点：旧路径与邮箱仍可查。
2. **彻底清理历史（答辩后或你明确授权时）**：用 `git filter-repo` 替换作者邮箱并删除旧路径，然后 `git push --force` 重写 `main` 与 tag `v1.0.0`。风险：所有提交哈希改变、PR/引用失效、GitHub 缓存/派生引用可能短期保留、需再次强推且无法简单回滚；需先备份、在分支上演练。**本次未执行**。

> 建议以后的新提交统一使用 GitHub noreply 邮箱（本次加固提交已如此）；若需要，我可以在你确认后把仓库本地 `user.email` 也改为 noreply。

## 5. 截图、交付包、发布包与构建产物

| 对象 | 核对结果 |
| --- | --- |
| 11 张截图（`docs/images/*.png`） | 1440×900（移动端 390×844）；PIL 读取 `info` 为空、EXIF 0 项、无文本块；新 4 张项目页截图不含地址栏、Key、管理员口令、服务器地址或姓名 |
| 真实交付包（`docs/examples/machinefx-defense-deck-delivery.zip`，71,121 B） | 7 个条目均为固定 ASCII 路径，无绝对路径/`..`/注释，时间戳为运行时间；未发现本地路径、姓名、邮箱、Key、数据库；`manifest.json` 的 materials 仅含 id/name/size/sha256（不含资料正文），files 仅含 id/name/mime/size/sha256/bundle_path（不含服务器磁盘路径）；run 中不含完整 system prompt |
| 交付物元数据（PPTX/DOCX） | `docProps/core.xml` 含模板/库默认值：PPTX 作者 `Steve Canny`、备注 `generated using python-pptx`；DOCX 作者 `python-docx`、备注 `generated by python-docx`；创建时间为模板默认 2013 年。**不含用户/本机信息**；属可选清理项 |
| 旧发布包（`chatbot-release-20261228-131055.tar.gz`，186 文件） | 无绝对路径/`..`；所有条目 `uname/gname` 为空；未包含 `.env`（仅 `.env.example`）、`chat.db`、`provider_keys.json`、`.venv`、`node_modules`、`.git`、`release/`、`.pytest_cache`；`RELEASE.txt` 仅含 commit/branch/built_at/dirty；文本扫描未命中 PII |
| 前端 `frontend/dist` | 无 `.map` sourcemap；JS/CSS/HTML 未发现真实姓名、本机用户路径或邮箱 |

注：旧发布包不包含 `frontend/src/utils/url.js` 等本轮安全加固代码；本轮文档提交后会按同一脚本重新生成新的发布包，并再次核对。

## 6. 应用安全审查

| 检查项 | 结论 | 依据 / 备注 |
| --- | --- | --- |
| 认证与会话 | 保持现状：应用内无账号体系，公网依赖 Caddy `basic_auth` 保护整站与全部 API；管理员口令只保护 Key 写入 | 与之前一致；新接口 `/api/projects*`、`/api/skills` 一并受 Basic Auth 保护（Caddy 全局规则），未新增绕过路径；Basic Auth 凭据泄露即全站可读写，属已知边界 |
| 项目/运行归属（IDOR） | 导出会校验 `run_id` 必须属于当前项目；跨项目或不存在一律 404；项目/运行/导出在共享工作区内对全部站点访问者可见 | 新增回归测试 `test_export_foreign_run_and_invalid_inputs_are_rejected`；无 owner/成员隔离是 P0 明确边界（第 10 章） |
| 输入校验 | 字段长度、验收条数、资料数量、Skill 版本、默认供应商、本次要求 2000 字上限均由 Pydantic + Service 双重校验；非法请求 400/422，不写运行 | 新增测试覆盖：名称>60、goal>200、验收>5、单条>120、资料>3、`skill_id` 路径式输入、`default_provider=openai`、`message`>2000；导出路径式 `run_id` 仅查库并 404 |
| Skill 安全 | 启动时只扫描固定 `skills/builtin` 目录并预索引；`resolve` 只查字典，不做路径拼接；元数据 `extra=forbid`、工具必须为现有 5 个、正文≤4000 字、启停校验失败即拒绝启动；不执行 Skill 代码 | 实测 `resolve('../etc/passwd')`、`resolve('defense-deck','../../../etc/passwd')` 均为 `None`；带 `base_url` 额外字段的 Skill 被拒绝 |
| 工具白名单 | 项目运行只给 Skill 允许的 schema（`create_pptx`、`create_docx`）；`_run_tool` 入口再做服务端硬校验，伪造未授权工具名不执行、不记步骤、不落文件 | `test_agent_loop_whitelist.py`（3 项）与真实 E2E 的 `tools` 断言 |
| 提示词注入 | 项目目标/指令/资料/搜索摘要均按不可信内容处理：边界句、预算截断、工具收窄；但无法保证模型不被诱导改变输出内容 | 资料可能含恶意指令；模型输出不执行代码、不访问任意 URL/路径；检查只做规则核对；属已知残余风险 |
| XSS / 外链安全 | 前端无 `v-html`、`innerHTML`、`eval`、`document.write`；模型输出全部用 Vue 文本插值；**本轮修复**：聊天页与项目页来源链接统一经 `safeHttpUrl()` 仅允许 `http/https`，`javascript:`/`data:`/相对路径只显示为文本；外链 `rel="noopener noreferrer"` | 静态扫描 + 新工具函数节点测试（`javascript:alert(1)`、`data:text/html,x`、`/relative` 均返回空串）；`FileCards` 的 `download_url` 由服务端生成 |
| SQL 注入 | 使用 SQLAlchemy ORM/参数化查询；`literal_column` 仅是静态 `rowid` 排序；无用户输入拼接 SQL | 代码审查；查询按项目/运行 ID 绑定参数 |
| 路径穿越 / zip-slip | Skill 预索引；导出 zip 条目使用固定 `deliverables/artifact-NN.<允许后缀>`，后缀白名单 `pptx/docx/pdf/xlsx`，其余 `.bin`；SPA 回退校验 `root in candidate.parents`；导出只读数据库中的 `files` 路径 | 实测 `../../evil.pptx`、`x.pptx/../../evil`、`/etc/passwd` 均映射为 `artifact-01.pptx`/`.bin`，不会逃逸；`run_id` 不做文件路径使用 |
| SSRF | 模型/搜索地址固定由服务端配置；项目资料只能来自上传文件，不能传 URL；导出只读本项目产物 | 无可由用户控制的任意 URL 抓取入口 |
| 错误信息与日志 | 业务错误统一 `{"detail": ...}`；上游错误只留异常类名；失败运行 `error` 截断 500 字，不含 Key；不打印请求体/Key/管理员口令 | `test_failed_run_is_recorded_but_not_exportable` 等；Uvicorn 访问日志会记录 URL（含 `run_id` 查询参数与文件 ID，非密钥）；关键词搜索会在 URL 查询串中，属既有提示 |
| 缓存与共享电脑 | **本轮修复**：`/api/*` 所有响应统一 `Cache-Control: no-store`，覆盖项目详情、会话历史、导出 zip 与文件下载；静态页/资源不受影响 | 中间件 + 测试；隔离服务实测 `/api/projects`、`/api/projects/{id}/export` 均带 `cache-control: no-store` |
| 导出内容边界 | 只打成功运行；zip 固定 7 个条目；不含 `.env`、Key、数据库、完整聊天、原始资料正文；manifest 附 SHA-256；导出前校验产物文件存在 | 测试断言 no-secrets、7 个条目、显式 `run_id`；样例逐条目审计；失败运行不导出 |
| CSRF / CORS | 未配置 CORS；写接口为 JSON（跨站表单无法直接发送 `application/json`，会触发预检）；无 CSRF token；`POST /api/files` 为 multipart，理论上可被跨站表单利用创建孤立上传 | 低风险残余；上线后可在 Caddy 增加 CSP/Origin 策略或应用层校验；当前项目无 cookie 会话，Basic Auth 由浏览器自动附带 |
| 限流 / 配额 / DoS | 无速率限制、无项目/运行创建配额、无并发队列；项目运行同步阻塞（真实 10 页交付约 10 s），单 worker 下会阻塞其他请求；zip 在内存生成，无大小硬上限；`runs` 与文件无清理 | 共享 Basic Auth 的任何访问者都可消耗模型额度/磁盘；属已知边界；建议在 Caddy 或应用层加限流，答辩演示使用小资料（第 7 节） |
| 数据留存与备份 | `runs` 保存要求/回复/步骤/来源/产物元数据/检查；运行不保存完整 system prompt；材料正文在 `files` 表；共享工作区可见；备份含明文 `.env`/Key/DB/文件 | 无自动清理/删除项目/删除运行 API；备份 700/600、保留 14 天；已写入第 10 章与部署文档 |
| 响应安全头 | Caddy 模板含 HSTS、X-Frame-Options DENY、X-Content-Type-Options nosniff、Referrer-Policy；无 CSP/Permissions-Policy；本地直连 Uvicorn 不会加这些头 | 生产由 Caddy 生效；导出接口自身另带 `X-Content-Type-Options: nosniff` |
| 依赖安全 | `npm audit`（公共 registry）0 漏洞；`pip check` 无冲突；无 `pip-audit`，未做 Python CVE 全量查询；无 CI/SCA | 生产依赖未因 P0 改动；npm 默认镜像不支持 audit API，需显式指定公共 registry |

## 7. 本轮加固与验证

| 改动 | 位置 | 验证 |
| --- | --- | --- |
| 来源 URL 统一 `http/https` 白名单；危险协议仅显示文本 | 新增 `frontend/src/utils/url.js`；`AgentSteps.vue`、`ProjectDetailView.vue`、`utils/projects.js` | 节点测试：`javascript:`、`data:`、相对路径→空串；`http/https`→规范化 URL；`npm run build` 通过 |
| 外链补 `rel="noopener noreferrer"` | `AgentSteps.vue`、`FileCards.vue`、`ProjectDetailView.vue` | 代码审查 + 构建 |
| `/api/*` 响应 `Cache-Control: no-store` | `backend/src/chatbot/app.py` 中间件 | 测试断言 + 隔离服务实机响应头（项目列表/导出/技能接口均带 `no-store`） |
| 安全回归测试 | `tests/integration/test_projects_api.py`：新增跨项目 `run_id`、异常输入、缓存头断言 | 后端全量 **160 passed, 1 warning in 11.49s**（单元 67 + 集成 93） |

安全加固提交：`574f154`（作者使用 GitHub noreply 邮箱）。本轮未改变聊天/项目功能行为，前端构建 4438 modules。真实 E2E 证据（10 页 PPT、4 PASS/1 WARN/0 FAIL、zip 71,121 B）来自加固前功能提交 `9cba372`；加固只影响来源链接渲染与响应缓存头，不改变 E2E 产物与检查结果。

## 8. 上传/升级服务器核对（回答“是否和之前一样”）

**是的，流程与之前几次完全一样**，不需要新的服务、环境变量或 Caddy 配置：

1. 本地打包：`backend\.venv\Scripts\python.exe deploy\package_release.py`（会构建前端并按 `git ls-files` 收集已跟踪文件，包含 `backend/src/chatbot/skills/builtin/` 与最新 `frontend/dist`）；
2. 上传并解压：`scp .\release\chatbot-release-<时间>.tar.gz <用户>@<服务器IP>:/tmp/` → `sudo tar -xzf /tmp/... -C /srv/chatbot/app`；
3. 安装/更新：`cd /srv/chatbot/app && sudo bash deploy/install.sh`（保留已有 `.env`、`data/`、`backups/`，重装依赖并重启服务）；
4. Caddy 与 Basic Auth 不变；`configure-caddy.sh` 只在更换域名/账号时运行。

P0 的额外注意点：

- **先备份**：升级前跑一次 `sudo systemctl start chatbot-backup.service`（现有备份已包含 `chat.db`、`files/`、`.env`、`provider_keys.json`）；
- **新表自动创建**：应用启动时 `WorkspaceBase.metadata.create_all()` 补建 `projects`/`runs`；旧 `sessions/messages/files` 结构不改、旧数据不动，无需手工 SQL；
- **版本号仍是 1.0.0**：`/api/health` 不能判断 P0 是否上线；升级后要查 `GET /api/skills`（应含 `defense-deck@1.0.0`）并打开 `/projects` 新建/运行一次；
- **单 worker 阻塞**：项目运行约 10 s（10 页 PPT + 讲稿）会占用同步请求；演示用小资料、不要在公网同时发起多项目运行；2Mbps 下大附件与大 zip 会慢；
- **不要外传发布包/备份**：发布包不含 `.env`/DB/Key（已核对），但备份含明文凭据；Basic Auth 共享口令仍应只给课程成员。

本次核对**没有登录或改动线上服务器**，也**没有上传发布包**。需要我执行上传/部署时请明确授权；可沿用你已有的 SSH 方式，不要把私钥或真实口令写进聊天。发布包在文档提交后重新生成；具体文件名与校验值见本轮最终汇报。

## 9. 残余风险与建议优先级

| 优先级 | 事项 | 建议 |
| --- | --- | --- |
| 高（待你决定） | Git 历史含 5 个旧提交的本地路径（姓名）与全部旧提交作者邮箱 | 答辩前可接受并披露；答辩后如需彻底清除，授权后重写历史并强推；新提交用 GitHub noreply（已开始） |
| 中 | 共享工作区无账号/owner/限流；任何 Basic Auth 访问者可运行项目、消耗模型额度、查看全部运行与交付包 | 答辩前不扩大访问范围、不强推密钥；后续加应用内账号/归属/限流，或至少在 Caddy 加限流与访问白名单 |
| 中 | 无 CSP（Caddy 可加）、无 CSRF token；依赖 Basic Auth | 上线前评估给 Caddy 加 `Content-Security-Policy`（先 report-only）与 `Permissions-Policy`；保持无 CORS 现状 |
| 低 | 生成文档的 `docProps` 带库/模板默认作者与 2013 时间 | 后续在生成器中统一设置标题/作者/备注（如 `MachineFX`）并清除模板默认值；无个人隐私泄露 |
| 低 | `runs`/文件无清理、zip 无大小上限、备份明文同机 | 后续加保留策略/配额、zip 大小限制、备份加密与异地；答辩演示控制资料/产物大小 |
| 低 | Python 依赖未做 CVE 库扫描；无 CI/SCA | 引入 `pip-audit`/Dependabot 或 CI 定时扫描；npm audit 已 0 漏洞（2026-12-28） |
| 低 | 未做第三方渗透测试/跨浏览器安全矩阵 | 课堂项目范围内接受；若公网长期运行再做专项评估 |

## 10. 复核与参考

- 安全加固提交：`574f154`；功能提交：`c7c0eb0`、`9cba372`；文档/证据：`9c4718d`；本次安全复核文档随下一个文档提交入库。
- 设计说明书的密钥/隐私边界、已知限制与部署章节：`docs/软件设计说明书.md` 8.2、8.7、9.3、9.4、10、12.2、12.3。
- 真实 E2E 与浏览器证据：`docs/evidence/README.md`；交付包样本：`docs/examples/machinefx-defense-deck-delivery.zip`。
- 部署步骤与升级验收：`deploy/README.md`（本轮补充 P0 回归项）。
- 本地 Ollama / R1 适配器与线上部署证据：`docs/evidence/local-r1-adapter-2026-12-28.json`、`docs/evidence/online-deploy-2026-12-28.json`；部署步骤、备份与清理见 `docs/本地大模型部署与项目交接.md` 9.9。
- 复核脚本保留在本地 `最终答辩/_draft/security/`（`scan_repo.py`、`inspect_findings.py`、`inspect_artifacts.py`），未纳入仓库；其中包含用于命中的敏感模式，请勿上传或提交。

> 本记录不包含被判定为敏感的实际值（姓名、个人邮箱、旧服务器地址/域名、内网地址、Key 等）。如需定位历史遗留的具体提交，可私下运行 `git log -S` 或向我索取；公开文档不列出。
