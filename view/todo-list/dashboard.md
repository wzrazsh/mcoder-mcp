# 仪表盘（Dashboard）页面开发规约

## 页面目标
- 汇总系统健康、就绪、关键指标、一致性状态、协作者与待办任务概览
- 提供一键入口：触发一致性检查、清理过期锁、创建任务/评审请求

## 入口与导航
- 路由：`/dashboard`
- 导航：主导航首屏；支持从全局任意位置返回

## 数据源与接口
- 已有资源
  - `codex://healthz`：健康状态
  - `codex://readyz`：就绪状态
  - `codex://metrics`：计数指标（files/events/locks、锁等待秒数）
  - `codex://channel-report`：一致性报告摘要 JSON
  - `codex://peers`：在线协作者列表
  - 任务统计：通过 `list_pending_tasks` 聚合计数
- 新增/扩展接口（Phase 1.5+）
  - `codex://tasks/summary`：任务状态分布、近7日趋势
  - `trigger_consistency_check()` → 返回 `job_id`
  - `get_job_status(job_id)`：轮询一致性检查后台任务进度
- 数据模型（示例）
```json
{
  "healthz": {"status": "ok", "ts": 1731480000},
  "readyz": {"status": "ok"},
  "metrics": {"files": 128, "events": 5421, "locks": 3, "lock_wait_seconds": 0},
  "channel_report": {"status": "ok", "issues": 0},
  "peers": [{"id": "dev-1", "last_beat": 1731480000}],
  "tasks": {"waiting": 3, "completed": 21}
}
```

## 交互说明
- 布局
  - 顶部：健康/就绪指示灯；时间戳
  - 指标卡片：`files/events/locks/lock_wait_seconds`
  - 一致性卡片：状态+问题数；查看详情入口
  - 协作者卡片：在线人数与最近心跳
  - 待办卡片：`waiting` 数量与跳转链接
- 操作
  - 一键一致性检查：点击后创建后台任务，展示进度条与结果链接
  - 清理过期锁：调用 `cleanup_locks`；完成后刷新 `metrics`
  - 快速创建：跳转到任务创建/评审请求弹窗
- 状态与错误
  - 资源加载失败：卡片显示重试按钮与错误文案
  - 后台任务超时：提示并提供再次触发

## 弹出/侧滑交互
- 触发一致性检查
  - 字段：`allow_exemptions`（bool），`notes`（string，可选）
  - 提交：`trigger_consistency_check()` → `job_id`
  - 结果：通过 `get_job_status(job_id)` 轮询，完成后提供“查看报告”链接（跳转一致性详情页）
- 快速创建任务
  - 字段：`title`、`description`（可选）、`priority`（枚举，可选）
  - 提交：`start_task`

## 后端业务映射
- 拉取资源：并行请求 `healthz/readyz/metrics/channel-report/peers`
- 待办统计：调用 `list_pending_tasks` 聚合
- 清理过期锁：`cleanup_locks` 成功后写入审计事件
- 一致性检查：创建后台 Job（Phase 1.5），UI 轮询进度

## 可测试性与验收
- 在无 peers、无任务、无锁时展示空态
- 一致性报告存在异常项时，显式高亮并提供跳转
- 触发一致性检查后可看到“运行中→完成”状态流转

## 开发清单
- 组件：状态指示灯、指标卡片、任务计数卡片、协作者列表、告警条
- 路由：`/dashboard`
- i18n：中文为主
- 性能：所有资源并行加载；失败卡片独立重试

## 安全与约束
- 仅展示仓库内统计；不泄漏本机路径
- 后台任务接口需要幂等与超时保护

---

# 一致性详情（Dashboard 子页）
- 路由：`/dashboard/consistency`
- 拉取：`codex://channel-report`
- 展示：问题列表（缺失/重复/顺序）、受影响事件/文件；导出 JSON
- 操作：再次触发一致性检查（同上）
