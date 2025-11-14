# M3 Rollout Plan（草案）

面向 Codex ↔ Trea 的第三阶段（M3）交付目标，覆盖 peers/角色/协商、软锁与冲突、速率限制/审计、探针与指标，以及 Context Store 一致性。当前以本地阶段为主：认证与容器化暂标注为“规划中”，其余能力以最小可用与未来扩展规划来描述，与现有实现（SQLite Context Store、目录+pattern 过滤、DB 优先读、完整性脚本、streamable-http 入口等）保持衔接。

---

## 1. 接入感知与协作分工

### 1.1 Peers 发现
- **API**：`@mcp.resource("codex://peers")`，返回字段 `client_id`, `session_id`, `ip`, `user_agent`, `role`, `capabilities`, `last_seen`，便于审计与限流绑定。
- **数据源**：服务进程维护轻量会话注册表（FastMCP lifespan/context），定期写入 SQLite `peers` 表（示例：`CREATE TABLE peers(client_id TEXT, session_id TEXT, role TEXT, capabilities TEXT, ip TEXT, user_agent TEXT, last_seen TEXT, PRIMARY KEY (client_id, session_id))`），`scripts/peers_registry.py` 监听 `run_with_event.py` / 工具调用补充长时信息。
- **返回示例**：
  ```json
  {
    "client_id": "codex-cli",
    "session_id": "sess-123",
    "ip": "127.0.0.1",
    "user_agent": "fastmcp/2.13",
    "role": "generator",
    "capabilities": ["run_with_event", "sync_recorder"],
    "last_seen": "2025-11-12T08:00:00Z"
  }
  ```

### 1.2 角色策略
- **角色分工**：`generator / reviewer / integrator`；指派信息写入 DB/`session_summary.md`。
- **权限映射**：工具/资源声明 `required_role` / `scope`，未来可在服务端启用统一校验（本地阶段暂不强制）。
- **角色变更记录**：角色切换写入 `context_store.events`（示例 payload：`{"event_type":"role_change","client_id":"codex-cli","old_role":"generator","new_role":"reviewer","timestamp":"..."}`）与 `state/role_assignments.jsonl`。

### 1.3 协商工具
- **示例工具**：`request_review`, `handoff_task`, `publish_decision` 等。
- **结果语义**：统一结构 `{status, next_action, affected_resources[], notes}`；示例：
  ```json
  {
    "status": "pending",
    "next_action": "review",
    "affected_resources": ["codex_input.txt"],
    "notes": "等待 Trea 审查"
  }
  ```
- **幂等/重试**：通过 `request_id`/`decision_id` 保证幂等，重复调用返回 `ALREADY_HANDLED` 或更新记录；错误码需列出 `ALREADY_HANDLED`, `INVALID_STATE`, `LOCK_UNAVAILABLE` 等。

---

## 2. 资源占用与锁

### 2.1 软锁 / 租约
- **数据结构**：`context_store.soft_locks(resource_path, owner, expires_at, status, notes)`。
- **工具**：`lock_resource`, `renew_lock`, `release_lock`；默认租期（示例：5 分钟，可配置），支持抢占（通过 `priority` 或 `force=True`），孤锁清理可由后台任务或 `cleanup_locks` 命令触发；失败返回 `LOCK_UNAVAILABLE`。
- **脚本支持**：`run_with_event.py` 捕获前检查锁，支持 `--force-lock`/`--wait-lock`，超时打印结构化提示。

### 2.2 冲突检测
- 在 ingest 时记录同一路径短时间多写的冲突（含差异摘要、合并建议），写入 `state/conflict_report.json` / `context_store.conflicts`，触发告警。
- `docs/m2_test_playbook.md` 增补“冲突确认 → 差异摘要 → 归并 → 再验证”步骤。

---

## 3. 安全与权限

### 3.1 认证集成（规划中）
- 文档保留 Bearer/JWT 规划（`.env` 中预留 `FASTMCP_AUTH_MODE`, `FASTMCP_AUTH_TOKEN`, `FASTMCP_OAUTH_CLIENT_ID`, `FASTMCP_OAUTH_CLIENT_SECRET` 等字段），待远程/多租环境落地时再补充 FastMCP auth 示例。

### 3.2 授权控制（RBAC/ABAC）
- 当前仍以本地可信客户端为主，先规划 `required_role`/`scope` 机制并在 Context Store 预留路径标签；未来需要精细权限时再启用服务端校验。
- 可提供最小示例（如 `scope=/docs` 仅审查者可访问）。

### 3.3 速率限制与审计
- **速率限制**：Token bucket 按 client_id/role 限制频率，指标中暴露限流计数/拒绝次数。
- **审计日志**：`state/audit_events.jsonl` 记录 `{timestamp, client_id, session_id, role, action, status, reason}`；拒绝/限流写明 reason，便于追踪。

---

## 4. 运行与可观测

### 4.1 容器化与编排（规划中）
- 目前仍以本地运行（venv + streamable-http）为主，待需要远程部署或 CI 运行时再补充 Docker/K8s 模板。

### 4.2 健康检查
- 在 `simple_mcp_server` 通过 FastMCP `custom_route` 或 uvicorn route 注册 `/healthz`（liveness）和 `/readyz`（readiness）；后续可补充代码片段示例。`scripts/health_check.py` 可本地/CI 调用。

- Prometheus 最小指标集：事件计数、锁等待时长、DB ingest 成功率/耗时、一致性失败次数、限流拒绝次数（后续补充字段名称与类型清单）。
- 日志：统一 JSON 字段 `timestamp, level, client_id, session_id, event_id, action, status, duration_ms`，写入 `state/logs/*.jsonl`，便于告警。

---

## 5. 数据一致性与性能

### 5.1 Context Store
- 坚持 SQLite + WAL + 备份策略；查询优先 DB（支持目录+pattern/分页），未命中回退磁盘并异步写回（后台任务）。
- `read_context` 返回 `truncated` 标记并触发缓存。

### 5.2 完整性校验
- `context_store_integrity.py` 支持 `--report-json` 并能分批校验；CI 归档 JSON 报告，与 `channel_consistency_check` 协同。

### 5.3 轮转与备份
- **JSONL**：建议阈值（示例 5MB）；达到后运行自动脚本执行“备份（`cp state/file_bridge_events.jsonl state/archive/file_bridge_$(date +%Y%m%d_%H%M).jsonl`） → 截断（`tail -n 200 ... > tmp && mv tmp ...`） → 在 `session_summary.md` 写摘要”。提供命令示例。
- **DB**：定期复制 `state/context_store.db`（`cp state/context_store.db state/archive/context_store_$(date +%Y%m%d_%H%M).db`），演练恢复（恢复后 rerun consistency + integrity）。

---

## 6. 技术交付要点
1. **API & Client 契约**：在 `docs/m1_local_debug.md` / `docs/m2_test_playbook.md` 固定 streamable-http+`/mcp` 流程、Accept 头、错误码、工具/资源参数；协商工具返回统一结构。
2. **性能基线**：使用 `scripts/benchmark_consistency_check.py` + 新增 `scripts/benchmark_context_store.py` 记录 DB 命中/回退耗时，文档列出阈值（例如 API p95 < 200ms）。
3. **CLI/脚本**：peers、locks、health、integrity、轮转脚本提供 `--help` 与示例。

---

## 7. 验收与量化标准

| 维度 | 验收内容 | 量化标准 |
| --- | --- | --- |
| Peers & 协作 | `codex://peers` 返回 client/session/IP/agent；协商工具输出标准结构；软锁阻止并发写，冲突检测生成合并建议 | 锁等待 < 1s；协商工具幂等 |
| 安全与权限 | Bearer/JWT/OAuth 规划保留；RBAC/ABAC 标签生效；速率限制触发并写入审计 | 未授权访问被拒并审计；限流拒绝率 < 5% |
| 运行与可观测 | 健康探针返回成功；指标/日志/告警完整 | API p95 < 200ms；一致性失败=0；告警脚本验证通过 |
| 数据一致性 | `channel_consistency_check` + `context_store_integrity --report-json` 通过；JSONL/DB 轮转与恢复演练完成 | 缺失/哈希差异=0；备份恢复后联测通过 |

---

## 8. 风险与缓解（示例）
- **DB 文件共享锁冲突**：增加重试与锁等待告警。
- **跨平台编码差异**：统一 `PYTHONIOENCODING=utf-8`，脚本/文档反复提示。
- **探针误报**：探针脚本区分启动→就绪逻辑，避免长操作导致误报。

---

## 9. 迭代建议
- **迭代 1（协作与安全）**：peers/角色/软锁与冲突、速率限制与审计、（认证规划保留）。
- **迭代 2（运行与可观测）**：探针、指标、日志规范、（Docker/K8s 规划）。
- **迭代 3（数据一致性与性能）**：完整性校验 CI 集成、轮转备份脚本、DB 异步写回、性能基线脚本与阈值。

如需进一步细化（例如 peers/软锁脚本或 PoC），可按上述迭代顺序推进并安排对应的联测与验收。

---

## 10. 阶段性开发总结（本地 M3 首次联测）

- 已实现与可用接口
  - 资源：`codex://peers`、`codex://healthz`、`codex://readyz`、`codex://metrics`
  - 工具：`lock_resource`、`renew_lock`、`release_lock`、`request_review`、`handoff_task`、`publish_decision`
  - 脚本：`scripts/peers_registry.py`（注册 peers）、`scripts/context_store_integrity.py`（完整性校验）、`scripts/backfill_context_store.py`
  - 审计：锁与协商工具调用写入 `state/audit_events.jsonl` 与 `context_store.events(event_type=audit)`

- 联测结论
  - 注册 peers 成功（codex/trea 最新会话可见）；软锁阻断生效（未释放时采集返回 `LOCK_UNAVAILABLE`）
  - 释放后采集成功，并刷新 `channel_consistency_check` 报告为一致（计数相等、零差异）

- 本地验证步骤（PowerShell）
  - 注册 peers：
    - `python scripts/peers_registry.py codex s-003 generator files,tools`
    - `python scripts/peers_registry.py trea s-004 reviewer files,tools`
  - 加锁阻断与释放：
    - `python -c "from scripts import context_store as cs; print(cs.lock_resource('E:/AIwork/mCoder-mcp/codex_input.txt','cli',60))"`
    - `python scripts/run_with_event.py --id-prefix codex --files codex_input.txt --mirror-to-mcp --wait-lock 5 --capture-timing after`
    - `python -c "from scripts import context_store as cs; print(cs.release_lock('E:/AIwork/mCoder-mcp/codex_input.txt','cli'))"`
    - `python scripts/run_with_event.py --id-prefix codex --files codex_input.txt --mirror-to-mcp --capture-timing after`
  - 刷新报告：
    - `python scripts/channel_consistency_check.py --report-json state/channel_report.json`

- 后续工作
  - 扩展协商工具审计字段（如 `request_id`/`decision_id`）与报告生成
  - 在 `codex://metrics` 增加锁等待时长、DB ingest 成功率/耗时、一致性失败次数、限流拒绝次数的统计
  - 演练冲突检测剧本并生成 `state/conflict_report.json`
