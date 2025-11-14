# 审批与一致性页面开发规约

## 页面目标
- 聚合审批待办、评审与决策闭环；提供一致性报告详情与触发能力

## 入口与导航
- 路由：`/approvals`
- 子路由：`/approvals/consistency`

## 数据源与接口
- 审批/任务：`list_pending_tasks`、`get_task_status`、`request_review`、`publish_decision`
- 校验：`await_completion`、`revalidate`（Phase 2 增加分项 `checks[]`）
- 一致性：`codex://channel-report`；触发 `trigger_consistency_check` + `get_job_status`（Phase 1.5）

## 交互说明
- 待办列表
  - 字段：`id/subject/status/requester/updated_at`
  - 操作：查看、发布决策、重新校验
- 评审面板
  - 左侧上下文/证据，右侧决策表单
  - 决策：`approve/reject` + `notes`
- 一致性详情
  - 问题分组：缺失/重复/顺序
  - 每项可展开查看关联事件与文件
  - 触发检查：展示后台任务进度与结果

## 弹出/侧滑交互
- 发布决策
  - 字段：`decision`（approve/reject）、`notes`
  - 提交：`publish_decision`
- 重新校验
  - 字段：`task_id`
  - 提交：`revalidate`（展示分项校验结果，Phase 2）
- 触发一致性检查
  - 字段：`allow_exemptions`、`notes`
  - 提交：`trigger_consistency_check`

## 后端业务映射
- 决策发布与重新校验写入审计
- 一致性检查统一走后台 Job，提供 `job_id` 便于轮询

## 可测试性与验收
- 待办为空时显示空态与刷新
- 决策成功后待办计数变更
- 一致性问题可跳转到关联文件/事件

## 开发清单
- 组件：待办表格、评审面板、报告列表、后台任务进度条
- 路由：`/approvals`、`/approvals/consistency`

## 安全与约束
- 审批操作需要二次确认与备注必填校验
