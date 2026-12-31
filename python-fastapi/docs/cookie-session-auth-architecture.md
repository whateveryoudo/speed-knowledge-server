# Cookie + Redis Session 与短期票据认证架构说明

## 1. 背景与设计目标

随着平台引入多空间动态子域（线上 `*.speeddoc.cn`、本地 `*.speed.localhost`），原有的 `localStorage` + JWT + `?auth_token=` URL 透传方案存在以下问题：

- **跨子域不便**：`localStorage` 按 Origin 隔离，用户直接在新标签页打开 `https://space2.speeddoc.cn/...` 时无法共享登录态，且 `?auth_token=` 会短暂暴露在浏览器历史与日志中。
- **XSS 风险与无法主动吊销**：JWT 存放在前端可读存储中一旦遭遇 XSS 即会泄露，且无状态 JWT 无法在服务端即时踢下线/登出。
- **多端/第三方集成约束**：实时协同（Hocuspocus）、站内通知（Socket.IO）以及 OnlyOffice Document Server 无法直接依赖浏览器的 `HttpOnly` Cookie 完成全部鉴权。

因此采用 **HttpOnly Cookie + Redis Session + 双重 CSRF 防护 + 短期不透明票据（Ticket）** 的统一架构，并彻底移除用户态 JWT。

---

## 2. 核心架构与数据流

### 2.1 登录与会话签发（`POST /api/v1/auth/login`）

1. 校验账号密码与图形验证码通过后，后端生成两个随机不透明令牌：
   - `session_id`：存入 Redis `auth:session:{session_id} -> user_id`，TTL 为 `ACCESS_TOKEN_EXPIRE_MINUTES * 60`。
   - `csrf_token`：用于前端 Double Submit Cookie 校验。
2. 响应同时下发两个 Cookie（均为 `SameSite=lax`，`Path=/`）：
   - `session_id`：`HttpOnly=True`（前端 JS 不可读，防 XSS），`Domain` 由 `resolve_cookie_domain` 解析。
   - `csrf_token`：`HttpOnly=False`（前端 JS 可读取并写入请求头 `X-CSRF-TOKEN`）。
3. 返回体为 `LoginResponse(user=UserBrief)`，不再返回 `access_token`。

### 2.2 常规接口鉴权（`app/core/deps.py`）

- `get_current_user` / `get_optional_current_user` 从 `request.cookies.get(settings.SESSION_COOKIE_NAME)` 读取 `session_id`。
- 通过 `get_session_user_id(redis_client, session_id)` 查询 Redis 获取 `user_id`，再加载用户对象；Redis 中不存在或已过期则返回 `401`。

### 2.3 登出与会话吊销（`POST /api/v1/auth/logout`）

- 从 Cookie 读取 `session_id`，调用 `revoke_session` 删除 Redis 中的 `auth:session:{session_id}`。
- 服务端立即清除 `session_id` 与 `csrf_token` Cookie，已签发的会话即时失效。

---

## 3. 双重安全防护（Origin + Double Submit Cookie CSRF）

实现位于 `app/core/csrf.py` 与 `app/main.py` 中的 `csrf_and_origin_middleware`，仅对写请求（`POST`、`PUT`、`PATCH`、`DELETE`）生效：

1. **内部服务放行**：若请求头携带合法的 `X-Internal-Token`（与 `settings.INTERNAL_SERVICE_TOKEN` 常量时间比对一致），直接放行。
2. **第一层防线（Origin / Referer 校验）**：提取请求 `Origin`（缺失时回退 `Referer` 的 scheme + host），校验其必须匹配 `settings.ALLOWED_ORIGIN_REGEX`（生产覆盖 `*.speeddoc.cn`，本地覆盖 `*.speed.localhost`、`localhost`、`127.0.0.1`），否则返回 `403`。
3. **第二层防线（Double Submit Cookie）**：
   - 豁免登录前/无会话路径：`/auth/login`、`/auth/logout`、`/users/`（注册）。
   - 当请求携带 `session_id` Cookie 时，强制要求请求头 `X-CSRF-TOKEN` 与 Cookie 中的 `csrf_token` 完全一致（`secrets.compare_digest`），否则返回 `403`。
4. **CORS 配置**：`CORSMiddleware` 启用 `allow_credentials=True` 并使用 `allow_origin_regex=settings.ALLOWED_ORIGIN_REGEX`。
5. **多值 `Set-Cookie` 保留**：`app/main.py` 的 `response_wrapper_middleware` 在重包装 `JSONResponse` 时通过遍历 `response.raw_headers` 追加 `set-cookie`，避免 `dict(response.headers)` 合并同名头导致 `csrf_token` 丢失。

---

## 4. 短期不透明票据（WebSocket 与 OnlyOffice）

### 4.1 协同编辑与实时通知（`ws` 票据）

- **签发**：前端通过已登录的 Cookie 调用 `POST /api/v1/auth/ws-ticket`，后端在 Redis 写入 `auth:ticket:ws:{ticket} -> {"user_id": ...}`（TTL 120 秒）。
- **协同服务校验（`nodejs-nestjs` `CollaborationService`）**：
  - 前端将 `ticket` 传给 Hocuspocus；NestJS `onAuthenticate` 通过请求头 `X-WS-Ticket` + `X-Internal-Token` 调用 Python `GET /api/v1/internal/document/{identifier}/valid`。
  - Python 校验票据并调用 `PermissionService.assert_document_ability(..., DocumentAbility.DOC_EDIT)`，返回 `{ user, can_edit }`。
- **通知网关校验（`nodejs-nestjs` `NotificationGateway`）**：
  - 前端连接 Socket.IO 时在 `auth: { ticket }` 传入票据；NestJS 调用 Python `GET /api/v1/internal/auth/ws-ticket/valid` 获取 `UserBrief` 并加入 `user:{id}` 房间。

### 4.2 OnlyOffice 与附件预览（`onlyoffice` 票据）

- 浏览器内的图片/附件预览请求走同域代理路径（`VITE_APP_BASE_URL`），自动携带 `HttpOnly` 的 `session_id` Cookie。
- OnlyOffice Document Server（Docker 容器）无法使用浏览器 Cookie：
  - 前端打开 `/api/v1/attachment/onlyoffice/file-preview/{attachment_id}`（由浏览器携带 `session_id` Cookie 鉴权）。
  - 后端签发 `auth:ticket:onlyoffice:{ticket} -> {"user_id": ..., "attachment_id": ...}`（TTL 900 秒），并将 `?ticket={ticket}` 拼入 `document_url` 与 `download_url`。
  - `/attachment/preview/{attachment_id}` 与 `/attachment/download/{attachment_id}` 通过 `get_current_user_from_onlyoffice_ticket` 同时支持 `session_id` Cookie（浏览器）或 `?ticket=`（OnlyOffice，且校验 `attachment_id` 绑定）。

---

## 5. 前端改造要点（`speed-knowledge-client`）

- **`packages/sk-utils/src/authSession.ts`**：移除 `localStorage` 操作，提供 `getCookie`、`getCsrfToken`、`isLoggedIn`（通过检查 `csrf_token` Cookie 判断本地是否持有会话提示）。
- **`packages/sk-api/src/request.ts`**：开启 `withCredentials: true`；对 `post/put/patch/delete` 请求自动读取 `csrf_token` Cookie 并附加 `X-CSRF-TOKEN` 请求头。
- **`apps/web/src/store/useUserStore.ts` & `router/index.ts`**：移除前端 JWT 过期解析与 `?auth_token=` 拦截逻辑，路由守卫通过 `isLoggedIn()` + `userStore.ensureUserInfo()`（请求 `GET /api/v1/users/`）确认有效会话。
- **`apps/web/src/store/useSpaceStore.ts` & `views/invite/OrgInvite.vue`**：跨空间跳转直接跳转目标子域 URL，依靠共享 `Domain` Cookie 自动保持登录态。
- **`apps/web/src/plugins/editorApis.ts`**：附件与 OnlyOffice 入口统一基于 `VITE_APP_BASE_URL` 构造同域 URL，确保浏览器自动携带 `session_id` Cookie。

---

## 6. 环境配置与本地开发规范

| 配置项 | 本地开发（`.env`） | 生产环境（`.env.example`） | 说明 |
| --- | --- | --- | --- |
| `SESSION_COOKIE_NAME` | `session_id` | `session_id` | 会话 Cookie 名 |
| `CSRF_COOKIE_NAME` | `csrf_token` | `csrf_token` | CSRF Cookie 名 |
| `CSRF_HEADER_NAME` | `X-CSRF-TOKEN` | `X-CSRF-TOKEN` | CSRF 请求头名 |
| `COOKIE_DOMAIN` | `.speed.localhost` | `.speeddoc.cn` | 跨子域共享域名 |
| `COOKIE_SECURE` | `False` | `True` | 生产环境仅限 HTTPS 传输 |
| `ALLOWED_ORIGIN_REGEX` | 含 `speeddoc.cn` / `speed.localhost` / `localhost` | 同左（按需收紧） | Origin 与 CORS 白名单正则 |

> **本地访问规范**：统一使用 `http://speed.localhost:5173` 访问主站（组织空间为 `http://<domain>.speed.localhost:5173`），使所有本地页面共享 `.speed.localhost` Cookie。若通过 `http://localhost:5173` 访问，`resolve_cookie_domain` 会自动降级为 host-only Cookie（不设置 `Domain`），避免浏览器拒绝 `Set-Cookie`。
