# Event Workflow Examples

本文档提供 `scripts/run_with_event.py` 的标准使用案例，帮助Codex与Trea在真实流程中快速复用统一事件ID与双通道日志。

## 1. 基础概念
- **事件ID**: 由 `shared-YYYYMMDD-序号` 或自定义前缀（推荐 `codex-` / `trea-`）组成，用于绑定文件桥与MCP通道的同一操作。
- **镜像写入**: 使用 `--mirror-to-mcp` 将文件快照同时写入 `state/mcp_events.jsonl`，保证一致性检查能看到双端数据。
- **捕获时机**: 通过 `--capture-timing before|after|both` 控制在命令执行的前/后进行文件快照。

## 2. 快照示例（不执行命令）
```bash
# 仅捕获文件快照，生成 codex 前缀事件
python scripts/run_with_event.py \
  --id-prefix codex \
  --files /home/user/codex_input.txt \
  --mirror-to-mcp
```

## 3. 编辑文件前/后自动快照
```bash
python scripts/run_with_event.py \
  --id-prefix codex \
  --files /home/user/codex_input.txt /home/user/trea_feedback.md \
  --mirror-to-mcp \
  --capture-timing both \
  -- bash -lc "vim /home/user/codex_input.txt"
```
> 说明：脚本会在命令前后各捕获一次，确保diff可追踪；`--mirror-to-mcp` 必须开启。

## 4. 指定现有事件ID
```bash
python scripts/run_with_event.py \
  --event-id trea-20251112-0042 \
  --files /home/user/trea_feedback.md \
  --mirror-to-mcp \
  --capture-timing after \
  -- bash -lc "python deliver_update.py"
```

## 5. 仅执行命令（由MCP记录事件）
```bash
python scripts/run_with_event.py \
  --id-prefix codex \
  -- bash -lc "make test"
```
> 此模式依赖MCP服务中的 `log_event()` 自动读取 `CODEX_EVENT_ID`。

## 6. 常用参数参考
| 参数 | 说明 |
| --- | --- |
| `--id-prefix` | 推荐：Codex侧 `codex`、Trea侧 `trea`，避免ID冲突。|
| `--mirror-to-mcp` | **必须**在需要一致性检查时开启。|
| `--capture-timing` | `before`/`after`/`both`，默认 `after`。|
| `--event-type` | 默认为 `file_snapshot`，可改为 `command_exec` 等标签。|
| `--files` | 需要纳入一致性检查的文件列表。|

## 7. 故障排查
- 若脚本输出 `[event] ERROR`，请查看 `state/` 日志或 `channel_report.json`，必要时重新执行并记录事件ID。
- 如遇 `state/event_id_sequence.json` 冲突，请同步该文件或更换 `--id-prefix`。
