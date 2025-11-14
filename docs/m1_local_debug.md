# M1 本地调试说明

此文档用于指导 Codex 与 Trea 在本地验证“最小可用 MCP 服务”（M1）目标：工具 + 资源 + 提示模板可用，并能与 `run_with_event.py` 流程配合。

## 1. 环境准备

1. **统一编码**（所有终端均需设置，避免 Windows 控制台输出 ✅ 时触发 `UnicodeEncodeError`）  
   - PowerShell：`$env:PYTHONIOENCODING = 'utf-8'`  
   - Git Bash / WSL：`export PYTHONIOENCODING=utf-8`  
   - Codex CLI：在 `~/.codexrc` 中设置或在命令前注入环境变量
2. **启动服务（推荐配置）**  
   ```powershell
   $env:FASTMCP_HOST = "127.0.0.1"
   $env:FASTMCP_PORT = "8000"
   $env:FASTMCP_STREAMABLE_HTTP_PATH = "/mcp"
   python simple_mcp_server.py  # transport=streamable-http, mount_path=/mcp
   ```
   保持与 `simple_mcp_server.py` 默认设置一致，可避免 host/port/path 不匹配导致的握手失败。  
   HTTP 客户端必须：
   - 请求头包含 `Accept: application/json, text/event-stream`
   - 先调用 `initialize` 获取 `mcp-session-id`，后续请求携带 `mcp-session-id` 与 `mcp-protocol-version`  
   推荐使用官方 MCP Inspector 或 `python -m mcp.cli dev simple_mcp_server.py` 进行工具/资源调用，避免手写 HTTP 时缺失会话参数。

## 1.1 服务栈与启动

- MCP 服务
  - 端点: `http://127.0.0.1:8000/mcp`
  - 启动: `python simple_mcp_server.py`
  - 说明: 首次 `GET /mcp` 必带 `Accept: text/event-stream` 打开事件流；随后 `initialize` → 正常调用。

- 后端 REST API 服务
  - 基地址: `http://127.0.0.1:5173`
  - 启动: `python -m uvicorn view.backend.app:app --host 127.0.0.1 --port 5173`
  - 主要端点: `/healthz`、`/readyz`、`/metrics`、`/peers`、`/events/recent`、`/audit-log`

- 前端 Web 服务
  - 地址: `http://localhost:8080/`
  - 启动: `python -m http.server 8080 -d view`
  - 配置: `view/app-config.json`
    - 使用真实后端: `{"apiMode":"real","realApiBase":"http://127.0.0.1:5173"}`
    - 使用模拟数据: `{"apiMode":"mock"}`（从 `view/mock/*.json` 加载）

> 常见提示：
> - 访问 MCP 根路径 `http://127.0.0.1:8000/` 返回 404 属正常（非网页）。
> - 未带 `Accept: text/event-stream` 请求 `/mcp` 会报 `Not Acceptable`。
> - `GET /healthz` 属 REST API；MCP 服务以资源形式提供 `mcoder://healthz`、`mcoder://readyz`（也保留 `codex://...`）。

## 2. 工具

| 名称 | 说明 | 关键参数（默认） | 返回字段 | 示例 |
| --- | --- | --- | --- | --- |
| `list_files` | 枚举仓库内文件（支持通配符 / 递归 / 隐藏控制），默认忽略 `.` 前缀文件（不影响 NTFS 隐藏属性）。 | `directory="."`, `pattern="*"`, `max_items=50`, `recursive=False`, `include_hidden=False` | `event_id`, `directory`, `pattern`, `recursive`, `count`, `files[{path,size,modified}]` | `python -c "import requests, json; ... 'params':{'name':'list_files','arguments':{'directory':'docs','pattern':'*.md','recursive':True}}"` |
| `read_context` | 读取并裁剪文件内容，生成上下文片段；截断时返回 `truncated=True`。 | `path`, `max_chars=20000` | `event_id`, `path`, `encoding`, `truncated`, `content`, `line_count` | `python -c "import requests, json; ... 'params':{'name':'read_context','arguments':{'path':'session_summary.md','max_chars':4000}}` |

> 两个工具都会返回由 `ensure_event_id` 注入的 `event_id`，方便与 `state/*.jsonl` 关联。

## 3. 资源

| URI | 描述 | MIME | 返回行为 |
| --- | --- | --- | --- |
| `codex://session-summary` | `session_summary.md` 完整内容，供 LLM 快速加载背景 | `text/markdown` | 若文件缺失，返回文本 “session_summary.md 尚未创建。” |
| `codex://channel-report` | 最新 `state/channel_report.json`，用于确认 M2 一致性结果 | `application/json` | 若文件缺失，返回 `{"error": "state/channel_report.json 未生成"}` |

> 兼容别名：同资源也以 `mcoder://...` 命名提供（例如 `mcoder://session-summary`、`mcoder://channel-report`），用于去品牌化命名空间。

使用 MCP Inspector / Dev CLI 执行 `resources/list` 与 `resources/read` 即可；若走 HTTP，需携带 Accept 头并遵循会话规则。

## 4. 提示模板

- **名称**：`sync-recorder`
- **作用**：根据 `latest_event_id` / `focus_area` / `blockers` 生成两段式（状态 + 建议）总结，可直接写回 `session_summary.md`。
- **示例**：
  ```python
  python -c "import requests, json; url='http://127.0.0.1:8000/mcp'; headers={...}; payload={'jsonrpc':'2.0','id':3,'method':'prompts/get','params':{'name':'sync-recorder','arguments':{'latest_event_id':'codex-20251112-0014-02','focus_area':'M2异常验证','blockers':'PowerShell emoji 输出'}}}; resp=requests.post(url, headers=headers, json=payload); print(resp.text)"
  ```

## 5. 推荐调试流程

1. **采集文件快照**  
   ```bash
   python scripts/run_with_event.py --id-prefix codex --files codex_input.txt trea_feedback.md --mirror-to-mcp --capture-timing both
   ```
2. **调用工具/资源**  
   - `list_files` 确认文件是否存在（必要时 `include_hidden=True`）  
   - `read_context` 取最新内容；若 `truncated=True`，再以外部方式查看全文  
   - `resources/read` 直接加载 `codex://session-summary` / `codex://channel-report`
3. **生成总结**  
   - 调用 `sync-recorder` 得到统一格式摘要，复制到 `session_summary.md` 或 `trea_feedback.md`
4. **一致性检查**  
   ```bash
   python scripts/channel_consistency_check.py --report-json state/channel_report.json
   # 或 WSL:
   # export PYTHONIOENCODING=utf-8 && ci/run_m2_consistency_checks.sh
   ```
5. **记录测试**  
   - 在 `session_summary.md` 追加“测试批次”条目，注明事件 ID、命令、CI 结果、`state/channel_report.json` 路径以及备注

> 若在 Git Bash / WSL 执行 `ci/run_m2_consistency_checks.sh`，确保在 shell 中设置 `PYTHONIOENCODING=utf-8`，避免 emoji 输出导致脚本失败。
