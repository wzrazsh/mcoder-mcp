# MCP Streamable HTTP 接入说明

> 适用于本仓库的 Simple MCP Server（`python simple_mcp_server.py`）。  
> 服务端只暴露 **一个** JSON-RPC 入口：`POST /mcp`，且需要先建立 SSE 会话。

## 1. 基础要求

| 项目 | 说明 |
| --- | --- |
| URL | `POST /mcp`（其余路径均返回友好提示） |
| 内容类型 | `Content-Type: application/json` |
| Accept | **必须同时**包含 `text/event-stream` 和 `application/json`，例如：`Accept: text/event-stream, application/json` |
| 会话 | 首次 `GET /mcp`（同样的 Accept 头）获取 `mcp-session-id`，后续请求在 Header 中复用 |
| 协议 | JSON-RPC 2.0 |

> 如果只传 `text/event-stream` 或缺失 `application/json`，服务器会返回 `406 Not Acceptable` 并在 body 中提示需要两个 MIME。

## 2. 会话与初始化流程

1. **建立 SSE 流**
   ```bash
   curl -N http://localhost:8000/mcp \
     -H "Accept: text/event-stream, application/json"
   ```
   响应头会包含 `mcp-session-id: <ID>`。请记录该 ID。

2. **初始化**
   ```bash
   curl http://localhost:8000/mcp \
     -H "Accept: text/event-stream, application/json" \
     -H "Content-Type: application/json" \
     -H "mcp-session-id: <上一步获取的 ID>" \
     -d '{
       "jsonrpc": "2.0",
       "id": "init-1",
       "method": "initialize",
       "params": {
         "clientInfo": {"name": "demo-client", "version": "1.0.0"},
         "protocolVersion": "2024-11-05"
       }
     }'
   ```
   初始化完成后即可继续发送 `list_tools`、`tools/call` 等请求。所有请求都走 `POST /mcp`。

## 3. 会话状态广播与查询

- `register_peer` 建议随 `arguments` 附带 `session_id`、`role`、`agent`、`capabilities_json`，可选 `round_index`、`phase`、`status_text`，服务器会将这些字段写入事件日志与会话存储。
- `publish_status` 用于广播当前阶段，示例：

```json
{
  "jsonrpc": "2.0",
  "id": "status-1",
  "method": "tools/call",
  "params": {
    "name": "publish_status",
    "arguments": {
      "status": "in_progress",
      "info": "bootstrapping requirements",
      "session_id": "sess-local",
      "peer_id": "dev-1",
      "role": "developer",
      "round_index": 2,
      "phase": "analysis"
    }
  }
}
```

- 使用 `status/get`（tools/call）可按 `session_id`/`peer_id`/`event_id` 查询最新状态；`codex://peers` 资源会返回每个协作者的 `status/round/phase/updated_at` 等字段。
- 阶段 2/3 工具示例：订阅 `{"method":"tools/call","params":{"name":"tasks/subscribe","arguments":{"filters":{"session_id":"...","event_id":"WEB-...","types":["doc_created","review_requested"]}}}}`；增量 `{"method":"tools/call","params":{"name":"tasks/get_updates","arguments":{"event_id":"WEB-...","since_sequence":30}}}`；续订 `{"method":"tools/call","params":{"name":"subscriptions/resume","arguments":{"subscription_id":"sub-123","new_session_id":"sess-new"}}}`；Webhook 注册 `{"method":"tools/call","params":{"name":"webhooks/register","arguments":{"event_types":["review_requested"],"url":"https://endpoint/hook","secret":"<base64>"}}}`。

## 4. tools/call 示例

示例：调用 `register_peer` 工具上报协作身份。

```json
{
  "jsonrpc": "2.0",
  "id": "peer-setup-1",
  "method": "tools/call",
  "params": {
    "name": "register_peer",
    "arguments": {
      "client_id": "dev-1",
      "role": "developer",
      "session_id": "sess-local",
      "capabilities_json": "{\"tools\":[\"list_files\",\"write_file\"]}"
    }
  }
}
```

所有工具调用都共用这一 JSON-RPC 模式，只需替换 `name` 与 `arguments`。

## 5. 常见错误与提示

- `GET /docs`：返回本文档内容；`/openapi.json` 会返回 `404` 并提示“使用 POST /mcp”——本服务没有 OpenAPI。
- `POST /mcp/…` 或 `GET /mcp/foo`：返回 `404 + JSON`，提示正确入口和必需头部（Accept、Content-Type、mcp-session-id 流程）。
- `406 Not Acceptable`：请确认 Accept 同时包含 `text/event-stream` 和 `application/json`。
- `415 Unsupported Media Type`：Content-Type 不是 `application/json`。
- `400/404` 且消息为 “Use POST /mcp…”：说明请求走错路径或忘记 JSON-RPC envelope，可对照上面的示例。
- JSON Schema：可调用 `schema_get`（tools/call）获取各工具的输入约束，避免 `-32602`。

## 6. 参考

- 入口提示也可访问 `GET /` 获得 JSON 摘要。
- `_docs/mcp_http_entrypoint.md` 即本文，可在本地直接打开或通过 `/docs` 路由读取。
