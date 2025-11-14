# 开发工具管理页面开发规约

## 页面目标
- 列出现有 MCP 工具，提供参数化执行面板与执行历史，满足幂等与审计可追踪

## 入口与导航
- 路由：`/tools`
- 子路由：`/tools/:toolName`

## 数据源与接口
- 工具清单与健康：读取服务端工具元数据（静态注册或约定清单）
- 已有工具
  - 文件类：`list_files`、`read_context`
  - 协作类：`request_review`、`handoff_task`、`publish_decision`
  - 软锁类：`lock_resource`、`renew_lock`、`release_lock`、`cleanup_locks`
- 历史记录
  - 事件来源：`events`/`audit_events.jsonl`
  - 建议新增：`codex://events/recent` 支持分页与过滤（Phase 1.5）

## 交互说明
- 工具目录
  - 分组：文件/协作/软锁/任务/系统
  - 搜索：按工具名与描述过滤
- 工具详情与执行面板
  - 动态表单：根据参数定义生成输入控件，支持校验与示例占位
  - 执行：显示请求/响应；记录 `event_id` 与审计结果
  - 幂等：支持 `idempotency_key`（如提供）
- 执行历史
  - 列表：时间、工具名、参数摘要、结果、`event_id`
  - 过滤：按工具名、时间、结果（成功/失败）
  - 分页：游标式

## 弹出/侧滑交互
- 读取文件
  - 字段：`path`（自动补全，基于 `list_files`）
  - 提交：`read_context`；支持片段预览与全文下载
- 申请/发布评审
  - 字段：`subject`、`reason`、`attachments`（可选）
  - 提交：`request_review`；发布用 `publish_decision`（`decision`、`notes`）
- 锁操作
  - 获取/续约/释放/清理，对应 `lock_*` 系列

## 后端业务映射
- 表单到工具参数一一映射；执行成功写入事件与审计
- 历史记录读取来源于 `events`；分页通过 `codex://events/recent`

## 可测试性与验收
- 工具执行参数校验失败显示就地错误
- 执行完成后可在历史中看到同一 `event_id`
- 失败重试可复用上次参数

## 开发清单
- 组件：工具目录、参数表单渲染器、执行结果视图、历史列表
- 路由：`/tools`、`/tools/:toolName`
- 性能：`list_files` 自动补全需防抖与分页

## 安全与约束
- 严格遵守 `_ensure_repo_path` 生成的相对路径
- 隐藏潜在敏感目录；限制一次读取大小（片段优先）
