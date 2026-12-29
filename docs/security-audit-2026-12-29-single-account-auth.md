# 单账号登录门禁安全复核（2026-12-29，方案 A）

> 复核对象：PR #33（head `7b82834`，基于 `main` / `cb1cd42`；复核后已合并为 `main` 的 merge commit `8156704`）。**用户于 2026-12-29 确认完成线上部署与登录账号初始化、使用正常（助手未直接连接服务器复验）**。
> 范围：认证后端、登录/会话/CSRF/限流、请求体限制、前端登录与守卫、受保护文档、部署脚本与 Caddy 切换、回滚步骤；对照旧的 Basic Auth / `X-Admin-Token` 退出情况。
> 结论先行：**独立复核提出的 3 项问题（会话撤销竞态、未认证超大请求体、限流并发绕过）均已修复并补充测试；当前复核范围内未发现剩余的合并阻断项。** 方案 A 的固有限制（单账号共享全部数据、无 MFA/审计、内存限流等）已在上线与安全说明中明示。**本次未做第三方渗透测试、由助手实测线上 HTTPS/Caddy 切换、恢复演练与分布式压测；用户于 2026-12-29 确认已完成部署与账号初始化、使用正常，但未由助手直接复验。**

## 1. 方案与威胁模型

方案 A 的目标是封住“公网只有共享 Basic Auth / 无应用内登录”的主要缺口，不引入多用户数据模型：

- 保护对象：会话、消息、上传文件、生成产物、项目、运行记录、交付包、供应商 Key 设置、接口文档。
- 主要威胁：未登录访客访问页面/API；密码猜测与撞库；并发改密/登录的会话撤销竞态；会话令牌窃取/固定；CSRF；开放重定向；错误响应回显密码/Key；只保护 `/api` 而漏掉根路径镜像；未认证超大请求体 DoS；旧 Basic Auth 移除过早或回滚遗漏导致无门禁；部署脚本误用 `--allow-dirty` 漏文件。
- 明确不在范围内：服务器 root/数据库/备份管理员、终端恶意软件、供应链攻击（含 `/docs` 第三方 CDN）、多用户之间的横向越权（当前只有一个账号）、MFA、公开注册。

## 2. 已实施的控制

| 项目 | 实现与核对结果 |
| --- | --- |
| 账号来源 | `auth_account` 用 `CHECK (id = 1)` 限制单行；无 HTTP 注册/建号端点、无默认密码；`cli/account.py` 提供 `init` / `reset-password` / `status`，密码通过 `getpass` 隐藏输入两次，不接受命令行密码；非交互终端拒绝初始化；重置在单一事务中更新密码与撤销全部会话。 |
| 密码存储 | 标准库 `hashlib.scrypt`，随机 16B 盐，默认 N=65536/r=8/p=1（约 64 MiB），盐与参数写入哈希串；校验用存储参数与 `hmac.compare_digest`；非法格式按不匹配；策略 12–128 位、首尾无空白、不能等于登录名，改密不能与当前密码相同；无新增第三方密码库。 |
| 防枚举/时序 | 用户名或密码错误统一“用户名或密码不正确”；账号不存在时也执行等价 scrypt；登录限流在验证前原子预占名额，成功登录清零该 IP 计数。 |
| 登录会话 | 256 位随机令牌只经 Cookie `mfx_session` 下发；数据库只存 SHA-256；Cookie HttpOnly + SameSite=Lax + Path=/，生产 `CHATBOT_AUTH_COOKIE_SECURE=true` 强制 Secure，留空按请求 HTTPS 自动判断；不设 Domain，Max-Age 为绝对有效期。 |
| 会话生命周期与并发 | 默认空闲 12h / 最长 7d；每次校验比较时间与 `credential_version`；`last_seen_at` 最多每 60 秒写回；登录轮换旧 Cookie 会话；退出撤销当前会话；改密/CLI 重置在**同一事务**内更新哈希、`credential_version + 1` 并删除全部会话；改密用 `expected_version` 乐观并发；登录在写入会话前用 `create_session_if_version` 核对凭证版本，旧密码并发登录失败；过期/账号缺失/版本不一致的会话删除并返回 401。 |
| CSRF | 除登录外的写操作（chat/stream/agent/上传/删除会话/Key/退出/改密）必须带与会话绑定的 `X-CSRF-Token`，常量时间比较；GET/HEAD/OPTIONS 不需要；登录为 JSON + 限流，无 CORS。 |
| 路由覆盖 | 公开仅 `GET /api/health`、`GET /api/auth/status`、`POST /api/auth/login`、登录页/静态资源；保护依赖加在受保护子路由上，**根路径与 `/api` 双挂载同时覆盖**；`projects/skills` 各自声明同样依赖；`/docs`、`/openapi.json` 需登录且关闭 Try it out；无注册路由（测试验证 404/405）。 |
| 限流与原子性 | `LoginThrottle` 单进程内存滑动窗口：默认 900s 内同一 IP 最多 5 次失败；超过返回 429 + `Retry-After`，窗口内正确密码也拒绝；`begin()` 在验证前原子预占名额，成功 `reset()`，非凭据错误 `release()`；改密“当前密码”失败使用独立 key 限流，不影响登录计数；活动键上限 4096（满时清过期并淘汰最早键）。 |
| 请求体限制 | ASGI `BodySizeLimitMiddleware` 在鉴权/JSON 解析前执行：认证路径（`/api/auth/*`、`/auth/*`）16 KiB，其它接口 `upload_max_bytes + 2 MiB`（默认 12 MiB）；有 `Content-Length` 直接 413，无长度的 chunked 写请求最多缓冲到上限后 413；413 响应 `no-store`。 |
| DoS 缓解 | 单进程最多同时执行 2 次 scrypt（约 128 MiB）；令牌/CSRF 随机定长；公开端点不调用模型；超大请求体前置拒绝；但并发登录仍可能占用线程池等待槽位（见残余风险）。 |
| 信息泄露 | 自定义 `RequestValidationError` 处理器只返回 `type/loc/msg`，剥离 `input`，超长密码/API Key 不回显；领域错误不带上游原文；密码/令牌/CSRF 不进日志或 localStorage/sessionStorage；除 `/assets/` 外所有响应 `no-store`。 |
| 前端 | 路由守卫调用 `/auth/me`；401 统一清状态并跳 `/login?redirect=...`；`safeInternalPath()` 拒绝外链、协议相对路径、反斜杠、控制字符与 `/login`；登录页无注册链接；改密成功由 `App.vue` 统一清状态、关弹窗、跳 `/login?changed=1`；密钥弹窗无管理员口令输入；无 `v-html`/`innerHTML`/`eval`。 |
| 部署与回滚 | Caddy 模板与 `configure-caddy.sh` 不再配置 Basic Auth；新脚本先校验临时配置、再备份旧文件、替换、重载，失败恢复旧配置；`install.sh` 不生成默认账号，升级旧 `.env` 时补 auth 默认项并提示创建账号；上线步骤要求在旧 Basic Auth 仍开启时验证应用登录后再切换；回滚要求同时恢复旧应用与旧 Caddyfile；旧 `CHATBOT_ADMIN_TOKEN` 不再读取。 |

## 3. 独立复核发现与修复记录

复核形式：独立子代理只读审查工作区认证、路由、前端与部署改动（不读取 `.env`、不操作服务器）；修复后由本代理对照修复代码与新增测试复核，独立复核者也做了二次快速核对。**二次核对结论：三处问题均已关闭，代码层无合并阻断项；建议 Caddy 作为外围再补请求体/限速。**

| 严重度 | 问题 | 修复 |
| --- | --- | --- |
| 高 | **会话撤销竞态**：改密/重置先提交新哈希、再单独删除会话；登录先校验旧密码、再写入会话，两个动作间没有版本核对。若崩溃、删除失败或登录与重置并发，旧会话/旧密码新会话仍有效。 | 新增 `auth_account.credential_version` 与 `auth_sessions.credential_version`；`SQLiteAuthRepository.update_password()` 在**同一事务**内更新哈希、递增版本并删除全部会话；登录使用 `create_session_if_version()` 先核对版本再写入；`validate_session()` 校验版本；改密传入读取时的 `expected_version` 做乐观并发控制；新增单元与集成测试（版本不符会话立即 401、旧版本禁止新建会话）。 |
| 高 | **未认证请求体 DoS**：超大 JSON/form 可能在鉴权/解析前被读取；Caddy 未限制请求体；422 也不计入失败限流。 | 新增 ASGI `core/body_limit.py`，在应用入口/鉴权前限制认证路径 16 KiB、其它接口 12 MiB（默认）；`Content-Length` 直接 413，chunked 写请求最多缓冲至上限；413 不缓存。新增 Content-Length 与 chunked 两种 413 测试。 |
| 中 | **限流非原子与内存增长**：先检查后计数可被并发绕过；活跃 IP 键只有 >1000 时清理过期项，缺少硬上限。 | `LoginThrottle.begin()` 在验证前原子预占；成功 `reset()`、非凭据错误 `release()`；登录与改密均接入；`max_keys=4096`，满时先清过期再淘汰最早键；补充原子预占/归还/上限单元测试。 |
| 流程 | **打包只收 `git ls-files`**：若用 `--allow-dirty` 且新文件未跟踪，发布包会漏文件导致启动失败。 | 本 PR 完整提交全部新文件（含文档/证据/截图）后在干净工作区打包；上线步骤要求先合并 PR、同步 `main` 再 `package_release.py`，不使用 `--allow-dirty`。 |

复核者补充提醒：如果曾在一个早期本地构建中创建过缺少 `credential_version` 的 `auth_account/auth_sessions` 表，`create_all` 不会补列；该早期构建未合并/未部署，线上旧版本没有这两张表，因此正式升级无需迁移；本地若试跑过早期分支，删除这两张表并重新 `account init`（或手工 ALTER）即可。

独立复核同时确认无需改动：根路径与 `/api`、`projects/skills`、`/docs`、`/openapi.json` 均受门禁；CSRF 覆盖流式/multipart/DELETE/退出/改密/Key；Cookie HttpOnly/Secure(生产)/SameSite=Lax；scrypt 与库内仅存令牌哈希；422 去 input；前端守卫/401/redirect/无敏感存储；部署切换与回滚顺序正确；旧 `CHATBOT_ADMIN_TOKEN` 已忽略、无默认密码。

## 4. 验证证据

- **离线测试**：`215 passed, 1 warning in 24.47s`（单元 97 + 集成 118）；原 199 项保留并改用真实登录夹具，新增 18 项、移除 2 项旧管理员口令测试。覆盖：scrypt 篡改/策略、单账号生命周期、凭证版本原子撤销与乐观并发、限流窗口/原子预占/上限、CLI init/status/reset、Cookie 标志、错误文案、429、CSRF（聊天/上传/Key/退出）、空闲与绝对过期、改密策略/限流/全量撤销、除公开外全部路由 401（含根路径镜像与文档）、无注册入口、422 不回显、超大登录体 413（Content-Length + chunked）、认证配置校验、受保护文档与 OpenAPI。
- **本地 HTTP 烟雾（隔离库、127.0.0.1:18774、非线上）**：`/api/health` 200；`/api/auth/status` `{"initialized":true}`；未登录 `/api/sessions` 401 且 `Cache-Control: no-store`；未登录 `/docs` 401；20KB 登录体 413 `请求体过大`；超长密码 422 且不回显、无 `input`；登录 200，Cookie 含 HttpOnly、SameSite=Lax、Max-Age=604800（本机 http 下无 Secure）；`/api/auth/me` 200；登录后 `/api/projects` 200；无 CSRF 的 `/api/chat` 403；超长 Key 422 不回显；退出 200；退出后 `/auth/me` 401；auth 两表含 `credential_version`。
- **无头 Edge 本地走查（隔离库、临时测试账号）**：错误密码提示；正确登录进入工作台；登录后访问 `/login` 回跳；改密错误/成功、跳 `/login?changed=1` 且仅页面成功提示（0 重复 toast）、旧密码失败/新密码成功；退出后访问 `/projects` 跳 `/login?redirect=/projects`，重新登录回到项目页；API 密钥弹窗无管理员口令文案/输入；`document.cookie` 为空；移动端无横向溢出；浅色主题正常。浏览器控制台的 401/403 网络日志是预期门禁结果，无未捕获页面异常。
- **首次运行态**：空数据库启动时登录页显示“登录账号尚未初始化”与 CLI 命令，输入与提交按钮禁用；`/api/auth/status` 返回 `false`，直接登录返回 503。
- **截图**：`docs/images/ui-login-2026-12-29.png`、`ui-login-mobile-2026-12-29.png`、`ui-auth-chat-2026-12-29.png`；无密码/Cookie/Key/真实域名。
- **机器可读记录**：`docs/evidence/single-account-auth-2026-12-29.json`。

## 5. 残余风险与接受边界

| 风险 | 说明与缓解 |
| --- | --- |
| **单账号共享全部数据（方案 A 的设计边界）** | 任何持有唯一账号的人都可读写全部会话、项目、文件与 Key；没有多用户/角色/owner、审计日志、MFA、自助找回或会话管理 UI；无法区分操作者。若需多人隔离，应另做多用户方案（owner 模型 + 全量接口授权 + 迁移）。 |
| **服务器/备份持有者可读数据** | root、`chat.db`、`.env`、`provider_keys.json` 与备份均为明文/可读；备份还包含账号密码哈希、会话哈希与 CSRF；恢复旧备份会回退账号/密码/会话状态。门禁防的是未持有账号的远程访问，不是主机管理员。 |
| **分布式暴力尝试 / 线程池占用** | 限流按来源 IP、内存态、单进程；重启清零；大量 IP 可绕过单 IP 限制，无全局账号锁或验证码；scrypt 并发槽位 2 可限内存，但高并发登录会占用线程池等待槽位，仍可导致登录延迟与资源竞争。缓解：强唯一密码（≥12 位，建议更长随机口令）、HTTPS、上线后观察；后续可加边缘限流、全局退避或独立登录 executor。 |
| **无限流之外无配额** | 登录后的唯一账号仍可使用全部共享模型 Key/本地 GPU、上传至磁盘，没有每用户配额或并发队列；仍需人工控制或后续加模型/存储配额。 |
| **XSS / CSP / 第三方资源** | 应用未配置 CSP；前端不使用 `v-html`，模型输出按文本插值；会话 Cookie 为 HttpOnly。`/docs` 通过 FastAPI 默认从 CDN 加载 Swagger UI：页面已需登录且关闭 Try it out，但第三方脚本仍在应用源下执行；若供应链或 XSS 发生，攻击者可利用已登录会话（仍受 CSRF 保护，但可先取 `/auth/me`）。彻底缓解需本地化文档资源、CSP 或生产禁用 `/docs`。 |
| **旧配置/备份残留** | 旧 `/etc/caddy/Caddyfile.bak.*` 含 Basic Auth 哈希；旧应用目录备份含 `.env`；旧 `.env` 可能残留 `CHATBOT_ADMIN_TOKEN`；`/tmp` 发布包需人工清理。上线步骤要求保护/清理并提醒回滚时同时恢复旧 Caddyfile。 |
| **Cookie Secure 依赖部署配置** | 生产模板设 `CHATBOT_AUTH_COOKIE_SECURE=true`，`install.sh` 会补默认项；若被改回留空且反代头未正确传递，可能退化为非 Secure。上线验收要求在浏览器 DevTools 确认 Secure/HttpOnly/SameSite；`chatbot.service` 只信任 127.0.0.1 的代理头。 |
| **缺少账号审计与告警** | 仅有 Uvicorn/Caddy 访问日志，没有登录成功/失败、改密、Key 修改的结构化审计；限流计数不持久化。不能追溯谁在何时登录/改密。 |
| **历史隐私遗留（与本次无关）** | Git 早期提交路径含姓名、旧作者邮箱等历史问题仍未重写；见 `docs/security-audit-2026-12-28.md`。 |

## 6. 未覆盖项与结论

- **未由助手验证**：真实线上 Basic Auth→应用登录切换、真实 HTTPS 下 Secure Cookie、Caddy 证书/代理头、Windows/手机多浏览器兼容性、分布式登录压测、数小时长稳、真实备份恢复演练、第三方渗透测试、CSP 上线、`/docs` 本地化。用户于 2026-12-29 确认已完成线上部署与账号初始化、使用正常，但未提供逐项验收细节；仍可按 `docs/单账号登录上线与服务器部署步骤.md` 第 8 节逐项核对。
- **未覆盖但已有逻辑**：多标签页同时改密/登录冲突、时钟回拨、Cookie 手动删除后的前端状态、旧静态兜底页的登录体验（正式需构建 Vue）；旧单文件页没有登录 UI。
- **结论**：独立复核的 3 项问题已修复并纳入测试；在方案 A 边界被接受的前提下，可合并并按步骤部署。PR #33 已合并，且用户于 2026-12-29 确认已在服务器完成单账号版本部署与账号初始化、使用正常（助手未直接连接服务器复验；具体 Caddy 切换、Cookie `Secure` 与回滚备份位置以服务器记录和用户验收为准）。部署仍应遵循分阶段顺序（先在旧 Basic Auth 下验证应用登录、再切换，回滚同时恢复旧应用与旧 Caddyfile）。不满足多用户隔离、MFA、审计或严格合规场景；这些需后续独立建设。

