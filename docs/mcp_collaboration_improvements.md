# MCP 服务协作改进建议（Codex × 侧车监听场景）

## 1. 评估现状
- 原 `mcp_service_improvement_plan.md` 尽管涵盖主要能力，但存在乱码与排版混乱，实施者难以直接采纳。
- 建议分散、缺乏优先级与落地步骤，关键字段（session_id、round、phase 等）没有说明应在何处输出或如何校验。
- 需要一版聚焦“会话明确、事件可订阅、可自动触发、可恢复”的方案，便于 MCP 服务端快速执行。

## 2. 会话发布与查询
- `publish_status` / `register_peer` 成功后，payload 中附带 `{session_id, peer_id, role, agent, event_id, round, phase, capabilities}`，让监听脚本随时获知有效会话。
- 新增 `codex://peers`（或 `/peers`）列出 `{event_id, peer_id, session_id, status, last_seen}`，支持外部脚本核对绑定关系。
- 提供 `status/get`（工具或资源）以查询指定 event_id 的实时会话状态，方便断线重连后判断是否需要重新注册。

## 3. 任务事件订阅
- 新增 `tasks/subscribe` 工具：按 `event_id`、`session_id`、`types`（如 doc_created、review_requested、changes_required）过滤，返回订阅 ID 或 SSE 令牌。
- 或者暴露 `codex://events/<event_id>?since_sequence=...` 资源供客户端拉取增量事件，避免解析全量日志。
- `GET /mcp` 支持 `event_id` 过滤，只推送目标任务，减轻侧车监听端负担。

## 4. Webhook / 自动触发（可选增强）
- 提供 `webhooks/register`：配置事件类型、目标 URL / 本地脚本 / MQ，支持 `secret` 与启用/禁用操作。
- 回调时在 Header 中加入 `X-MCP-Signature`（HMAC-SHA256）和 `X-Idempotency-Key`，Body 包含 `{event_id, session_id, sequence, event_type, timestamp, payload, content_hash}`，保证安全且可去重。
- 失败自动重试并记录审计日志，方便排障。

## 5. 重连与历史恢复
- `get_task_detail` 增加 `since_sequence`，返回新增 history/状态，监听脚本掉线后可快速同步。
- 提供 `tasks/get_updates`（或 `subscriptions/resume`）将旧订阅迁移到新会话，延续监听。
- `peers/list_active` 返回当前活跃 peers，便于检查是否存在孤儿会话或重复注册。

## 6. 文档与错误提示
- `/docs`（或 `_docs/mcp_http_entrypoint.md`）新增“协作流程”章节：单入口 JSON-RPC、SSE 建连、字段含义、三轮讨论节奏、收尾方式。
- 4xx 响应返回结构化 JSON，提供 `hint` 与 `docs` 链接，例如缺少 `mcp-session-id`、Accept 不完整、JSON 解析失败等情况。
- `schema/get` 列出各工具的 JSON Schema，明确必填字段与类型，减少 `-32602`。

## 7. 安全、幂等、限流
- 所有工具和 webhook 调用支持 `X-Idempotency-Key`，服务端按 `event_id+sequence` 或 Key 去重。
- 对每个 session / peer 设置 `tools/call` 速率限制，防止脚本异常导致服务过载。
- 事件推送严格携带并校验 `session_id`，拒绝跨会话注入，保存审计日志。

## 8. 渐进式落地建议
1. **阶段 1**：标准化 `publish_status` 字段、上线 `/docs` 协作流程、提供 `codex://peers` 查询；侧车仍解析全量事件。
2. **阶段 2**：发布 `tasks/subscribe` / `events/<event_id>` 与 `get_task_detail(since_sequence)`，实现精准过滤与断线恢复。
3. **阶段 3**：上线 webhook、签名、幂等与限流机制，形成可自动触发的生产方案。

> 通过上述改造，可稳定支撑“侧车监听 + Codex 执行器”的自动化协作链路，无需人工在聊天窗口逐轮传达信息。
