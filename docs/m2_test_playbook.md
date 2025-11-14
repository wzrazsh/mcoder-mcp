# M2 联调测试剧本

本剧本适用于 Codex 与 Trea 在联调期间验证文件桥 ↔ MCP 双通道一致性，覆盖正常流程、异常/边界与性能评估。所有测试均需在 `session_summary.md` 中记录，确保可追溯。

## 0. 前置条件

- 同步 `state/` 目录（至少包含 `event_id_sequence.json`, `file_bridge_events.jsonl`, `mcp_events.jsonl`, `channel_report.json`）。  
- CI / 本地环境变量：`ALLOW_MISSING=none`, `ALLOW_HASH=0`, `ALLOW_EMPTY=0`, `REPORT_JSON=state/channel_report.json`。  
- 脚本版本：`run_with_event.py`, `capture_file_bridge_event.py`, `channel_consistency_check.py`, `ci/run_m2_consistency_checks.sh` 保持最新。  
- 终端统一设置 `PYTHONIOENCODING=utf-8`（PowerShell / WSL / Git Bash / Codex CLI），避免 ✅ 输出造成编码失败。

## 1. 正常流程（标准步骤）

| 步骤 | 命令 | 预期 |
| --- | --- | --- |
| 1 | `python scripts/run_with_event.py --id-prefix codex|trea --files codex_input.txt trea_feedback.md --mirror-to-mcp --capture-timing both` | 控制台打印 `event_id`；`state/file_bridge_events.jsonl` 与 `state/mcp_events.jsonl` 均新增记录 |
| 2 | `python scripts/channel_consistency_check.py --report-json state/channel_report.json`（或 WSL 中 `ci/run_m2_consistency_checks.sh`） | 终端输出 `Channels are consistent ✅`；`state/channel_report.json` 中 `file_bridge_count == mcp_count`、`missing_in_*=[]`、`hash_mismatch=[]` |
| 3 | 记录结果 | 在 `session_summary.md` 追加“测试批次”条目（时间、事件ID、命令、CI结果、`state/channel_report.json` 路径、备注） |

> 若需执行实际编辑，可在 `run_with_event.py ... -- bash -lc "<command>"` 中嵌入编辑命令，但标准流程不要求执行额外命令。

## 2. 验收标准

1. `state/channel_report.json` 中 `file_bridge_count == mcp_count`。  
2. `missing_in_bridge = []`、`missing_in_mcp = []`、`hash_mismatch = []`。  
3. `session_summary.md` 对应条目已记录事件 ID、命令、CI 结果与备注。  
4. 若终端输出 `Channels are consistent ✅`，视为本轮测试通过；否则进入异常流程。

## 3. 异常 / 边界剧本

| 场景 | 操作 | 预期 / 恢复 |
| --- | --- | --- |
| **缺失镜像** | 运行 `run_with_event.py` 时省略 `--mirror-to-mcp` | `channel_consistency_check` 报 `Missing in MCP`；补救：使用 `python scripts/run_with_event.py --event-id <缺失ID> --files ... --mirror-to-mcp` 补写，再次运行检查直至通过。 |
| **事件 ID 冲突** | 显式 `--event-id codex-...` 复用已存在 ID | 目前脚本允许写入；需在 `session_summary.md` 记录原因与命令。后续计划在脚本中加入冲突检测。 |
| **多文件批量** | 指定 >5 个 `--files`（示例：`codex_input.txt trea_feedback.md session_summary.md docs/m1_local_debug.md docs/m2_test_playbook.md docs/event_workflow_examples.md`） | `run_with_event.py` 自动生成 `-01/-0N` 后缀；`channel_report` 仍应一致。 |
| **并发执行** | 在不同终端（或 PowerShell `Start-Job`）同时运行 `run_with_event.py --id-prefix codex` 与 `--id-prefix trea` | `state/event_id_sequence.json` 序列独立，CI 仍通过；若出现冲突，需同步最新 `state/` 后重试。 |
| **重复事件计数** | 某通道多条重复事件 | 使用 `python scripts/sync_mcp_duplicates.py`（示例脚本）在 MCP 端补齐重复条目，再刷新报告。 |

将每次异常操作与恢复步骤记录到 `session_summary.md`，以便后续审计。

## 4. 性能测量

1. `python scripts/benchmark_consistency_check.py --events 1000`：生成大日志并测量 `channel_consistency_check` 耗时。  
2. 记录 `state/channel_report.json` 大小与 `ci/run_m2_consistency_checks.sh` 执行时间。  
3. 若耗时 > 5s 或单个 JSONL > 10MB，触发日志轮转策略（见下一节）。

## 5. 日志轮转建议

- 当 `state/mcp_events.jsonl` 或 `state/file_bridge_events.jsonl` > 5MB 时：  
  1. 备份为 `*_$(date +%Y%m%d_%H%M).jsonl.bak`  
  2. 清空原文件，仅保留最近 200 条事件  
  3. 在 `session_summary.md` 记录轮转时间与备份文件名

## 6. 结果记录模板

```
### 测试批次: YYYY-MM-DD HH:MM
- 事件ID: codex-20251112-0005-01/02
- 操作: python scripts/run_with_event.py --id-prefix codex --files ...
- CI结果: PASS/FAIL（python scripts/channel_consistency_check.py --report-json state/channel_report.json）
- channel_report.json: state/channel_report.json
- 备注: [错误描述 / 恢复步骤 / 豁免理由]
```

> 若需要豁免（临时允许 `ALLOW_MISSING` 等），在备注中说明调整项、原因、计划恢复时间。
