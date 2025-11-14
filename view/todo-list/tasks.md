# 任务管理页面开发规约

## 页面目标
- 提供任务创建、列表/看板、状态查询、推进/取消/重新校验等能力

## 入口与导航
- 路由：`/tasks`
- 子路由：`/tasks/kanban`、`/tasks/:id`

## 数据源与接口
- 已有工具：`start_task`、`await_completion`、`get_task_status`、`cancel_task`、`revalidate`、`list_pending_tasks`
- 建议扩展（Phase 1.5）
  - `start_task` 新增字段：`priority`、`assignee`、`tags`、`estimate`
  - `list_pending_tasks` 返回：`priority`、`assignee`、`tags`、`elapsed`、`blocked_by`
  - `codex://tasks/summary`：状态分布、趋势

## 交互说明
- 列表
  - 字段：`id/title/status/priority/assignee/tags/updated_at`
  - 筛选：状态/优先级/负责人/标签/时间
  - 分页：游标式
- 看板
  - 列：`waiting/working/blocked/completed`
  - 拖拽：更改 `status`（调用相应工具或更新逻辑）
- 详情页
  - 基本信息与审计时间线
  - 操作：`await_completion`（异步轮询）、`revalidate`、`cancel_task`

## 弹出/侧滑交互
- 新建任务
  - 字段：`title`（必填）、`description`、`priority`、`assignee`、`tags`、`estimate`
  - 提交：`start_task`
- 推进/重新校验
  - 操作：`revalidate`；显示分项校验结果（Phase 2：`checks[]`）
- 取消任务
  - 确认对话框，提交 `cancel_task`

## 后端业务映射
- 轮询模型：对长耗时 `await_completion` 提供 Job 包装或在前端做退避轮询
- 审计：所有状态变更写入 `events` 与 `audit`

## 可测试性与验收
- 无字段扩展时退化到最小字段集显示
- 任务状态切换在 UI 与后端一致
- 失败校验后可重新校验并更新详情

## 开发清单
- 组件：任务表格、看板、详情抽屉、创建表单
- 路由：`/tasks`、`/tasks/kanban`、`/tasks/:id`

## 安全与约束
- 防止重复提交：使用 `idempotency_key`
- 轮询需具备最大时长与取消控制
