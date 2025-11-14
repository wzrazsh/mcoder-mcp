# mCoder MCP 可视化界面——页面规划与功能清单（需求对齐稿）

> 目标：为本地 MCP 服务与相关脚本/存储提供可视化操作与观测能力。本稿仅做需求对齐与信息架构规划，不包含具体页面开发任务与技术落地细节。

## 1. 背景与范围
- 项目定位：基于 MCP（Model Context Protocol）的本地服务与工具集，围绕事件一致性、上下文缓存（SQLite/JSONL）、审批与协作（软锁/审计）展开，供本地开发与集成（Codex/Trea/CI）使用。
- 界面目标：
  - 提供“开发工具管理、任务管理、过程文档管理”的核心能力
  - 补充仪表盘、文件/上下文浏览、审批与一致性、软锁与协作、运行与事件、系统设置等模块
  - 聚合 `codex://*` 资源、MCP 工具方法与 SQLite/JSONL 数据为直观页面
- 非目标：
  - 本阶段不引入复杂的用户账号系统与外部鉴权；以单机开发者工具为主
  - 不定义具体前端框架与技术实现

## 2. 主要用户与场景
- 开发者：本地调试、查看健康与一致性、管理工具与运行、排错
- 项目/产品：查看任务/审批进度、过程文档与产物、发布决策
- 维护者：监控指标、查看日志与审计、处理异常队列

## 3. 设计约束与原则
- 数据源双轨：JSONL 为审计源，SQLite 为加速缓存；优先读 `context_store.db`，必要回退 JSONL
- 本地单用户：不做复杂 RBAC；展示 `to_role` 等语义字段并完整审计
- 文件边界：所有文件访问限定于仓库目录内（遵守 `_ensure_repo_path`）
- 阻塞操作：审批/等待可长时阻塞；前端以异步轮询/通知为主
- 健康容错：部分校验依赖本地 HTTP；界面需容错不可用状态

## 4. 全局信息架构与导航
- 仪表盘
- 开发工具管理（初步需求）
- 任务管理（初步需求）
- 过程文档管理（初步需求）
- 文件与上下文浏览
- 审批与一致性
- 软锁中心
- 协作者（Peers）
- 运行与事件
- 日志与审计
- 系统设置

---

## 5. 页面规划与功能清单

### 5.1 仪表盘
- 健康与就绪：`codex://healthz`, `codex://readyz` 状态指示
- 指标概览：`codex://metrics`（files/events/locks/心跳耗时）卡片与趋势
- 一致性摘要：`codex://channel-report` 的要点统计与“查看详情”入口
- 活跃任务与审批：待处理任务计数、最新状态（来自 `list_pending_tasks/get_task_status`）
- 在线协作者：`codex://peers` 列表与心跳
- 快捷操作：启动一致性检查、清理过期锁、创建任务/评审请求

### 5.2 开发工具管理（初步需求）
- 工具目录：展示可用 MCP 工具（如 `list_files/read_context/request_review/handoff_task/publish_decision/lock_*` 等）
- 工具详情：输入参数说明、示例、幂等/审计说明
- 执行面板：
  - 文件类：浏览/选择相对路径，`list_files` 过滤，`read_context` 预览
  - 协作类：`request_review/handoff_task/publish_decision` 表单执行，结果与审计 ID 展示
  - 软锁类：`lock_resource/renew_lock/release_lock/cleanup_locks` 操作与状态反馈
- 执行历史：最近调用列表、参数与结果、事件 ID、错误重试
- 兼容性与健康：与服务运行状态联动，灰显不可用工具

### 5.3 任务管理（初步需求）
- 任务视图：列表/看板/搜索筛选（状态、优先级、负责人、标签、创建时间）
- 任务创建与编辑：映射 `start_task` 参数；支持标签/备注/附件
- 任务流转：
  - 等待/推进：`await_completion` 非阻塞轮询；`revalidate` 重新校验；`cancel_task` 取消
  - 状态查询：`get_task_status` 实时刷新；失败重试
- 子任务/依赖：基于语义字段或扩展标签管理（第一阶段可选）
- 统计报表：按状态分布、耗时、近7日趋势

### 5.4 过程文档管理（初步需求）
- 文档库：按目录/标签聚合（优先对 `docs/`、`session_summary.md` 及约定目录）
- 文档阅读：
  - `codex://session-summary` 渲染会话摘要
  - 直接读取仓库内 Markdown/文本（通过 `read_context` 或后端直读）
- 文档版本与历史：
  - 基于审计/事件时间线展示变更历史（从 `events`/JSONL 提取）
  - 对比差异与回链到相关任务/评审
- 模板与发布：常用模板快捷创建；草稿/发布状态与审计记录

### 5.5 文件与上下文浏览
- 文件树与检索：受仓库边界限制，隐藏敏感/无关项
- 快照片段：从 SQLite `file_chunks` 分页读取，快速预览大文件
- 最近事件：展示与文件相关的 `events` 日志（写入、镜像、评审等）
- 关联操作：发起评审、申请软锁、记录备注

### 5.6 审批与一致性
- 审批队列：基于 `list_pending_tasks` 与审计字段聚合待办
- 评审面板：`request_review/publish_decision` 形成完整闭环，附理由/证据
- 一致性报告：
  - 拉取 `codex://channel-report` 展示问题项（缺失/重复/顺序异常）
  - 一键触发脚本（后台执行一致性检查），完成后刷新
- 严格校验：将 `validators` 的检查项与结果可视化（命令/HTTP 健康/指标）

### 5.7 软锁中心
- 锁列表：当前锁、持有者、过期时间、原因
- 操作：续约/释放/清理过期锁；冲突提示与风险确认
- 关联视图：显示相关文件/任务/事件链接

### 5.8 协作者（Peers）
- 在线列表：`codex://peers` 数据，含心跳与最近活动
- 协作动作：任务转交（`handoff_task(to_role)`）、@通知（前端本地）
- 审计轨迹：交接/决策记录与时间线

### 5.9 运行与事件
- 运行记录：结合 `scripts/run_with_event.py` 的事件域执行历史（事件 ID、命令、快照结果、镜像完成）
- 事件时间线：从 SQLite `events` 聚合过滤，支持按事件类型/资源筛选
- 重试与回放：对幂等操作提供安全重放入口（标注风险与审计）

### 5.10 日志与审计
- 应用日志：最近启动与错误摘录（本地读取/流式日志视图）
- 审计查询：按事件 ID/资源/操作者/时间段过滤查询 JSONL 源与 DB 记录
- 导出：导出报告或原始 JSONL 片段

### 5.11 系统设置
- 服务：端口/路径（如 `FASTMCP_STREAMABLE_HTTP_PATH`）与健康配置
- 事件：`EVENT_ID_PREFIX`、序列号存储路径、时间窗口
- 审计与镜像：JSONL/SQLite 策略（WAL、清理阈值、备份）
- 标签/字典：任务优先级、角色、常用模板
- 开发集成：CI 检查开关、Webhook（预留）、Git 关联（预留）

---

## 6. 数据与能力映射（页面→后端）
- 资源（只读）：
  - 仪表盘/监控：`codex://healthz`, `codex://readyz`, `codex://metrics`
  - 一致性：`codex://channel-report`
  - 协作：`codex://peers`
  - 会话：`codex://session-summary`
- 工具（读写）：
  - 文件/上下文：`list_files`, `read_context`
  - 协作/评审：`request_review`, `handoff_task`, `publish_decision`
  - 软锁：`lock_resource`, `renew_lock`, `release_lock`, `cleanup_locks`
  - 任务/审批：`start_task`, `await_completion`, `get_task_status`, `cancel_task`, `revalidate`, `list_pending_tasks`
- 存储：
  - SQLite：`files`, `file_chunks`, `events`, `peers`, `soft_locks`（分页/过滤）
  - JSONL：原始审计（对照/导出/问题定位）

## 7. 典型工作流（示例）
- 发起评审→审阅→发布决策→自动记录审计→产生事件与文档回链
- 创建任务→等待/推进→状态查询→失败重试/重新验证→完成
- 文件变更→事件镜像→一致性检查生成报告→仪表盘告警→定位与修复
- 获取软锁→编辑/快照→续约/释放→审计可追踪

## 8. 里程碑与分期
- Phase 1（MVP）
  - 仪表盘（健康/指标/一致性摘要）
  - 开发工具管理（工具目录+执行面板+历史）
  - 任务管理（创建/状态查询/非阻塞等待）
  - 过程文档管理（阅读+session-summary 渲染）
  - 文件与上下文浏览（文件树+快照片段）
  - 系统设置（基础项）
- Phase 2
  - 看板视图、统计报表、审批面板、软锁中心、事件时间线
  - 一致性报告详情与一键检查、严格校验可视化
- Phase 3
  - 审计导出、Webhook/CI 集成、模板与发布流、主题/i18n、插件扩展

## 9. 风险与假设
- 假设本地单用户，无外部鉴权；如需引入 RBAC，则需补充用户/会话/权限模型
- 长时阻塞调用需以轮询与异步通知实现，防止前端假死
- JSONL 体量增长需提供归档与清理策略，避免读写性能回退
- Windows/编码/长路径等兼容性在文件/日志展示处需特别处理

## 10. 后续补充材料（落地阶段）
- 接口契约（请求/响应/错误码）
- 组件与交互规范（表格、卡片、时间线、Diff 视图）
- 空态/加载/错误态与可观测性埋点
- 性能预算与分页策略

> 本稿覆盖“开发工具管理、任务管理、过程文档管理”的基础能力，并结合现有 MCP 资源与脚本能力补充了关键页面与跨页能力。若无异议，可据此拆解为用户故事与 UI 组件任务进入开发。

---

## 11. 需求映射（基于 Codex 分析）

以下对照现有实现确认界面需求的可用数据源与能力，逐项给出结论：

- 仪表盘核心资源
  - 结论：接受
  - 依据：`codex://session-summary`, `codex://channel-report`, `codex://healthz/readyz`, `codex://peers`, `codex://metrics` 已在 MCP 端暴露，对应 view 中的健康、指标、一致性和协作者卡片（view/mcoder-view.md 5.1 节）。
  - 参考：simple_mcp_server.py:189-460

- 开发工具管理（工具目录与执行面板）
  - 结论：接受
  - 依据：文件类（`list_files`/`read_context`）、协作类（`request_review`/`handoff_task`/`publish_decision`）与软锁类（`lock_*`/`cleanup_locks`）已实现，执行写入 SQLite 审计事件，满足“幂等/审计说明”。
  - 参考：view/mcoder-view.md 5.2 节；simple_mcp_server.py:91-365；scripts/context_store.py:183-205

- 任务管理（等待/推进/重新校验）
  - 结论：接受
  - 依据：`start_task`、`await_completion`、`get_task_status`、`cancel_task`、`revalidate`、`list_pending_tasks` 已实现，且 `await_completion`/`revalidate` 复用审批校验逻辑，支撑“等待/推进/重新校验”。
  - 参考：view/mcoder-view.md 5.3 节；simple_mcp_server.py:463-520；app/approval/validators.py:64-175

- 过程文档与文件浏览（仓库边界与快照缓存）
  - 结论：接受
  - 依据：`_ensure_repo_path` 限定访问边界；`list_files`/`read_context` 优先读 SQLite `context_store.db`，缺失回退磁盘，契合“文件树/快照片段/仓库内读取”。
  - 参考：view/mcoder-view.md 5.4-5.5 节；simple_mcp_server.py:23-186；scripts/context_store.py:19-175

- 审批与一致性（脚本与资源联通）
  - 结论：接受
  - 依据：`scripts/channel_consistency_check.py` 生成 `state/channel_report.json` 供 `codex://channel-report` 展示；`run_with_event.py`/`context_store.py` 将事件、软锁与审计写入 JSONL+SQLite，满足“双轨存储+阻塞操作容错”。
  - 参考：view/mcoder-view.md 5.6 节；scripts/channel_consistency_check.py:1-170；scripts/run_with_event.py:21-200；scripts/context_store.py:19-355

- 软锁中心/协作者/系统设置的数据来源
  - 结论：接受
  - 依据：SQLite 中的 `soft_locks`、`peers`、`events` 与 `audit_events.jsonl` 为 UI 统计与回溯提供原始数据，并可通过 `context_store` 查询与更新。
  - 参考：view/mcoder-view.md 5.7-5.11 节；scripts/context_store.py:207-328

---

## 12. 主要缺口（确认与说明）

- 指标维度不足
  - 结论：接受
  - 说明：`codex://metrics` 目前仅返回文件/事件/锁的静态计数与锁等待秒数，难以支撑“趋势曲线/告警状态”。
  - 参考：simple_mcp_server.py:422-460

- 任务视图字段缺失
  - 结论：接受
  - 说明：`list_pending_tasks` 仅有 `waiting/completed`，缺少优先级、负责人、标签、耗时等维度，无法直接满足列表/看板/报表所需信息。
  - 参考：simple_mcp_server.py:502-520

- 事件/执行历史接口缺失
  - 结论：接受
  - 说明：缺少 `codex://events/*` 或搜索接口；目前仅能直接读文件，既不安全也无法分页。
  - 参考：docs/mcp_service_technical_blueprint.md:153（设想）

- 软锁读取 API 不足
  - 结论：接受
  - 说明：虽维护 `soft_locks` 表，但 MCP 端未提供列出现有锁/冲突的资源或工具，UI 无法呈现“锁列表/冲突提示”。
  - 参考：scripts/context_store.py:249-328

- 审批校验明细与一致性触发缺失
  - 结论：接受
  - 说明：`await_completion` 仅返回布尔与日志目录，缺少逐项校验明细；一致性检查仍需手动脚本，无 UI 触发入口。
  - 参考：app/approval/validators.py:64-175；scripts/channel_consistency_check.py:1-170

- 日志与审计、系统设置接口缺失
  - 结论：接受
  - 说明：`audit_events.jsonl`、`context_store.db`、环境变量等缺少封装的资源/工具用于查询/导出/修改。

---

## 13. 补强建议与接口契约草案

- 新增只读资源
  - `codex://soft-locks`：列出现有锁（resource, owner, reason, expires_at, age, conflicts[]）
  - `codex://events/recent`：最近事件分页（`limit/cursor/order`，`filters={type,resource,actor,time}`）
  - `codex://audit-log`：按时间段/类型查询审计条目，支持导出
  - `codex://tasks/summary`：任务统计聚合（状态分布、近7日趋势）

- 新增写操作/任务触发工具
  - `trigger_consistency_check()`：触发一致性检查，返回 `job_id`
  - `get_job_status(job_id)`：查询后台任务状态（进度/结果/错误）
  - `export_logs(range, types, format)`：导出审计/事件文件
  - `read_config()` / `update_config(whitelist_kv)`：读取/更新白名单配置（环境变量/状态项）

- 任务与审批扩展
  - 扩展 `start_task` 接受 `priority/assignee/tags/estimate`
  - 扩展 `list_pending_tasks` 返回上述字段与 `elapsed/blocked_by`
  - 审批校验明细：
    - 方案A：`await_completion` 增加 `checks[]`（name, status, started_at, finished_at, details）
    - 方案B：新增 `get_validation_report(task_id)` 返回分项结果

- 软锁查询能力
  - 新增 `list_locks(filters)` 工具或以 `codex://soft-locks` 资源实现
  - 提供冲突检测与清理建议字段（`conflicts[]`/`suggested_actions[]`）

- 分页与游标约定
  - 统一 `limit`、`cursor`、`order`（`asc|desc`）与 `next_cursor` 返回值
  - 对大表（events/audit）强制分页，限制单次最大条数

- 错误码与幂等键
  - 返回 `code`/`message`/`hint`，区分用户错误与系统错误
  - 写操作提供 `idempotency_key` 以防重复提交

---

## 14. 阶段交付顺序（对齐）

- Phase 1（MVP）
  - 使用现有资源快速交付：仪表盘（摘要）、开发工具管理、任务基础流、过程文档、文件/上下文浏览、基础设置
  - 并行设计新增资源/工具的契约与数据模型

- Phase 1.5（后台补强）
  - 上线 `codex://soft-locks`、`codex://events/recent`、`codex://audit-log`
  - 增加 `trigger_consistency_check`/`get_job_status` 与任务字段扩展

- Phase 2
  - 审批面板（分项校验可视化）、软锁中心、事件时间线、一致性报告详情

- Phase 3
  - 审计导出、Webhook/CI、模板/发布流、主题与扩展

---

## 15. 拒绝项与理由

- 当前无拒绝项。上述“需求映射”“主要缺口”“建议”全部接受；如在实现阶段发现与现状不符之处，将在接口契约评审时列出差异与替代方案。
