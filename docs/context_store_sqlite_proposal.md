# SQLite 内容存储方案（提案）

## 1. 背景与问题

- 当前 `run_with_event.py` + `state/*.jsonl` 以纯文件快照为中心，`simple_mcp_server.list_files/read_context` 直接 `Path.glob`/`read_text`。  
- 当仓库文件数量或体积增大时，频繁扫描与读取造成显著 IO/解析成本，联调响应速度下降。  
- 需要一个集中缓存层，减少重复读取，并为后续检索、审计提供统一接口。

## 2. 目标

1. 在 `state/` 引入单一 SQLite 数据库（推荐路径 `state/context_store.db`），缓存常用文件内容、元数据与事件索引。  
2. 保留现有 JSONL 日志作为审计原件，SQLite 先作为加速层，允许渐进式迁移。  
3. MCP 工具/资源优先查询数据库，显著提升 `list_files` / `read_context` 的响应速度，并为全文检索等能力打基础。

## 3. 数据模型

| 表 | 关键列 | 说明 |
| --- | --- | --- |
| `files` | `id`, `path`(唯一), `size`, `mtime`, `hash_sha256`, `last_event_id`, `updated_at` | 文件级元数据，支撑快速列举与变更检测 |
| `file_chunks` | `file_id`, `chunk_index`, `content`(TEXT/BLOB), `content_hash` | 可选，缓存截断文本（默认前 N KB）；大文件可分块 |
| `events` | `event_id`, `channel`, `event_type`, `timestamp`, `file_id`, `payload_json` | 记录 file_snapshot / mcp 事件，替代部分 JSONL 查询 |
| `resources`（可选） | `name`, `content`, `mime_type`, `updated_at` | 缓存 `session_summary.md`、`state/channel_report.json` 等 |

示例 DDL（节选）：

```sql
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT);
CREATE TABLE IF NOT EXISTS files (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  path TEXT NOT NULL UNIQUE,
  size INTEGER NOT NULL,
  mtime REAL NOT NULL,
  hash_sha256 TEXT NOT NULL,
  last_event_id TEXT,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS file_chunks (
  file_id INTEGER NOT NULL,
  chunk_index INTEGER NOT NULL,
  content TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  PRIMARY KEY (file_id, chunk_index),
  FOREIGN KEY (file_id) REFERENCES files(id) ON DELETE CASCADE
);
```

## 4. 采集 / 同步流程

1. `scripts/run_with_event.py` 在 `_capture()` 成功后调用 `context_store.ingest(files, event_id, channel)`：  
   - 计算哈希/mtime，若未变化仅更新 `last_event_id`；  
   - 发生变化时写入 `files`（及 `file_chunks`）并记录 `events`（存储 payload JSON + 元数据）。  
2. 全程启用 WAL + `PRAGMA synchronous = NORMAL`，在保证安全的前提下提高写入吞吐。  
3. 继续维护 `state/file_bridge_events.jsonl`、`state/mcp_events.jsonl` 以作审计/回放来源，SQLite 作为快速索引层。

### `context_store.ingest` 契约（草案）

```python
def ingest(file_paths: list[str], event_id: str, channel: str) -> list[str]:
    """
    Args:
        file_paths: 需要写入/更新的仓库相对路径
        event_id: 对应 file_snapshot 事件 ID
        channel: "fb" 或 "mcp"
    Returns:
        List[str]: 成功写入的相对路径
    Raises:
        ValueError: 路径不在仓库内
        sqlite3.Error: 数据库异常（调用方需捕获并记录 warning）
    """
```

## 5. MCP 集成

- `list_files`：改为 `SELECT ... FROM files WHERE path LIKE ? ORDER BY updated_at DESC LIMIT ?`。  
- `read_context`：先查 `file_chunks`；若缺失或 `truncated=False` 但需全文，fallback 到磁盘读取并异步写回 DB。  
- 可扩展能力：  
  - `@mcp.tool("search_files")` 使用 SQLite FTS5 实现关键字检索；  
  - `@mcp.resource("codex://files/{path}")` 直接返回缓存内容；  
  - `@mcp.resource("codex://files-index")` 输出最近更新文件列表。
  
Fallback 策略：当 DB 中未命中文件时，工具自动降级为磁盘读取，并在后台触发 `context_store.ingest`，确保后续调用命中缓存。

## 6. 实施步骤

1. **数据库封装**：新增 `scripts/context_store.py`，负责 schema 初始化、迁移、读写 API。  
2. **采集入口**：修改 `run_with_event.py`，在 `_capture()` 成功后调用 `context_store.ingest`；失败时打印 warning，不阻断原有流程。  
3. **MCP 工具重构**：`simple_mcp_server.py` 在模块加载时打开只读连接（`sqlite3.connect("file:...context_store.db?mode=ro&cache=shared", uri=True)`），`list_files`/`read_context` 优先查询 DB。  
4. **补录脚本**：编写 `scripts/backfill_context_store.py`，遍历仓库把常用文件导入 DB，并使用 `shared-YYYYMMDD-XXXX` 事件 ID 进行补录。  
5. **CI / 校验**：新增 `scripts/context_store_integrity.py`，比较 DB 中的 `hash_sha256` 与 JSONL 记录，确保数据一致。

## 7. 性能与维护

- WAL + `synchronous=NORMAL` 适合频繁写入；定期执行 `VACUUM` / `ANALYZE`（可放在夜间任务或 CI）。  
- MCP server 仅持只读连接，写操作集中在 `run_with_event.py` / backfill 脚本，避免锁竞争。  
- `state/context_store.db` 应与 JSONL 同步（可放入 git-lfs / 云盘 / rsync），确保 Codex 与 Trea 共享同一数据。  
- 备份策略：  
  - 每日复制 `context_store.db` -> `state/backups/context_store_YYYYMMDD.db`；  
  - 或在 `session_summary.md` 记录“已备份 context_store.db 至 ...”以便审计。  

## 8. 协作与迁移

1. **渐进式部署**：先让 MCP 工具读 DB（缺失时 fallback），待稳定后逐步减少磁盘读取；必要时提供开关（例如 `USE_CONTEXT_STORE=1`）。  
2. **事件映射**：`files.last_event_id`、`events.event_id` 与 `session_summary.md` 记录保持一致，方便追踪。  
3. **沟通机制**：在 `session_summary.md` 或变更记录中注明“已写入 context_store.db”（尤其在补录/回填时），并共享 DB 导出链接供 Trea 审计。  
4. **后续扩展**：DB 可进一步加入 prompts/resources 元数据，满足 M3 阶段的审计、搜索、权限控制等需求。

## 9. 下一步（PoC 建议）

若 trea/Codex 需要原型验证，可按以下优先级实施：

1. 实现 `scripts/context_store.py`（包含 schema + ingest API + CLI 入口）。  
2. 在 `scripts/run_with_event.py` 中增加 ingest 钩子，默认启用，支持 `--no-context-store` 关闭。  
3. 编写 `scripts/backfill_context_store.py` 与 `scripts/context_store_integrity.py`，并将其纳入 CI。  
4. 待工具稳定后，再优化 `simple_mcp_server.py`，让 `list_files`/`read_context` 默认读取 SQLite。
