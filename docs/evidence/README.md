# P0 真实运行证据（2026-12-28）

本目录记录答辩前 P0「项目交付工作台」的一次真实端到端运行与浏览器走查，供离线复查。全部数据来自本机隔离环境（`127.0.0.1:18768`，独立 SQLite 与文件目录），**未访问线上服务器**，不包含真实 API Key、管理员口令、服务器地址或个人信息。

> 2026-12-28 晚新增两份本地证据：`local-ollama-2026-12-28.json` 记录适配器实现前的诊断（模型速度/显存/思考字段；R1 原生 tool calling 不可用）；`local-r1-adapter-2026-12-28.json` 记录当前实现：本地 R1 受约束 JSON 工具适配器、真实 `/api/agent` 与 `defense-deck` 运行、FAIL/无交付物导出保护、qwen3 回退与本地默认配置。未部署线上；本目录其余 P0 证据保持原样。

| 文件 | 内容 |
| --- | --- |
| `p0-e2e-2026-12-28.json` | HTTP 端到端：项目契约、2 篇材料元数据、一次成功运行（模型、耗时、10 页 PPTX + 讲稿 DOCX 元数据、5 项检查与 6 项未检查项）、交付包 manifest 与 zip 条目 |
| `p0-ui-2026-12-28.json` | Edge headless + playwright-core 对真实 `/projects`、新建弹窗、`/projects/:id` 的断言：检查摘要、导出 href、6 项未检查项、控制台/页面/HTTP 错误计数（均为 0）与 4 张截图记录 |
| `../examples/machinefx-defense-deck-delivery.zip` | 同一次真实运行导出的交付包样本（71,121 B，7 个条目），可解压复查 |
| `../images/ui-project-*.png` | 同一隔离环境下的 4 张真实项目页截图（1440×900，浅色主题） |
| `local-ollama-2026-12-28.json` | 适配器实现前诊断：硬件/Ollama 版本与监听、`deepseek-r1:8b` 与 `qwen3:8b` 的速度/显存/capabilities、思考字段、R1 原生工具调用失败与 qwen3 成功、本地流式与界面断言、qwen3 本地 `defense-deck` 运行（68,430 B） |
| `local-r1-adapter-2026-12-28.json` | 当前实现：R1 受约束 JSON 工具适配器根因/设计、真实 `/api/agent`（35.6 s，1 个 PPTX）、本地 R1 `defense-deck`（107 s，4 PASS / 1 WARN / 0 FAIL，zip 67,717 B）、FAIL/无交付物导出 404 与 UI 拦截、qwen3 原生回退、本地默认 ollama 与测试（199 passed） |

## 关键结果

- **环境**：Windows 本机、Python 3.13.9、Uvicorn 单 worker、仅 DeepSeek 已配置（`deepseek-chat`）；项目绑定内置 `defense-deck@1.0.0`，目标为“把 MachineFX 的 10 分钟课程答辩整理成 10 页 PPT、逐页讲稿与 5 个预判问答”。
- **材料**：`MachineFX项目简介.md`（924 B）与 `答辩要求.md`（701 B），均由仓库公开事实整理；注入 2/2 篇、773 字、0 篇截断。
- **结果**：一次运行成功；客户端总耗时 10.15 s，服务端 `elapsed_ms = 10,051`；生成 `MachineFX 10 分钟课程答辩.pptx`（10 页，37,710 B）与 `MachineFX 答辩逐页讲稿与预判问答.docx`（39,380 B）。
- **检查**：PASS 4 / WARN 1 / FAIL 0。WARN 来自占位符扫描——产物中有 16 处“待补充”，是 Skill 要求“缺数据写待补充”的结果，需人工补齐；报告同时列出 6 项未检查项（真实性、来源支持、版权/学术规范、隐私、排版、教师全部要求）。`check-report.md` 原样保留 WARN，未修改为全 PASS。
- **交付包**：71,121 B，7 个条目（`README.md`、`manifest.json`、`check-report.md`、`sources.md`、`review-checklist.md`、`deliverables/artifact-01.pptx`、`deliverables/artifact-02.docx`）；内部路径 ASCII，manifest 保留原文件名与 SHA-256；不含 `.env`、`provider_keys.json`、`chat.db`、完整聊天记录或原始资料全文。
- **持久化**：`runs` 刷新/重启/换仓库实例后仍可读；项目列表显示 1 次运行、最近成功；`/api/sessions/overview` 为空——项目运行不写聊天会话。
- **浏览器**：`consoleErrors = []`、`pageErrors = []`、`httpErrors = []`；页面显示 4 PASS / 1 WARN / 0 FAIL、6 项未检查项与带 `run_id` 的导出链接；1440px 宽度无横向溢出。

## 如何复核

1. 解压 `../examples/machinefx-defense-deck-delivery.zip`，打开 PPTX/DOCX 检查页数与内容；对照 `manifest.json` 的 `sha256` 校验 `deliverables/` 文件：

   ```powershell
   python -c "import hashlib,json; m=json.load(open('manifest.json',encoding='utf-8')); [print(f['name'], hashlib.sha256(open(f['bundle_path'],'rb').read()).hexdigest()==f['sha256']) for f in m['run']['files']]"
   ```

2. 对照 `check-report.md` 与 `p0-e2e-2026-12-28.json` 的 `checks`（应一致）；`p0-e2e` 中 `zip_entries` 与压缩包实际条目一致。
3. 对照 `p0-ui-2026-12-28.json` 与 4 张截图，确认 UI 显示的检查摘要、文件与导出链接。

## 边界

- 这是**单次**真实运行样本，不是性能基准；输出内容与 WARN 数量随模型/日期变化，无法逐字复现。
- 只验证了 DeepSeek；Kimi/GLM/Qwen 未配置，未做真实项目运行。失败运行路径（Kimi 未配置 → 503 + `failed` 运行、不可导出）由离线集成测试覆盖。
- 未访问线上服务器；公网部署状态未纳入证据。
- 采集脚本（`run_e2e.py` 与 `capture-p0.mjs`）为临时本地工具，未纳入仓库；接口契约可由 `/docs`、`backend/tests/integration/test_projects_api.py` 与设计说明书 5 / 6.5 / 9.3 核对。
- 安全与隐私复核（2026-12-28）见 [`../security-audit-2026-12-28.md`](../security-audit-2026-12-28.md)：本目录证据/样例不含个人敏感信息；当前版本、Git 历史遗留、残余风险与加固记录见该文档。

## 本地 Ollama 证据摘要（2026-12-28 晚，未上线）

- **当前实现**：Ollama 0.40.26 的 `deepseek-r1:8b` 模板不注入 `.Tools`，原生 `tool_calls` 实测不可用；已实现本地 R1 **受约束 JSON 工具适配器**（`response_format=json_schema` + 服务端白名单/参数裁剪/固定工具执行，不是原生 tool calling）。`CHATBOT_OLLAMA_TOOL_MODE=auto` 时 R1 走适配器，`qwen3:8b` 等仍走原生 tools。
- **R1 真实 `/api/agent`**：2 页测试 PPT 请求 35.6 s 完成，生成 `MachineFX R1 适配器测试.pptx`（29,214 B），reply 正确，无伪工具文本。
- **R1 本地 `defense-deck`**：隔离环境（`127.0.0.1:8010`）107.1 s；生成 PPTX 36,313 B（10 页）与讲稿 DOCX 38,175 B；检查 **4 PASS / 1 WARN / 0 FAIL**（WARN 为 DOCX 中 9 处“待补充”）；导出 zip 67,717 B / 7 条目；不写聊天会话。**质量限制**：R1 的 PPTX 只给出每页标题与默认副标题，没有要点 bullets；结构检查因只看标题关键词而 PASS，需人工补充或改用 `qwen3:8b` 回退。
- **导出保护**：存在 FAIL 或没有交付物的运行，导出接口返回 404，前端不渲染导出按钮并显示原因；仅 WARN 的运行（4 PASS / 1 WARN / 0 FAIL）仍可导出。实测失败运行（`TOOL_MODE=native`）checks 1 PASS / 2 WARN / 2 FAIL → 导出 404，页面无导出按钮、0 console error。
- **qwen3:8b 回退**：保留为备用工具模型；`CHATBOT_OLLAMA_MODEL=qwen3:8b` 走原生 tools，实测 `/api/agent` 17.7 s 生成 PPTX（29,241 B）；此前项目 E2E 39.6 s、4 PASS / 1 WARN / 0 FAIL（实读 9 页 vs 模型自称 10 页）。
- **本地默认配置**：本地 `.env` 已改为 `CHATBOT_DEFAULT_PROVIDER=ollama`、清空占位 DeepSeek Key、`CHATBOT_MAX_HISTORY=10`、`CHATBOT_OLLAMA_TOOL_MODE=auto`；浏览器打开 `/chat` 默认即“本地 Ollama · deepseek-r1:8b”，普通流式聊天 4.46 s 完成、0 错误。示例/生产模板默认仍为 DeepSeek。
- **测试/构建**：**199 passed, 1 warning in 6.51 s**（单元 90 + 集成 109；本地 R1 适配相关新增 14 项）；前端构建 4438 modules、约 0.85 s。
- **未验证**：GitHub push/PR、SSH 反向隧道、云服务器部署与线上回滚、本地真实云端 Key 回退、R1 内容质量/长稳；详见 `local-r1-adapter-2026-12-28.json` 与交接文档第 9 节。
