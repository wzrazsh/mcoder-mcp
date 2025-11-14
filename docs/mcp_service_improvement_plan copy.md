# MCP 服务改造方案（侧车监听 + Codex 执行器）

## 总体目标
- 支持在同一会话内进行多轮自动协作：事件驱动、可订阅、可恢复、可观测、可审计。
- 通过少量服务端改造：补齐会话标识广播、任务事件订阅、续会与自动触发能力。

## 会话标识广播
- 在 `initialize` 或 `register_peer` 成功后，用 `publish_status` 推送：`session_id`、`role`、`agent`、`event_id`、`round`、`phase`、`capabilities`。
- 增加查询能力 `status/get`：返回最新会话元信息 `{session_id, role, agent, round, phase, capabilities, last_updated_at}`。

### 命名与契约对齐
- 兼容已有约定：支持通过资源或端点列出 peers（与 `mcp_collaboration_improvements.md` 的 `codex://peers` 或 `/peers` 一致）。
- 建议统一：工具名使用 `tools/call` 下的 `status/get`，资源形式可选 `/peers` 或 `codex://peers`，返回字段需包含 `event_id`、`peer_id`、`session_id`、`state`。

## 任务事件订阅
- 增加 `tasks/subscribe`：按 `session_id`/`event_id`/`types` 过滤（如 `doc_created`、`review_requested`、`changes_required`、`approved`）。
- 可选资源 `events/stream`：提供过滤后的 SSE 流，避免侧车解析全部事件。

### 事件过滤与拉取
- 支持在 `GET /mcp` 建连时通过查询参数或头部指定过滤：`event_id`、`session_id`、`types`，仅推送目标事件（对齐“在 GET /mcp 中带 event_id 过滤”的建议）。
- 增加增量拉取接口别名：除 `tasks/get_updates` 外，兼容 `subscribe_events` 或 `codex://events/<event_id>` 资源形式，支持 `since_sequence` 拉取增量。

## Webhook/回调（可选）
- `webhooks/register`：配置事件路由到 `webhook_url` 或本地脚本，含 `secret` 用于 HMAC-SHA256 签名。
- 头部 `X-MCP-Signature`；载荷含 `{event_id, session_id, sequence, event_type, timestamp, payload, content_hash}`；支持重试与幂等键。

### 回调载荷对齐
- 兼容 `publish_status`、`request_review` 等事件触发，payload 建议包含 `round`、`message` 字段以便执行器确认状态文案（与协作改进文档一致）。

## 重连与续会协议
- `peers/list_active`：返回活跃 peers 与 `session_id`。
- `tasks/get_updates`：支持 `since_sequence` 增量拉取，断线后快速恢复上下文。
- 可选 `subscriptions/resume`：迁移订阅到新会话以延续监听。

### 历史恢复对齐
- 在 `register_peer` 成功响应中附带当前 `sequence`，提示客户端从何处开始追溯（与协作改进文档一致）。
- 提供 `get_task_detail` 的别名或扩展，支持 `since_sequence` 参数，方便监听脚本恢复历史。

## 错误与契约文档
- 错误码统一：`-32700` 解析失败、`-32600` 请求不合法、`-32602` 参数错误、`-32000` 服务端错误。
- 提供 `docs/mcp` 或 `docs/get`：列出必需 headers、示例请求、事件类型、协作规则、订阅与续会流程、签名与幂等规范。

### 友好错误与 Schema
- 错误响应建议包含 `hint` 与 `docs` 链接，便于脚本自愈（对齐协作改进文档）。
- 新增 `schema/get` 工具，返回各工具的 JSON Schema，明确必填字段类型，降低 `-32602` 风险。

## 安全与幂等
- 幂等键：`event_id + sequence` 或 `X-Idempotency-Key`；服务端去重。
- 速率限制：按会话对 `tools/call` 限流。
- 底层绑定：订阅与事件推送严格绑定 `session_id`；拒绝跨会话注入。

### 签名与幂等示例
- 签名头：`X-MCP-Signature: sha256=<base64>`，对回调请求体进行 HMAC-SHA256 计算并 Base64 编码。
- 幂等示例：重复 `request_review` 或 `publish_status` 的同一事件，服务器依据 `content_hash` 与 `sequence` 去重。

## 事件契约示例
- `publish_status.payload`：`{session_id, role, agent, event_id, round, phase, capabilities}`。
- `tasks/subscribe.filters`：`{"session_id":"...","event_id":"WEB-...","types":["doc_created","review_requested"]}`。

### JSON-RPC 示例
- `status/get` 请求：`{"jsonrpc":"2.0","id":"status-get-1","method":"tools/call","params":{"name":"status/get","arguments":{"event_id":"WEB-c05c98c6"}}}`。
- `tasks/get_updates` 请求：`{"jsonrpc":"2.0","id":"updates-1","method":"tools/call","params":{"name":"tasks/get_updates","arguments":{"session_id":"<sid>","event_id":"WEB-c05c98c6","since_sequence":30,"limit":100}}}`。
- `webhooks/register` 请求：`{"jsonrpc":"2.0","id":"wh-1","method":"tools/call","params":{"name":"webhooks/register","arguments":{"event_types":["review_requested","doc_created"],"url":"https://endpoint/hook","secret":"<base64-hmac-key>"}}}`。

### SSE 构帧示例
- 过滤连接：`GET /mcp?event_id=WEB-c05c98c6&types=doc_created,review_requested`，响应头含 `mcp-session-id`；事件体：
  - `event: message`，`data: {"event_id":"WEB-c05c98c6","sequence":42,"event_type":"doc_created","payload":{"path":"todolist/requirements.md"}}`

## 侧车实现要点（Windows 简版）
- 长连监听：`curl.exe --no-buffer` 维持 SSE；读取响应头缓存 `mcp-session-id`；断线自动重连并更新。
- 初始化与订阅：用当前 `mcp-session-id` 发送 `initialize`、`register_peer`、`publish_status`；随后 `tasks/subscribe` 精准订阅。
- 事件处理：收到 `doc_created`/`review_requested` 后，侧车用 `tools/call` 拉取内容并调用 Codex CLI 执行；Codex 每轮退出不影响侧车持续监听。
- 续会恢复：断线后用 `peers/list_active` + `tasks/get_updates(since_sequence)` 恢复上下文；必要时 `subscriptions/resume` 迁移订阅。

### 监控与日志
- 指标：事件延迟、失败率、重连次数、序列断点；日志包含 `event_id`、`sequence`、`session_id`、`phase`、`round`。
- 报警：长时间无事件或错误码异常（`-32602`/`-32000`）触发通知。

## 渐进上线建议
- 第一阶段：在 `publish_status` 标准化 `session_id`、`role`、`round`、`phase` 并周期广播；侧车应用层过滤事件。
- 第二阶段：上线 `tasks/subscribe` 与 `tasks/get_updates`；补充 `status/get` 与 `peers/list_active`。
- 第三阶段：上线 `webhooks/register`、签名校验、幂等与限流；发布 `docs/mcp` 契约文档。

### 验收标准
- 能在同一会话内完成至少三轮自动协作：初稿→评审请求→修改反馈→通过/收尾。
- 断线后 1 分钟内自动重连并恢复最新事件序列；丢失事件不超过 1 条且可增量补齐。
- 文档 `/docs` 完整覆盖建连、订阅、错误、签名、幂等与示例请求。

## 现状可临时方案
- 通过 `publish_status` 周期广播当前会话并指定轮次与阶段，确保服务端将事件推送到正确 `session_id`。
- 侧车暂解析全部事件并在应用层过滤 `event_id` 与 `session_id`，待订阅能力上线后切换为精准过滤。
- 服务端先行支持 webhook，将关键事件直接触发你的脚本，降低侧车解析复杂度。
