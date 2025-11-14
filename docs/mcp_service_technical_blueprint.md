# MCP服务技术方案文档

## 1. 项目概述

### 1.1 背景
随着AI开发工具的广泛应用，Codex和Trea作为重要的开发辅助工具需要一个高效的MCP（Model Context Protocol）服务来实现上下文管理、工具调用和资源共享功能。本文档提供了基于FastMCP框架实现MCP服务的完整技术方案。

### 1.2 目标
- 构建一个高性能、稳定的MCP服务
- 实现Codex和Trea的无缝集成
- 提供丰富的工具和资源管理功能
- 确保服务的可扩展性和安全性
- 提供清晰的API和使用文档

### 1.3 术语定义
- **MCP**: Model Context Protocol，模型上下文协议，用于为LLM提供上下文和工具的标准方式
- **FastMCP**: 一个用于构建MCP服务器和客户端的Python框架
- **Codex**: AI代码辅助工具
- **Trea**: 开发环境和工作流管理工具
- **工具(Tool)**: MCP服务中可被调用的功能模块
- **资源(Resource)**: MCP服务中可被访问的数据或配置
- **提示(Prompt)**: MCP服务中预定义的文本模板

## 2. 技术选型

### 2.1 核心框架
- **FastMCP**: 作为MCP服务的核心实现框架，提供了完整的MCP协议支持和丰富的扩展功能
- **Python 3.10+**: 作为开发语言，确保兼容性和性能

### 2.2 依赖组件
- **uvicorn**: ASGI服务器，用于处理HTTP和WebSocket请求
- **Pydantic v2**: 用于数据验证和序列化
- **httpx**: 用于HTTP客户端通信
- **websockets**: 用于WebSocket通信
- **python-dotenv**: 用于环境变量管理

### 2.3 部署选项
- **Docker**: 容器化部署，确保环境一致性
- **Kubernetes**: 容器编排，支持自动扩缩容
- **Systemd**: 系统服务管理，用于单机部署

## 3. 系统架构

### 3.1 整体架构图

```
┌─────────────┐      ┌─────────────┐      ┌─────────────┐
│             │      │             │      │             │
│    Codex    │◄────►│   MCP服务   │◄────►│    Trea     │
│             │      │   (FastMCP) │      │             │
└─────────────┘      └─────────────┘      └─────────────┘
                            ▲
                            │
                            ▼
                    ┌─────────────┐
                    │             │
                    │  工具和资源  │
                    │    管理器    │
                    │             │
                    └─────────────┘
                            ▲
                            │
                            ▼
                    ┌─────────────┐
                    │             │
                    │  配置和存储  │
                    │             │
                    └─────────────┘
```

### 3.2 组件说明

#### 3.2.1 MCP服务核心
- **服务器实例**: 基于FastMCP创建的MCP服务器实例
- **路由管理**: 处理HTTP和WebSocket请求的路由系统
- **协议处理**: 实现MCP协议的编码和解码
- **生命周期管理**: 管理服务器的启动、运行和关闭

#### 3.2.2 工具和资源管理器
- **工具注册**: 注册和管理可用的工具函数
- **资源管理**: 管理静态资源和动态资源
- **提示管理**: 管理预定义的提示模板
- **访问控制**: 控制工具和资源的访问权限

#### 3.2.3 集成模块
- **Codex适配器**: 处理与Codex的通信和数据转换
- **Trea适配器**: 处理与Trea的通信和数据转换
- **事件总线**: 处理组件间的事件传递

#### 3.2.4 配置和存储
- **配置管理**: 管理服务配置和环境变量
- **状态存储**: 存储服务状态和会话信息
- **日志系统**: 记录服务运行日志和错误信息

## 4. 功能设计

### 4.1 核心功能

#### 4.1.1 工具管理
- **工具注册**: 支持通过装饰器和配置文件注册工具
- **工具发现**: 自动发现和加载可用工具
- **工具调用**: 安全地执行工具并返回结果
- **参数验证**: 自动验证工具参数的类型和范围

#### 4.1.2 资源管理
- **静态资源**: 提供固定内容的资源访问
- **动态资源**: 基于请求参数生成资源内容
- **资源模板**: 支持使用模板语法生成资源
- **资源缓存**: 缓存频繁访问的资源以提高性能

#### 4.1.3 提示管理
- **提示注册**: 支持注册和管理提示模板
- **变量替换**: 支持在提示中使用变量占位符
- **提示组合**: 支持组合多个提示以生成复杂内容

### 4.2 集成功能

#### 4.2.1 Codex集成
- **代码分析**: 解析和分析代码文件
- **代码生成**: 根据需求生成代码片段
- **代码补全**: 提供智能代码补全建议
- **错误检测**: 检测代码中的潜在错误

#### 4.2.2 Trea集成
- **工作流管理**: 管理开发工作流程
- **环境同步**: 同步开发环境配置
- **任务跟踪**: 跟踪和管理开发任务
- **协作功能**: 支持多人协作开发

### 4.3 高级功能

#### 4.3.1 安全机制
- **认证授权**: 支持多种认证方式（API Key、OAuth等）
- **访问控制**: 细粒度的权限控制和角色管理
- **请求限流**: 防止滥用和保护服务稳定性
- **数据加密**: 敏感数据的加密存储和传输

#### 4.3.2 监控和运维
- **健康检查**: 定期检查服务健康状态
- **性能监控**: 监控服务性能指标和资源使用
- **日志管理**: 集中管理和分析服务日志
- **告警机制**: 异常情况的自动告警

#### 4.3.3 可扩展性
- **插件系统**: 支持通过插件扩展功能
- **集群支持**: 支持部署为集群以提高可用性
- **负载均衡**: 支持多实例负载均衡
- **热更新**: 支持配置和部分功能的热更新

### 4.4 多通道一致性策略
- **事件ID规范**: 由 `mcp_research/event_context.py` 中的 `EventIDAllocator` 统一生成 `prefix-<YYYYMMDD>-<seq>` 样式ID；推荐采用语义化前缀（Codex→`codex-`、Trea→`trea-`）以避免冲突。`event_scope()` 会自动注入上下文，`capture_file_bridge_event.py --mirror-to-mcp` 则在文件桥/MCP双通道写入相同ID与payload。
- **内容哈希**: 所有事件负载以 `json.dumps(..., sort_keys=True)` 规范化后计算SHA-256，存入 `content_hash` 字段，用于检测内容漂移。
- **事件资源/工具**: FastMCP服务器暴露 `codex://events/latest` 资源和 `get_event_history` 工具，分别提供最新事件快照与历史拉取能力，便于Codex/Trea或CI脚本拉取校验数据。
- **一致性脚本**: `scripts/channel_consistency_check.py` 读取 `state/file_bridge_events.jsonl` 与 `state/mcp_events.jsonl`，比对缺失事件与哈希差异并返回可用于CI的退出码，并支持 `--report-json` 与 `--allow-*` 参数输出差异细节/配置豁免策略。
- **文件桥采集**: `scripts/capture_file_bridge_event.py` 负责将关键文件转为标准事件记录，默认自动调用EventIDAllocator，并可使用 `--mirror-to-mcp` 保证双通道同步。
- **事件执行器**: `scripts/run_with_event.py` 为任意命令/脚本分配事件ID（支持 `--id-prefix codex|trea`），自动导出 `CODEX_EVENT_ID` 环境变量，并可在命令执行前/后触发文件采集，便于真实Codex↔Trea流程复用一致性链路。

示例：

```bash
python scripts/capture_file_bridge_event.py \
  --mirror-to-mcp \
  --id-prefix shared \
  /home/user/codex_input.txt /home/user/trea_feedback.md

# 或包裹一次实际操作
python scripts/run_with_event.py \
  --id-prefix codex \
  --files /home/user/codex_input.txt \
  --mirror-to-mcp \
  --capture-timing after \
  -- bash -lc "vim /home/user/codex_input.txt"

更多示例参考 `docs/event_workflow_examples.md`。
```
- **文件桥采集**: `scripts/capture_file_bridge_event.py` 负责生成 `state/file_bridge_events.jsonl`，将 Codex↔Trea 文件渠道的关键文件（如 `codex_input.txt`、`trea_feedback.md`）转为标准事件记录；脚本支持 `--event-id` 覆盖共享ID，以及 `--mirror-to-mcp` 同步写入 `state/mcp_events.jsonl`，确保双通道共享同一payload/哈希。

## 5. 数据模型

### 5.1 工具数据模型

```python
class Tool:
    name: str  # 工具名称
    description: str  # 工具描述
    parameters: dict  # 参数定义
    returns: Any  # 返回值类型
    tags: List[str]  # 标签列表
    auth_required: bool  # 是否需要认证
```

### 5.2 资源数据模型

```python
class Resource:
    uri: str  # 资源URI
    content: Any  # 资源内容
    content_type: str  # 内容类型
    expires_at: Optional[datetime]  # 过期时间
    metadata: dict  # 元数据
```

### 5.3 提示数据模型

```python
class Prompt:
    name: str  # 提示名称
    content: str  # 提示内容
    variables: List[str]  # 变量列表
    description: str  # 提示描述
    examples: List[dict]  # 示例列表
```

### 5.4 会话数据模型

```python
class Session:
    session_id: str  # 会话ID
    created_at: datetime  # 创建时间
    updated_at: datetime  # 更新时间
    client_info: dict  # 客户端信息
    context: dict  # 会话上下文
    history: List[dict]  # 交互历史
```

## 6. API设计

### 6.1 REST API

#### 6.1.1 工具相关API
- **GET /tools**: 获取所有可用工具
- **GET /tools/{tool_name}**: 获取指定工具的详细信息
- **POST /tools/call**: 调用指定工具

#### 6.1.2 资源相关API
- **GET /resources**: 获取所有可用资源
- **GET /resources/{resource_uri}**: 获取指定资源

#### 6.1.3 提示相关API
- **GET /prompts**: 获取所有可用提示
- **GET /prompts/{prompt_name}**: 获取指定提示
- **POST /prompts/render**: 渲染提示内容

#### 6.1.4 状态相关API
- **GET /status**: 获取服务状态
- **GET /health**: 健康检查

### 6.2 WebSocket API

#### 6.2.1 连接端点
- **WS /ws**: WebSocket连接端点

#### 6.2.2 消息类型
- **tool_call**: 调用工具
- **resource_get**: 获取资源
- **prompt_get**: 获取提示
- **event**: 事件通知

## 7. 实现计划

### 7.1 阶段一：基础架构搭建（1-2天）
- 环境配置和依赖安装
- 基础MCP服务实现
- 核心组件设计和实现
- 简单工具和资源示例

### 7.2 阶段二：核心功能实现（2-3天）
- 工具管理系统完善
- 资源管理系统完善
- 提示管理系统实现
- 基本的集成接口
- 引入事件ID/哈希记录与 `get_event_history` 接口，为后续一致性校验铺路
- 完成 `EventIDAllocator` 与 `event_scope`，确保所有工具/资源调用都能注入统一事件ID

### 7.3 阶段三：集成功能开发（3-4天）
- Codex适配器开发
- Trea适配器开发
- 集成测试和问题修复
- 接口文档编写
- 接入 `scripts/channel_consistency_check.py`/`ci/run_m2_consistency_checks.sh`，在CI/M2阶段自动比对MCP与文件桥事件，并配置 `ALLOW_*` 豁免策略+JSON报告产出

### 7.4 阶段四：高级功能和优化（2-3天）
- 安全机制实现
- 监控和运维功能
- 性能优化和测试
- 部署文档和示例

## 8. 部署方案

### 8.1 本地开发环境
```bash
# 安装依赖
pip install fastmcp

# 运行服务
python mcp_server.py
```

### 8.2 Docker部署
```dockerfile
FROM python:3.10-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

CMD ["python", "mcp_server.py"]
```

### 8.3 Kubernetes部署
```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: mcp-service
spec:
  replicas: 3
  selector:
    matchLabels:
      app: mcp-service
  template:
    metadata:
      labels:
        app: mcp-service
    spec:
      containers:
      - name: mcp-service
        image: mcp-service:latest
        ports:
        - containerPort: 8000
        resources:
          limits:
            memory: "512Mi"
            cpu: "500m"
---
apiVersion: v1
kind: Service
metadata:
  name: mcp-service
spec:
  selector:
    app: mcp-service
  ports:
  - port: 80
    targetPort: 8000
  type: LoadBalancer
```

## 9. 测试计划

### 9.1 单元测试
- 测试工具注册和调用功能
- 测试资源管理功能
- 测试提示管理功能
- 测试核心组件的基本功能

### 9.2 集成测试
- 测试Codex与MCP服务的集成
- 测试Trea与MCP服务的集成
- 测试端到端的功能流程
- 测试错误处理和异常情况
- 将 `scripts/channel_consistency_check.py` 纳入测试套件，验证双通道事件对齐
- 验证 `ALLOW_*` 豁免策略是否按期望降级告警，并生成 `channel_report.json`

### 9.3 性能测试
- 测试服务的响应时间
- 测试并发请求处理能力
- 测试资源使用情况
- 测试长时间运行的稳定性

## 10. 风险评估

### 10.1 技术风险
- FastMCP版本兼容性问题
- Python版本依赖问题
- 性能瓶颈和扩展性挑战

### 10.2 集成风险
- Codex和Trea API变化导致的兼容性问题
- 权限和认证机制的复杂性
- 数据格式和编码问题

### 10.3 缓解措施
- 使用版本固定的依赖
- 实现适配层隔离第三方API
- 建立完善的测试和监控体系
- 保持代码的模块化和可扩展性

## 11. 未来扩展方向

### 11.1 功能扩展
- 支持更多的工具和资源类型
- 实现更复杂的提示工程功能
- 添加用户管理和权限系统
- 支持多租户和隔离环境

### 11.2 性能优化
- 实现更高效的缓存机制
- 支持异步处理和任务队列
- 优化资源使用和负载均衡
- 支持边缘部署和分布式架构

### 11.3 生态建设
- 开发客户端SDK和工具包
- 提供插件开发文档和示例
- 建立社区支持和反馈机制
- 定期更新和维护文档

## 12. 结论

基于FastMCP框架实现MCP服务是一个可行且高效的方案，能够满足Codex和Trea的集成需求。通过合理的架构设计和功能规划，可以构建一个稳定、安全、可扩展的MCP服务，为开发工作提供强大的支持。本技术方案详细描述了实现路径和关键设计，为后续的开发工作提供了清晰的指导。
