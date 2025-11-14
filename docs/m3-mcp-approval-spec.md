# M3 审批全链路（mcoder-mcp 版）设计说明

## 目标与策略
- 保留脚本金标准：`scripts/m3_listener.py` 作为“监听 → 阻塞等待 → 同步校验 → 一次性结论”的基线实现
- MCP 模块等价：在 MCP 侧提供与监听器等价的审批能力（阻塞与非阻塞两种形态），共享同一校验逻辑与门槛
- 全面走 MCP：任务发起、工具调用、写事件、审批查询尽量通过 MCP 完成；脚本版作为对照与兜底

## 现状与对齐
- 事件存储：JSONL 审计源 `state/m3_events.jsonl`（`app/event_store.py:29`），阻塞等待 `wait_for_event(...)`（`app/event_store.py:69`）
- 监听器基线：`scripts/m3_listener.py` 绑定 `event_id`，捕获 `task_completed` 后依次执行：
  - 基础字段校验（`ok/summary/diff/tests` + `preview_url|preview`）（`scripts/m3_listener.py:71-75`）
  - 同步命令：`build_cmd/test_cmd/validate_cmd/integrity_cmd`（`scripts/m3_listener.py:80-87`）
  - 端点检查：`preview_url + health|health_checks`、`metrics_path + metrics_checks`（`scripts/m3_listener.py:95-101`）
  - 输出一次性结论（`scripts/m3_listener.py:103-107`）
- SQLite 侧：`state/context_store.db` 的 `events/files/file_chunks/peers/soft_locks`（`scripts/context_store.py:27-71`），已支持事件聚合与指标统计

## MCP 新增工具（建议）
- await_completion(event_id: string, timeout: int=3600, source: 'jsonl'|'db'='jsonl') → { approved: bool, base_ok: bool, strict_ok: bool, errors?: [], logs_dir: string, summary: string }
  - 行为：复用监听器逻辑；阻塞至 `task_completed(event_id)` 命中或超时；执行与脚本相同的严格校验；返回结构化结果
  - 超时策略：
    - 默认超时 `timeout=3600` 秒，允许调用侧上调，建议最大不超过 `86400` 秒
    - 超时返回 `{ approved: false, errors: ['TIMEOUT'] }`
    - TIMEOUT 后的处理建议：调用方可选择调用 `cancel_task(event_id, reason='timeout')` 终止本轮，或在修复前置条件后再次调用 `await_completion`
  - 日志：统一写到 `state/logs/approvals/<event_id>/` 并返回路径
- get_task_status(event_id: string) → { status: 'waiting'|'completed'|'approved'|'rejected'|'timeout', last_result?: {...} }
  - 行为：查询最近一次校验概览；不触发新校验
- start_task(payload: object) → { event_id: string }
  - 行为：由 Trea 通过 MCP 发起 `task_started`（内部使用 `ensure_event_id('M3')`），将 payload 落盘到 JSONL/DB 并返回 `event_id`
- cancel_task(event_id: string, reason: string) → { ok: boolean }
  - 行为与语义：
    - 写入 `task_canceled` 事件（`channel='trea'`），记录 `reason`
    - 若存在正在进行的审批作业，标记为 `canceled` 并终止等待；不写 `task_failed`
    - 幂等：多次调用仅记录一次有效取消结果
- revalidate(event_id: string, timeout: int=3600) → 同 await_completion
  - 行为与语义：
    - 在不更改任何事件的前提下，对“该 `event_id` 最新的 `task_completed`”重新执行严格校验
    - 若尚未出现 `task_completed`，返回 `{ approved: false, errors: ['WAITING'] }`
    - 幂等：同样输入应得到相同校验结果；日志覆盖或按时间分卷保存
- list_pending_tasks(channel?: string, status?: 'waiting'|'rejected') → { items: Array<{event_id, channel, last_seen, status}> }
  - 行为：用于并行任务观测；从 JSONL 或 DB 汇总未通过/等待中的任务
  - 状态规则：
    - waiting：已见 `task_started`，未见 `task_completed`
    - rejected：最近一次校验为 `REJECTED`
    - approved：最近一次校验为 `APPROVED`（默认不返回，除非指定）
  - 优先级：本期可选，建议作为“待完善（低优先级）”实现，避免误解为必做项

## 校验门槛（与脚本一致）
- 基础字段：`ok/summary/diff/tests` + `preview_url|preview`
- 心跳：默认 `--min-heartbeats 3 --max-gap 300 --since-start 1`（可配置），只统计本轮 `task_started` 之后心跳
- 锁链：`lock_acquired → lock_renewed → negotiation(ALREADY_HANDLED) → lock_released` 顺序正确
- 完整性：`scripts/context_store_integrity.py` 返回 `ok=true`
- 命令：`build_cmd/test_cmd/validate_cmd/integrity_cmd` 退出码为 0；HTTP 端点返回 2xx、指标命中

## 事件与存储策略
- 双写：保留 JSONL 审计源 `state/m3_events.jsonl`，同时镜像至 `SQLite.events`（字段：`event_id/channel/event_type/timestamp/payload_json`）
- 差异项：`sequence/content_hash` 写入 `payload_json.sequence/payload_json.content_hash`
- 幂等：以 `(event_id,event_type,timestamp)` 或 `content_hash` 去重；重复 `task_completed` 视为回归覆盖

## 日志与可观测
- 命令输出：统一落盘 `state/logs/approvals/<event_id>/[build|test|validate|integrity].log`
- 结果归档：审批开始/结果追加写入 `events`（`approval_started/approval_result`）与 `state/approvals/<event_id>.json`

## 安全与约束
- 命令白名单：现阶段仅允许仓库内脚本与 `python -m compileall` 这类固定格式；禁止外部任意命令
- 环境变量白名单：注入 `PYTHONIOENCODING`，其余敏感变量默认不透传
- 网络检查：默认以本地端点为主，减少对外网依赖

## 可选异步模式（后续）
- 引入作业存储（job store）：`await_completion` 返回 `job_id`，配合 `get_task_status(job_id)` 轮询；适配极长校验或并发审批
- 守护式 orchestrator：循环消费 `task_started` 队列，逐个审批后记录结果；待长耗时/大规模时再引入

## 分阶段落地
1) 抽取公共校验模块（从 `m3_listener.py` 提炼基础字段校验、命令执行器、HTTP 检查、心跳/锁链校验）
2) 新增 MCP 工具 `await_completion/get_task_status/start_task/cancel_task/revalidate`，内部复用公共校验
3) 启用事件双写与迁移（JSONL→SQLite），保留 JSONL 作为审计源
4) 日志与结果归档路径统一
5) 安全白名单与参数检查

## 代码参考
- 事件写入：`app/event_store.py:29`
- 阻塞等待：`app/event_store.py:69`
- 监听器主逻辑：`scripts/m3_listener.py:45-107`
- SQLite 初始化与表：`scripts/context_store.py:27-71`
- 指标聚合：`simple_mcp_server.py:391-422`

## 待完善清单
- 公共校验模块化：脚本与 MCP 侧共享，消除双实现
- MCP 工具的长时作业与超时策略：默认超时必定返回 TIMEOUT，不做“自动通过”
- `list_pending_tasks` 的多维筛选与排序（按 `channel/status/timestamp`）
- `cancel_task` 在审批进行时的中断语义与幂等处理
- JSONL→SQLite 迁移脚本与幂等策略
