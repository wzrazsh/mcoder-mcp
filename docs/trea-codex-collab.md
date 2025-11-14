# Trea ↔ Codex 协作规范（事件驱动、可恢复、可验证）

## 背景与目标
- 目标：在 MCP 环境下，Trea 与 Codex 基于一份需求拆分任务、开发、调试；每个任务有明确的完成与批准，形成闭环。
- 要求：单次任务的会话可阻塞等待到任务结束；长协作（上百次往返）保持稳定、可恢复、不依赖长聊天历史。

## 工作流总览
1. 分配任务并生成 `event_id`（同一个阶段共享）。
2. Trea 进入阻塞等待：`wait_for_event(event_type='task_completed', event_id=...)`。
3. Codex 实现与交付，写入完成事件：`record('task_completed', {...}, event_id=..., channel='codex')`。
4. Trea 验证产出（构建/测试/预览），通过则“批准任务完成”；否则退回并生成修复任务。
5. 重复直到所有任务完成后，再“批准整单完成”。

## 事件模型与接口
- 存储文件：按项目或模块划分，如 `state/codex_events.jsonl`。
- 记录接口：`app/event_store.py:29` `EventStore.record(event_type, payload, event_id=None, channel=None)`。
- 历史读取：`app/event_store.py:52` `EventStore.history(limit=None)`。
- 阻塞等待：`app/event_store.py:69` `EventStore.wait_for_event(event_type=None, event_id=None, channel=None, predicate=None, timeout=None, poll_interval=0.5, start_sequence=None)`。
- 事件字段：`event_id`、`sequence`、`channel`、`event_type`、`timestamp`、`content_hash`、`payload`。
- 事件命名建议：`task_started`、`task_progress`、`task_completed`、`task_failed`、`heartbeat`。

## 事件 ID 管理
- 生成/绑定：`app/event_context.py:70` `event_scope(prefix='shared')` 或 `app/event_context.py:87` `ensure_event_id(prefix='shared')`。
- 规则：`<prefix>-<YYYYMMDD>-<counter>`（每日自增、可按 prefix 区分来源）。

## Codex 参与方式（最小实践）
```python
from pathlib import Path
from app.event_store import EventStore
from app.event_context import ensure_event_id

# 生成/获取事件ID（建议 prefix 使用 'codex'）
eid = ensure_event_id(prefix='codex')
store = EventStore(Path('state/codex_events.jsonl'))

# 开始任务
store.record('task_started', {'task': '实现用户注册页面'}, event_id=eid, channel='codex')

# ...进行开发、运行测试、生成预览...

# 完成任务（附带必要证据）
store.record(
    'task_completed',
    {
        'ok': True,
        'summary': '注册页面完成，含表单验证与API接入',
        'diff': ['app/web/register.py', 'app/api/users.py'],
        'tests': {'passed': 12, 'failed': 0},
        'preview': 'http://localhost:8000/register'
    },
    event_id=eid,
    channel='codex'
)
```

## Trea 等待与验证（最小实践）
```python
from pathlib import Path
from app.event_store import EventStore

eid = 'codex-20250101-0001'  # 示例：来自 event_scope/ensure_event_id 的同一值
store = EventStore(Path('state/codex_events.jsonl'))

# 阻塞直到完成或超时（例如 30 分钟）
res = store.wait_for_event(event_type='task_completed', event_id=eid, timeout=1800)
if not res:
    raise TimeoutError('任务在设定时间内未完成')

# 验证：构建、测试、诊断、打开预览；通过后批准
# （此处略，按项目验证流程执行）
```

## 会话与稳定性
- 阻塞等待不产生新消息，不消耗对话上下文；只有完成或超时才输出总结并结束当前轮次。
- 事件日志持久化于 `state/*.jsonl`，可在断线后通过 `history()` 恢复上下文。
- 使用 `content_hash` 去重比对，避免重复与内容漂移。
- 对长协作采用分任务推进：一次只处理一个在途任务，完成后再进入下一任务。

## 批准与推进
- 批准标准：必须包含变更摘要、测试通过、预览可用，必要时附影响评估（性能/安全/兼容）。
- 批准动作：批准后开始下一个任务；不批准则生成修复任务并重新阻塞等待。
- 整单完成：所有任务通过后，再进行“整单批准”。

## 故障恢复与超时
- 心跳事件：按约定周期写入 `heartbeat`，便于监控 Codex 运行状态。
- 超时策略：合理设置 `timeout`；超时输出失败总结并结束当前轮次，等待人工决策。
- 文件切分：按模块拆分事件文件，避免单文件过大影响 IO。

## 代码参考（快速定位）
- `app/event_store.py:29` 事件写入（record）
- `app/event_store.py:52` 历史读取（history）
- `app/event_store.py:69` 阻塞等待（wait_for_event）
- `app/event_context.py:22` 事件 ID 分配器（EventIDAllocator）
- `app/event_context.py:70` 事件作用域（event_scope）
- `app/event_context.py:87` 获取/保证事件ID（ensure_event_id）

---
如需 Codex 加入讨论：请使用上述事件约定与示例，将阶段产出写入到约定的 `state/*.jsonl` 文件，并在完成时写入 `task_completed` 事件。我将阻塞等待该事件并在验证后给予批准或反馈。

