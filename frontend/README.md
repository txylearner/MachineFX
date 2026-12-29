# frontend —— Vue 3 界面（Router + Pinia）

第八次作业的前端：会话、聊天、Agent 过程与来源都在这一套界面里；答辩前新增了 `/projects` 项目列表与 `/projects/:id` 项目交付详情页；2026-12-29 新增 `/login` 登录页、单账号登录守卫、修改密码弹窗与退出入口。
模型选择与 API 密钥弹窗同时支持 4 家云端供应商和本地 Ollama（`requires_key=false` 的项显示“无需 Key”，不显示 Key 输入框）；示例/生产模板默认 DeepSeek。本地 R1 的工具调用由后端受约束 JSON 适配器完成，`qwen3` 走原生 tools；前端只感知 `provider=ollama`。
页面切换交给 Vue Router，跨组件状态交给 Pinia，接口统一走 `/api`；登录态保存在 HttpOnly Cookie 中，前端只记用户名与 CSRF Token；项目页使用组件本地状态，不新增 store。
安全与隐私复核见 `docs/security-audit-2026-12-28.md` 与 `docs/security-audit-2026-12-29-single-account-auth.md`。

## 命令

```bash
cd frontend
npm install
npm run dev      # http://localhost:5173（需先启动后端 8000）
npm run build    # 产物在 dist/，由 FastAPI 在 8000 端口托管
npm run preview
```

首次使用前在后端 `backend` 目录执行 `python -m chatbot.cli.account init` 创建唯一登录账号；前端没有注册入口。

开发期 `vite.config.js` 把 `/api` 原样转发到 `http://127.0.0.1:8000`，不做 rewrite；
接口地址来自 `VITE_API_BASE`，默认 `/api`（`import.meta.env.VITE_API_BASE ?? '/api'`）。
需要指向别的后端时，复制 `.env.local` 并写 `VITE_API_BASE=http://127.0.0.1:8000/api`（该文件已被忽略）。

## 路由

| 路径 | 视图 | 说明 |
| --- | --- | --- |
| `/login` | `LoginView` | 公开登录页；不提供注册链接；已登录访问会重定向到站内目标或 `/chat`；登录后回到 `?redirect=` 指定的站内路径 |
| `/` | — | 重定向到 `/chat` |
| `/chat/:sessionId?` | `ChatView` | 不带参数时自动跳到最近会话或新建草稿；刷新深链不 404 |
| `/about` | `SessionsView` | 会话管理 + 关于（作业允许 `/sessions` 或 `/about`，见根 README 的取舍说明） |
| `/projects` | `ProjectsView` | 项目列表：新建弹窗、空/加载/错误态、单账号空间说明 |
| `/projects/:id` | `ProjectDetailView` | 项目详情：契约、Skill、资料、运行、运行历史、检查与交付包导出；未知 id 显示 404 态；**FAIL 或无交付物时隐藏导出按钮并提示** |
| `/:pathMatch(.*)*` | `NotFoundView` | 404 页 |

视图全部用 `() => import(...)` 懒加载，构建时会按路由拆 chunk；`LoginView`、`ProjectsView`、`ProjectDetailView` 各有独立 chunk。项目 API 只在 `/api` 下，`/projects` 刷新由后端 SPA fallback 返回页面。
除 `/login` 之外的页面都由全局 `router.beforeEach` 先恢复登录态：未登录跳转到 `/login?redirect=<站内路径>`，已登录访问 `/login` 跳回站内目标；`redirect` 经 `safeInternalPath()` 过滤，拒绝 `//evil.com`、反斜杠与控制字符。路由守卫只改善体验，真正的权限边界在后端。

## 状态（Pinia）

| store | 内容 |
| --- | --- |
| `stores/auth.js` | State：用户名、CSRF Token（仅内存）、checked、initialized（登录页状态探测）、statusError；Getter：`isAuthenticated / checking`；Action：`ensureSession / fetchStatus / login / logout / changePassword / clear`；不保存密码或会话令牌，不写 localStorage/sessionStorage |
| `stores/chat.js` | State：会话、当前会话、消息、loading/error/sending、agentMode、providers、provider（选中的 provider 写 localStorage）、pendingFiles/uploading、steps/sources；Getter：标题、条数、筛选后的会话、`modelLabel / providerOptions / composerPlaceholder / fileCount`；Action：`loadProviders / setProvider / loadSessions / loadMessages / uploadFiles / removePendingFile / newSession / removeSession / send / stop / toggleAgent` |
| `stores/ui.js` | 主题（深/浅，写 localStorage）与侧栏开合 |

约定：**组件不直接改业务 state**，一律调 Action；例外是侧栏搜索词 `search` 通过 `v-model` 直接写入。前端状态只是缓存，刷新以后端为准。
切换会话时用「序号牌」丢弃迟到的旧响应，避免 A 会话的结果盖到 B 会话上。

**项目页不新增 Pinia store**：`ProjectsView`（列表/弹窗开关）、`ProjectDetailView`（详情/运行表单/运行中计时/错误）、`ProjectFormModal`（表单字段、资料选择、技能/模型选项）各自用 `ref`/`computed` 保存本地状态，经 `api` 调后端；不读写聊天 store，也不展示/修改聊天消息。

## 目录

```text
src/
├── main.js                 # createApp + Pinia + Router；注册全局 401 处理（清登录态并回登录页）
├── App.vue                 # 启动校验占位、登录页独立布局、顶栏（导航 + 当前用户 + API 密钥 + 改密 + 退出 + 主题）与弹窗
├── theme.js                # Naive UI 主题变量（亮/暗）
├── assets/main.css         # 设计变量与全局样式
├── api/client.js           # 统一 base/错误、Cookie 同源请求、自动附加 X-CSRF-Token、401 处理、各接口与上传
├── api/stream.js           # /chat/stream 逐块读取
├── stores/auth.js          # 登录态 / CSRF / 初始化检测 / 登录与退出动作
├── stores/chat.js          # 会话 / 消息 / Agent 过程 / 待发送附件
├── stores/ui.js            # 主题 / 侧栏
├── router/index.js         # 路由表 + 登录守卫 + 安全站内 redirect
├── utils/
│   ├── format.js           # 相对时间等既有格式化
│   ├── url.js              # safeHttpUrl（来源仅 http/https）、safeInternalPath（登录后 redirect 防开放重定向）
│   └── projects.js         # 项目页：时间/耗时/字节、Skill 预填验收、工具名、check 汇总（re-export safeHttpUrl）
├── views/
│   ├── LoginView.vue       # 登录页：账号/密码、错误与 429/503 提示、账号未初始化提示、改密成功提示、主题切换
│   ├── ChatView.vue        # 侧栏 + 头部 + 消息 + 模型选择 + 附件上传 + 实时耗时 + Agent 开关 + 输入框 + 错误条
│   ├── SessionsView.vue    # 会话卡片：打开 / 删除 / 新建 + 关于
│   ├── ProjectsView.vue    # 项目列表：加载/空/错误态、新建弹窗、单账号空间说明
│   ├── ProjectDetailView.vue # 项目详情：契约、Skill/资料侧栏、运行表单+计时、运行历史、检查、导出（FAIL/无交付物时阻断）、404
│   └── NotFoundView.vue    # 404
└── components/
    ├── AppSidebar.vue      # 会话列表、搜索、新建、主题
    ├── ChatHeader.vue      # 标题、当前模型标签、消息数、删除确认
    ├── MessageList.vue     # 骨架屏 / 空状态 / 气泡 / Agent 过程插槽
    ├── MessageBubble.vue   # 气泡、代码块、复制、流式光标、耗时、文件卡片
    ├── ChatComposer.vue    # 输入区：Enter 发送、Shift+Enter 换行、附件上传、生成中变「停止」
    ├── EmptyState.vue      # 空状态与示例话题
    ├── AgentSteps.vue      # steps（已搜索：关键词 + 条数）与 sources（可点击链接）
    ├── ProviderKeyModal.vue # 顶栏 API 密钥弹窗：云端逐家填写/清除、本地显示“无需 Key”、状态标签（无管理员口令）
    ├── ChangePasswordModal.vue # 修改密码：当前密码 + 新密码 + 确认；成功后由外层清登录态、跳登录页
    ├── ProjectFormModal.vue # 新建项目：Skill 预选/验收预填、字段校验、资料上传、创建
    └── FileCards.vue       # 消息/项目资料/运行产物文件卡片：类型图标、大小、下载链接
```

## 交互要点

- **登录与退出**：登录页提交用户名/密码到 `POST /api/auth/login`；后端统一报“用户名或密码不正确”，429 显示限流提示；账号未初始化时登录页提示在服务器运行 `python -m chatbot.cli.account init`。登录成功后只在内存中保存用户名与 CSRF Token，会话令牌只在 HttpOnly Cookie；刷新时通过 `GET /api/auth/me` 恢复。退出调用 `POST /api/auth/logout`（自动带 CSRF），清空本地状态并回到 `/login`；顶栏显示当前用户名、改密（锁图标）与退出按钮。
- **会话失效与 401**：业务请求收到 401 时，`client.js` 调用 `main.js` 注册的处理函数：清空 auth store、跳转到 `/login?redirect=<当前站内路径>`；`/auth/login`、`/auth/me`、`/auth/status` 不触发该跳转，避免登录失败或首屏探测时误跳。刷新后旧标签页重新登录会使旧页面的 CSRF 失效，写操作会提示 403 并需要刷新。
- **修改密码**：顶栏锁图标打开 `ChangePasswordModal`；校验当前密码、新密码 ≥12 位且两次一致、不能与当前密码相同。成功时后端撤销全部会话并清 Cookie，弹窗只发出 `changed` 事件；`App.vue` 统一清空登录态、关闭弹窗、跳转 `/login?changed=1` 并显示成功提示——避免“先清状态导致弹窗提前卸载、改密事件丢失”的竞态。
- **API 密钥**：顶栏“API 密钥”按钮打开弹窗；云端供应商输入 Key（密码框，不回显），保存或清除运行时 Key；
  本地 Ollama 由 `/api/providers` 返回 `requires_key=false`，弹窗显示“无需 Key”和说明、不渲染输入框，也不参与保存/清除；
  弹窗通过 `GET /api/providers` 读取 `key_source`；保存/清除使用“登录 Cookie + 自动附加的 X-CSRF-Token”，不再有管理员口令输入或 `sessionStorage` 缓存；Key 输入框在保存成功后清空；
- **模型切换**：输入区上方的 `n-select` 读取 `GET /api/providers`；未配置 Key 的云端供应商置灰，本地 Ollama 免 Key 可用；选择写入 localStorage。发送时把 `provider` 传给 `/chat/stream` 或 `/agent`，切换供应商不会丢当前会话历史；本地模型不可用时后端返回 503 中文提示，错误条显示在输入区上方，可切回云端；本机 `.env` 默认 `ollama` 时打开即选中“本地 Ollama · deepseek-r1:8b”；本地 R1 的 Agent/项目工具调用由后端适配器处理，前端展示 `files`/`steps` 的方式不变；
- **附件上传**：输入框回形针选择 `.txt / .md / .docx`；前端限制最多 3 个并校验扩展名，10MB 由后端校验（改限制需同步前端）。先调 `POST /api/files` 上传，再在发送时带 `attachment_ids`；非中止失败时附件放回待发送区，输入文本由视图回填；用户主动停止时不回填输入；
- **文件产物**：Agent 返回的 `files` 渲染在回复下方，点击卡片下载；上传附件在用户消息下方显示；刷新会话时由 `GET /api/sessions/{id}/messages` 返回的 `files` 恢复；
- **耗时反馈**：发送期间显示“正在处理… X.Xs”（100ms 刷新），结束后消息元信息显示“用时 …”（＜1 s 显示 ms，否则保留一位小数秒）；Agent 用服务端 `elapsed_ms`，普通流式用客户端耗时；普通聊天的耗时只存在当前页面内存，P0 项目运行的 `elapsed_ms` 写入 `runs`；
- **Agent 开关**：关闭时走 `/chat/stream`（流式），开启时走 `/agent`（整包返回，可调用搜索与文件工具）；
- **过程与来源**：响应里的 `steps` / `sources` 渲染在最后一条回复下方；来源链接先经 `safeHttpUrl()` 校验，仅 http/https 可点击，新窗口打开并带 `rel="noopener noreferrer"`，异常协议显示为纯文本；
- **停止**：两种模式都用 `AbortController` 中止浏览器等待，已生成的内容保留；Agent 服务端同步调用不会被真正取消，可能继续落库；用户主动停止不追加“回复可能不完整”，仅非中止的连接错误且已有内容时才追加；
- **错误分流**：404 提示会话不存在，502/503 提示服务异常，网络错误提示服务无法连接；错误条的“重试/重新连接”只重新拉取会话与当前历史，不自动重发上一条；首次离线且无会话时 `newSession()` 会清空 error，只剩侧栏“服务未连接”；发送中切换会话可能残留旧 trace（已知边界）；
- **自动滚动**：新消息、Agent 过程或文件卡片出现时滚到底部；
- **窄屏**：≤960px 侧栏变抽屉，输入区与提示条收窄；顶栏导航保持单行，≤420px 隐藏品牌文字。
- **项目页**：`/projects` 加载 `/api/skills` 与 `/api/projects`；新建弹窗先逐个 `POST /api/files`（≤3 个、单文件 ≤10MB、`.txt/.md/.docx`），再带 `material_ids` 创建；选中 `defense-deck` 且验收为空时预填 4 条验收标准。新建弹窗的“默认模型”下拉来自 `/api/providers`，会列出可用的本地 Ollama（模板默认仍跟随服务端 DeepSeek；本机 `.env` 默认 `ollama`）；本地模型是否适合项目交付取决于其工具调用能力（R1 走后端受约束 JSON 适配器，`qwen3` 走原生 tools，详见交接文档）。详情页把 `skill.starters[0]` 填入“本次要求”；运行期间每 100ms 刷新计时并禁用输入/推荐提问/按钮；成功后静默刷新并滚动到新运行卡，失败时保留错误并展示已落库的失败记录。成功运行展示文件卡片、来源（仅 http/https 可点击）、5 项检查、6 项未检查项；**导出按钮由 `canExportRun(run)` 控制：仅当运行成功、检查无 FAIL 且有交付物时渲染；否则显示“存在未通过的确定性检查（FAIL）/没有生成交付物，不能导出交付包”的阻断提示**。
- **项目页边界**：不支持编辑/删除/归档、追加/移除资料、项目内连续聊天或侧栏分组；页面明确提示“单账号模式：登录后所有会话、文件和项目由当前唯一账号统一管理，不区分成员权限”，不是多用户隔离；运行回复按纯文本显示（不执行 HTML），模型 Markdown 标记会原样呈现；来源链接仅 http/https 可点击，导出链接指向站内固定接口；WARN（如“待补充”）与要点缺失不影响导出按钮显示，但“可导出”不等于“内容可提交”，仍需人工核对 6 项未检查项。
- **安全与缓存**：前端不使用 `v-html`/`innerHTML`/`eval`，模型输出按文本插值；CSRF Token 只在内存、会话令牌只在 HttpOnly Cookie；后端对除 `/assets/` 外的响应（含 `/api/*`、根路径业务接口、登录页与文档页）统一 `Cache-Control: no-store`；详见 `docs/security-audit-2026-12-29-single-account-auth.md`。

## 对接的接口

| 前端动作 | 接口 |
| --- | --- |
| 登录页初始化状态 | `GET /api/auth/status`（公开） |
| 登录 / 当前会话 / 退出 / 改密 | `POST /api/auth/login` / `GET /api/auth/me` / `POST /api/auth/logout` / `POST /api/auth/change-password`（后两个及写请求带 CSRF） |
| 模型目录 | `GET /api/providers` |
| 上传附件 | `POST /api/files`（multipart `file`，txt / md / docx） |
| 下载附件/产物 | `GET /api/files/{id}/download` |
| 保存供应商密钥 | `PUT /api/providers/{id}/key`（登录 + CSRF） |
| 清除供应商密钥 | `DELETE /api/providers/{id}/key`（登录 + CSRF） |
| 会话列表 | `GET /api/sessions/overview` |
| 打开会话 | `GET /api/sessions/{id}/messages`（返回每条消息的 `files`） |
| 普通发送 | `POST /api/chat/stream` |
| Agent 发送 | `POST /api/agent`（返回 `reply + steps + sources + files + elapsed_ms`） |
| 删除会话 | `DELETE /api/sessions/{id}` |
| Skill 目录 | `GET /api/skills` |
| 项目列表 | `GET /api/projects` |
| 新建项目 | `POST /api/projects`（契约 + `skill_id` + `material_ids` + 可选 `default_provider`） |
| 项目详情 | `GET /api/projects/{id}`（含 `materials`、`runs`、`skill`） |
| 运行项目 | `POST /api/projects/{id}/run`（`{message}`；同步返回 `RunInfo` 与 `checks`） |
| 导出交付包 | `GET /api/projects/{id}/export?run_id=`（`<a download>` 直接下载 zip；失败/无产物/检查 FAIL 返回 404，WARN 可导出；前端按 `canExportRun` 隐藏按钮并提示） |
| 连接状态 | 会话加载与发送请求会更新 `online`；列表/发送失败显示错误条，首次离线无会话时仅侧栏提示未连接；`SessionsView` 无独立错误/离线 UI |
