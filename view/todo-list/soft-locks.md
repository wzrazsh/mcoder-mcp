# 软锁中心页面开发规约

## 页面目标
- 展示当前软锁、冲突与建议操作；支持续约、释放与清理

## 入口与导航
- 路由：`/locks`

## 数据源与接口
- 已有操作：`lock_resource`、`renew_lock`、`release_lock`、`cleanup_locks`
- 建议新增资源：`codex://soft-locks`（Phase 1.5）
  - 字段：`resource/owner/reason/expires_at/age/conflicts[]`

## 交互说明
- 锁列表
  - 字段：`resource/owner/reason/expires_at/age`
  - 颜色提示：即将过期高亮
- 冲突提示
  - `conflicts[]` 展示与其他锁/任务的关系
- 操作
  - 续约：输入 `ttl`
  - 释放：二次确认
  - 清理过期：批量执行

## 弹出/侧滑交互
- 续约锁
  - 字段：`resource`、`ttl`
  - 提交：`renew_lock`
- 释放锁
  - 字段：`resource`
  - 提交：`release_lock`

## 后端业务映射
- 所有操作写入审计与事件；刷新列表

## 可测试性与验收
- 过期锁在清理后不再显示
- 冲突信息可定位到相关任务/文件

## 开发清单
- 组件：锁表格、冲突提示、批量操作条
- 路由：`/locks`

## 安全与约束
- 批量删除需额外确认；记录操作者信息
