# P0 真实运行证据（2026-12-28）

本目录记录答辩前 P0「项目交付工作台」的一次真实端到端运行与浏览器走查，供离线复查。全部数据来自本机隔离环境（`127.0.0.1:18768`，独立 SQLite 与文件目录），**未访问线上服务器**，不包含真实 API Key、管理员口令、服务器地址或个人信息。

> 2026-12-28 晚新增 `local-ollama-2026-12-28.json`：本地 Ollama 0.40.26（RTX 5070 12GB / 16GB RAM）的模型、速度、显存、思考字段、tool calling（`deepseek-r1:8b` 未返回 `tool_calls`；`qwen3:8b` 真实返回）、MachineFX 本地流式/界面检查与一次 `defense-deck` 本地运行（4 PASS / 1 WARN / 0 FAIL）。未部署线上；本目录其余 P0 证据保持原样。

| 文件 | 内容 |
| --- | --- |
| `p0-e2e-2026-12-28.json` | HTTP 端到端：项目契约、2 篇材料元数据、一次成功运行（模型、耗时、10 页 PPTX + 讲稿 DOCX 元数据、5 项检查与 6 项未检查项）、交付包 manifest 与 zip 条目 |
| `p0-ui-2026-12-28.json` | Edge headless + playwright-core 对真实 `/projects`、新建弹窗、`/projects/:id` 的断言：检查摘要、导出 href、6 项未检查项、控制台/页面/HTTP 错误计数（均为 0）与 4 张截图记录 |
| `../examples/machinefx-defense-deck-delivery.zip` | 同一次真实运行导出的交付包样本（71,121 B，7 个条目），可解压复查 |
| `../images/ui-project-*.png` | 同一隔离环境下的 4 张真实项目页截图（1440×900，浅色主题） |
| `local-ollama-2026-12-28.json` | 本地 Ollama 接入实测：硬件/Ollama 版本与监听、`deepseek-r1:8b` 与 `qwen3:8b` 的速度/显存/capabilities、思考字段、R1 工具调用失败与 qwen3 成功、MachineFX 本地流式与界面断言、本地 `defense-deck` 运行与交付包（68,430 B） |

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

- **模型**：`deepseek-r1:8b`（Ollama 0.40.26：qwen3 架构、8.2B、Q4_K_M，capabilities 含 tools/thinking/completion）与 `qwen3:8b`（ModelScope `Qwen/Qwen3-8B-GGUF:Q4_K_M` 拉取后本地别名，capabilities 含 tools/thinking/completion）。
- **R1 速度/显存**：冷启动（stop 后重载）CLI 7.29 s，其中加载 4.22 s；暖机 CLI 2.95 s（289 tokens，eval rate 99.34 tok/s）；warm 流式总耗时 3.0–5.0 s、首个正文分片 2.0–3.9 s（此前为 `reasoning` 思考字段）；加载后显存占用约 9,977–10,085 MiB / 12,227 MiB，空闲基线约 2,624 MiB，`ollama ps` 显示 7.5 GB / 100% GPU / context 16384。
- **工具调用**：`deepseek-r1:8b` 三组真实请求（auto、强制单函数、原生 `/api/chat`）均**未返回 `tool_calls`**，而是输出伪 JSON / Python 代码；MachineFX `/api/agent` 返回 HTTP 200 但 `steps=[]`、`files=[]`，不能当交付成功。`qwen3:8b` 的 auto 与强制单函数请求均返回合法 `tool_calls`（`create_pptx`）。
- **本地项目**：设 `CHATBOT_OLLAMA_MODEL=qwen3:8b` 并在隔离服务（`127.0.0.1:8010`）创建 `default_provider=ollama` 的 `defense-deck` 项目：运行 39.6 s，生成 PPTX（回读 9 页；模型自称 10 页）与讲稿 DOCX，检查 4 PASS / 1 WARN / 0 FAIL（WARN 为 5 处待补充），导出 zip 68,430 B / 7 条目，不写聊天会话。**模型自称页数与实际页数不一致，项目验收若锁定 10 页仍需人工核对**。
- **MachineFX**：`/api/providers` 本地项免 Key、不泄露 base_url；本地流式首字节 2.84 s、总 3.49 s（69 分片、无 `<think>`）；Edge 无头浏览器完成 2.83 s、无 console/page error；Key 弹窗本地行 0 个输入框、4 个云端密码框。
- **未验证**：SSH 隧道、服务器→台式机真实链路、14B、并发/长稳、自动降级、线上部署。详见 `local-ollama-2026-12-28.json` 与 `docs/本地大模型部署与项目交接.md` 第 9 节。
