# 过程文档管理页面开发规约

## 页面目标
- 集中文档阅读、版本历史、差异对比与模板发布

## 入口与导航
- 路由：`/docs`
- 子路由：`/docs/:path*`

## 数据源与接口
- 已有资源：`codex://session-summary`
- 文件读取：`list_files`（用于选择）、`read_context`（优先 SQLite 片段）
- 版本历史：从 `events` 审计中按文件聚合
- 建议新增（可选）
  - `codex://docs/index`：预置文档索引（`docs/` 与约定目录）
  - `codex://events/recent`：分页读取与文件相关的事件

## 交互说明
- 文档库
  - 左侧目录树（只显示仓库内允许路径），右侧文档渲染
  - 搜索：按文件名/标题
- 文档阅读
  - Markdown 渲染，目录大纲跳转
  - 原文/源码切换（文本模式）
- 版本与历史
  - 时间线：事件列表（创建/修改/评审/发布）
  - 对比：相邻版本差异（侧-by-侧）
- 模板与发布
  - 从模板创建：选择模板→输入标题/路径→生成文件（提交工具链：由后端脚本执行）
  - 发布：记录发布事件与备注

## 弹出/侧滑交互
- 选择文档
  - 字段：`path`（自动补全，基于 `list_files`）
- 从模板创建
  - 字段：`template`、`title`、`target_path`、`notes`
  - 提交：调用后端脚本（需提供工具，如 `create_doc_from_template`）
- 发布
  - 字段：`doc_path`、`version`、`notes`
  - 提交：`publish_decision`（或新增 `publish_doc` 工具）

## 后端业务映射
- `read_context` 优先 SQLite 片段，缺失回退磁盘
- 历史通过 `events` 过滤 `resource=doc_path`

## 可测试性与验收
- 大文档分页渲染不卡顿
- 版本差异文本与渲染一致
- 模板创建后可在文件树与历史中看到记录

## 开发清单
- 组件：目录树、Markdown 渲染器、Diff 视图、历史时间线
- 路由：`/docs`、`/docs/:path*`

## 安全与约束
- 仅仓库内可读；对二进制文件禁用渲染改为下载
