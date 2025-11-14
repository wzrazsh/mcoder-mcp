# 后端接口开发顺序与契约（与前端已实现页面对齐）

> 目的：提供可直接开发与联调的 HTTP 接口清单与实现顺序，对齐前端 `view/src/api/mockApi.js` 的 real 模式映射与页面需求。优先交付只读资源，再逐步完善写操作。

## 全局约定
- Base URL：`{realApiBase}`（建议本地为 `http://127.0.0.1:8000`）
- 协议：HTTP JSON，`Content-Type: application/json; charset=utf-8`
- 认证：本地开发阶段免鉴权；后续若引入鉴权，通过 Header 扩展
- 错误格式：`{ code: string, message: string, hint?: string }`，HTTP 状态码与语义一致
- 分页：`limit`、`cursor`、`order=asc|desc`；返回 `next_cursor`（如无则为空）
- 幂等：写接口可选 Header `Idempotency-Key: <uuid>`；服务端去重

---

## Phase 1：只读资源（先联通页面）

1) 健康与就绪（仪表盘）
- GET `/healthz` → `{ status: "ok"|"bad", ts: number }`
- GET `/readyz` → `{ status: "ok"|"not_ready" }`
- GET `/metrics` → `{ files: number, events: number, locks: number, lock_wait_seconds: number }`

2) 一致性摘要（仪表盘/审批）
- GET `/channel-report` → `{ status: "ok"|"warn"|"error", issues: number }`

3) 协作者（仪表盘/Peers）
- GET `/peers` → `[{ id: string, role?: string, last_beat: number }]`

4) 任务列表与摘要（仪表盘/任务）
- GET `/tasks` → `{ items: [{ id, title, status, updated_at, description? }] }`
- GET `/tasks/summary` → `{ waiting: number, completed: number }`

5) 审批待办（审批）
- GET `/approvals/pending` → `{ items: [{ id, subject, status, updated_at }] }`

6) 软锁列表（软锁中心）
- GET `/soft-locks` → `{ items: [{ resource, owner, reason, expires_at }] }`

7) 事件与审计（事件/日志）
- GET `/events/recent?cursor?` → `{ items: [{ time, type, resource, summary }], next_cursor?: string }`
- GET `/audit-log?cursor?` → `{ items: [{ time, type, resource, summary }], next_cursor?: string }`

8) 文档与文件（文档/文件）
- GET `/docs/index` → `{ items: [{ title, path }] }`
- GET `/docs/{path}` → 文本内容（`text/plain; charset=utf-8`）
- GET `/files/index` → `{ items: string[] }`（相对路径）
- GET `/files/chunks?path=...` → `{ content: string }`（可先整文件，后续支持范围）

9) 配置（设置）
- GET `/config` → `{ FASTMCP_STREAMABLE_HTTP_PATH, EVENT_ID_PREFIX, WAL, CLEANUP_THRESHOLD, ... }`

---

## Phase 1.5：后台任务与触发器（仪表盘/审批）

10) 一致性检查后台任务
- POST `/trigger_consistency` → `{ job_id: string }`
- GET `/jobs/{job_id}` → `{ status: "running"|"completed"|"failed", progress?: number, result?: any, error?: {code,message} }`

---

## Phase 2：写操作（任务/审批/软锁/工具）

11) 任务流（任务）
- POST `/tasks/start` → 请求：`{ title: string, description?: string, priority?: string, assignee?: string, tags?: string[], estimate?: number }` → 响应：`{ id, title, status: "waiting", updated_at, description? }`
- POST `/tasks/await_completion` → 请求：`{ task_id: string }` → 响应：`{ completed: boolean, checks?: [{ name, status, started_at?, finished_at?, details? }] }`
- POST `/tasks/revalidate` → 请求：`{ task_id: string }` → 响应：`{ ok: boolean, checks: [...] }`
- POST `/tasks/cancel` → 请求：`{ task_id: string }` → 响应：`{ ok: boolean }`
- GET `/tasks/{id}` → `{ id, title, status, updated_at, description?, priority?, assignee?, tags?, elapsed? }`
- POST `/tasks/handoff` → 请求：`{ task_id: string, to_role: string, notes?: string }` → 响应：`{ ok: boolean }`

12) 审批闭环（审批）
- POST `/approvals/request_review` → 请求：`{ subject: string, reason?: string, attachments?: string[] }` → 响应：`{ id: string }`
- POST `/approvals/publish_decision` → 请求：`{ id: string, decision: "approve"|"reject", notes?: string }` → 响应：`{ ok: boolean }`

13) 软锁操作（软锁中心/文件）
- POST `/locks/acquire` → 请求：`{ resource: string, ttl: number, reason?: string }` → 响应：`{ ok: boolean }`
- POST `/locks/renew` → 请求：`{ resource: string, ttl: number }` → 响应：`{ ok: boolean }`
- POST `/locks/release` → 请求：`{ resource: string }` → 响应：`{ ok: boolean }`
- POST `/locks/cleanup` → 请求：`{}` → 响应：`{ count: number }`

14) 工具目录与执行（工具）
- GET `/tools` → `{ tools: [{ name, category, params: [{ name, type, placeholder?, options?[] }] }] }`
- POST `/tools/execute` → 请求：`{ name: string, params: Record<string, any>, idempotency_key?: string }` → 响应：`{ event_id: string, ok: boolean, output?: any, error?: {code,message} }`

---

## 字段约束与实现提示
- 时间：统一 ISO8601（`YYYY-MM-DDTHH:mm:ss.sssZ`），或 Unix 秒（文档中标明）
- 编码：UTF-8
- 仓库边界：所有路径均为仓库内相对路径；服务端需校验拒绝越权
- JSONL/SQLite：只读资源可从 SQLite 聚合；若无则回读 JSONL；写操作需写审计事件
- 长耗时：`await_completion`、一致性检查走后台任务；前端已实现轮询
- 分项校验：建议在 `checks[]` 给出 name/status/details，便于 UI 可视化

---

## 开发顺序（建议）
1. `/healthz` `/readyz` `/metrics` `/channel-report` `/peers`
2. `/tasks` `/tasks/summary` `/approvals/pending` `/soft-locks`
3. `/events/recent` `/audit-log` 分页（可先返回固定页）
4. `/docs/index` `/docs/{path}` `/files/index` `/files/chunks`
5. `/config`
6. `/trigger_consistency` `/jobs/{job_id}`（后台任务）
7. 任务写接口：`/tasks/start` `/tasks/revalidate` `/tasks/cancel` `/tasks/{id}` `/tasks/await_completion` `/tasks/handoff`
8. 审批写接口：`/approvals/request_review` `/approvals/publish_decision`
9. 软锁写接口：`/locks/acquire|renew|release|cleanup`
10. 工具：`/tools` `/tools/execute`

---

## 响应示例（片段）
- GET `/healthz`
```json
{ "status": "ok", "ts": 1731480000 }
```
- GET `/metrics`
```json
{ "files": 128, "events": 5421, "locks": 3, "lock_wait_seconds": 0 }
```
- GET `/tasks`
```json
{ "items": [
  { "id": "T1001", "title": "实现仪表盘卡片", "status": "waiting", "updated_at": "2025-11-13T02:00:00Z" }
] }
```
- POST `/tools/execute`
```json
{ "event_id": "evt-1731480100000", "ok": true, "output": { "name": "list_files", "params": {"path_prefix": "src/"} } }
```

---

## 页面映射（关键）
- 仪表盘：`/healthz` `/readyz` `/metrics` `/channel-report` `/peers` `/tasks/summary` `/trigger_consistency` `/jobs/{job_id}` `/locks/cleanup`
- 工具：`/tools` `/tools/execute`
- 任务：`/tasks` `/tasks/summary` `/tasks/start` `/tasks/await_completion` `/tasks/revalidate` `/tasks/cancel` `/tasks/{id}` `/tasks/handoff`
- 文档：`/docs/index` `/docs/{path}`
- 文件：`/files/index` `/files/chunks`
- 审批与一致性：`/approvals/pending` `/approvals/request_review` `/approvals/publish_decision` `/channel-report` `/trigger_consistency` `/jobs/{job_id}`
- 软锁：`/soft-locks` `/locks/acquire|renew|release|cleanup`
- 事件与日志：`/events/recent` `/audit-log`
- 设置：`/config`

> 完成本文件 Phase 1 接口后，即可将 `view/app-config.json` 切为 `{ "apiMode": "real", "realApiBase": "http://127.0.0.1:8000" }` 进行首轮联调；其余写接口可按顺序逐步落地。