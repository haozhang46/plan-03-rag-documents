# AgentScope Java 2.0 替换 Backend — Design Spec

**Status:** Draft — pending user review  
**Date:** 2026-07-16  
**Scope:** 决策级设计（能力对照 + 目标架构草图）；本阶段不写代码、不改 `fe/`。

## 1. Purpose & Scope

### 1.1 Purpose

评估并用设计文档锁定：以 **AgentScope Java 2.0**（`HarnessAgent`）**替换** 当前 Python / LangGraph / FastAPI 后端，回答：

1. 现有 BE 能力在 AS Java 2.0 上：覆盖 / 部分 / 缺口？
2. 规划缺口里，哪些由框架「白捡」、哪些仍要自建？
3. Java BE 的目标轮廓与模块边界（替换边界）是什么？

### 1.2 Locked decisions

| Item | Choice |
|------|--------|
| Direction | BE **replacement**（非长期双栈并存） |
| Framework | AgentScope **Java 2.0**（`HarnessAgent` 为主） |
| API contract | **框架优先**：原生 `streamEvents()` / ContentBlock；旧 `POST /v1/chat` SSE **不保证兼容**；`fe/` 随后改造 |
| Deliverable shape | 能力对照矩阵 + 目标架构草图 |
| Langflow | **v1 砍掉**：不迁移导入 / 动态图 / Flow Designer 后端；日后若要可视化，另开 Harness 配置器，不兼容 Langflow JSON |
| Logging | **保留 ELK**（Filebeat → ES → Kibana）；应用侧改为 JSON 结构化日志 |
| LLM observability | **ELK + Langfuse 双轨**（互不替代） |

### 1.3 Non-goals (this spec)

- 迁移排期、双跑切流、数据迁移脚本
- 保持现有 SSE 字段兼容
- 前端 / Electron 改版细节
- AgentScope Python 路线评估
- 用 ELK「替换」Langfuse

---

## 2. Capability matrix — delivered (current `backend/`)

Legend: **覆盖** = 框架原生或少量胶水；**部分** = 有底座，需自建适配/业务层；**缺口** = 须自建或改产品形态。

| 能力域 | 现有 BE | AgentScope Java 2.0 | 结论 |
|--------|---------|---------------------|------|
| Agent 核心循环 | LangGraph 节点图 + ReAct/Supervisor | `ReActAgent` + `HarnessAgent`（Middleware/Toolkit） | **覆盖**（心智从「图编排」→「Harness 编排」） |
| 多 flow / 拓扑 | `flow_id` 注册 8+ 内置图 + Langflow 动态图 | 无 flow registry 一等公民；用多 Agent / Plan Mode / 不同 Harness 配置表达 | **部分**（自建 AgentProfile 注册层） |
| 会话持久化 | LangGraph Checkpoint（Postgres/Memory） | `AgentStateStore`（Redis/文件/…）按 `(userId, sessionId)` | **覆盖** |
| 流式可观测 | 自研 SSE（message/thinking/tool/node/clarification） | `streamEvents()` + typed `AgentEvent` | **覆盖**（契约重做） |
| HITL 澄清 | `ask_question` + `interrupt` + resume API | 三态权限 allow/approve/deny + 外部执行暂停/恢复 | **部分**（映射到问卷式澄清 UX） |
| Tools / MCP | LangChain tools + 自定义 | 注解工具 + MCP + workspace allowlist | **覆盖** |
| Skills | L1 registry + L2 SKILL.md + L3 refs + zip import | Workspace 四层 Skill + curation | **部分**（导入/租户过滤自建） |
| RAG | RAGFlow 代理 + 租户 dataset 授权 | 无内置 RAGFlow | **缺口**（工具/自建集成） |
| LLM 多厂商 | OpenAI/Anthropic/DeepSeek factory | ModelRegistry（含 failover） | **覆盖**（DeepSeek thinking 事件映射需验证） |
| 代码执行 / 沙箱 | 受限 subprocess | Workspace + Docker/E2B + 快照 | **覆盖**（升级） |
| 多 Agent / 并行 | planner/Send/parallel/reviewer | `agent_spawn` / `agent_send` | **部分**（拓扑需重设计） |
| 认证 / sessions / Admin | JWT、CRUD、限流、审计写 | 框架不管 HTTP 产品面 | **缺口**（Spring 自建） |
| Langfuse | 已接 trace/span | Middleware 可挂 | **部分**（重接） |
| Langflow 导入 | 动态编译进内存 registry | 无对应 | **缺口** → **v1 不做**（砍） |
| 联网 / Finance / Desktop tools | 各 flow 专用节点 | Toolkit 重挂 | **部分** |
| 主机/容器日志 | Python logging → 文件；Filebeat → ELK | Logback JSON → 同管道 | **覆盖**（换应用形态，保留管道） |

### 2.1 Highlights

1. **运行时、状态、流式、模型、沙箱** — 替换动机强，AS Java 2.0 更生产向。
2. **产品壳**（JWT、sessions、admin、RAGFlow、Agent 目录）— 与换框架正交，仍要自建。
3. **最大语义鸿沟** — LangGraph 显式多图 ↔ Harness 单 Agent + 子 Agent/Plan；`flow_id` 需重建模为 AgentProfile。
4. **澄清 HITL** — 保留产品语义，机制改为权限/暂停恢复，不假设 API 1:1。

---

## 3. Capability matrix — planned gaps

| 规划缺口 | AS Java 2.0 | 结论 |
|----------|-------------|------|
| 无状态水平扩展 + 跨副本会话恢复 | `AgentStateStore` + 沙箱快照 | **白捡** |
| 多租户隔离（session/agent/org） | RuntimeContext / 隔离维度 | **部分白捡**（HTTP/JWT/RLS 仍自建） |
| Redis 分布式限流 | 无产品限流 | **仍自建** |
| Docker/seccomp 代码沙箱 | Workspace Docker/E2B | **白捡** |
| 工具权限三态 + HITL | allow/approve/deny | **白捡**（问卷 UX 仍自建） |
| 长跑上下文压缩 / 工具结果落盘 | Harness context engineering | **白捡** |
| 子 Agent 编排 / 后台任务 | `agent_spawn` / `agent_send` | **部分白捡**（Plan 06 按 Harness 重建模） |
| Map-Reduce 长文档子图 | 无现成产品节点 | **仍自建** |
| 本地 pgvector / documents / client embed | 无 | **不重回 Plan 03**；继续 RAGFlow |
| Ollama 本地模型 | ModelRegistry 含 Ollama | **白捡**（模型层） |
| 技能市场产品面 | Skill 层有、市场无 | **产品面仍自建** |
| 审计查询 API / Prompt 缓存 / 语义 Skill 路由 | 无 | **仍自建** |
| Langflow 动态 flow 持久化 | 无 | **砍**（与 Harness 冲突大） |
| Per-request 模型切换 | ModelRegistry 易支持 | **低成本自建** |
| 澄清多 pending / 独立 DB store | 可扩展、无现成问卷 store | **仍自建**（V2） |
| K8s/Helm 运维闭环 | 框架友好，非交付物 | **仍自建** |
| Langfuse Prompt 版本 / 成本看板 | Middleware 可接，看板靠 Langfuse | **双轨保留** |

### 3.1 Highlights

1. **替换收益**集中在企业运行时：分布式会话、沙箱、权限 HITL、长跑上下文、模型 failover。
2. **框架消灭不了的**：RAGFlow、JWT/sessions/admin、限流审计、Agent 目录。
3. **主动放弃**：Langflow 动态图、本地 pgvector 双栈。
4. **Plan 06**：用子 Agent 重建，不 1:1 移植 LangGraph `Send`/`parallel`。

---

## 4. Target architecture

### 4.1 Layers

```text
┌─────────────────────────────────────────┐
│  fe/（后续改造）                          │
│  消费 AgentEvent 流，不再依赖旧 SSE 契约   │
└──────────────────┬──────────────────────┘
                   │ HTTP + 原生事件流
┌──────────────────▼──────────────────────┐
│  agent-api（Spring Boot）                 │
│  认证 JWT · sessions · skills admin      │
│  AgentProfile 注册表 · RAGFlow 代理       │
│  限流 · 审计写 · JSON 日志                │
└──────────────────┬──────────────────────┘
                   │
┌──────────────────▼──────────────────────┐
│  agent-runtime（AgentScope Java 2.0）     │
│  HarnessAgent · ModelRegistry            │
│  AgentStateStore · Workspace/Sandbox     │
│  Permission/HITL · Skills · Tools/MCP    │
│  Middleware → Langfuse + 结构化日志       │
└─────────────────────────────────────────┘
         │                    │
    Redis/PG state      RAGFlow / MCP / 沙箱
         │
    Filebeat → Elasticsearch → Kibana（ELK 保留）
```

- **编排真相**在 `HarnessAgent`，不在自定义图引擎。
- **产品壳**仍是 Spring 代码，与现 BE 职责对应。

### 4.2 Module mapping

| 现有 | Java 目标 |
|------|-----------|
| `flows/registry` + graph builders | **AgentProfile 注册表**：每 profile = Harness 配置（模型、skills、tools、子 Agent、权限）；`flow_id` → `agent_id`（选哪套 Harness，不是选哪张图） |
| Checkpoint | `AgentStateStore`（生产 Redis；dev 文件/内存） |
| SSE chat 路由 | `streamEvents()` → 新 HTTP 流式 API（具体字段在 implementation plan 定） |
| `ask_question` interrupt | Permission **approve** + 问卷 payload 约定 |
| Skill registry / zip | Workspace skills + 自建导入/租户过滤 API |
| RAG 节点 | **RAG 工具**（调 RAGFlow）挂 Toolkit |
| `run_python` | Docker/E2B Workspace |
| Langfuse | Middleware 重接（业务 trace） |
| Python logging + Filebeat | Logback **JSON** 行日志 + 现有 Filebeat/ELK |
| Langflow / DynamicFlowRegistry | **删除**，不迁移 |

### 4.3 Observability (ELK + Langfuse)

| Track | Role | v1 requirement |
|-------|------|----------------|
| **ELK** | 运维排障、审计检索、HITL 关键决策（approve/deny） | JSON 结构化日志；字段含 `timestamp`、`level`、`logger`、`message`、`traceId`、`userId`、`sessionId`、`agent_id`；Filebeat 接入 Java 服务，对齐 `project: agentflowcontainer` |
| **Langfuse** | Agent/LLM 业务 trace（generation 树、耗时、token/成本） | Middleware 重接；与现 Python 侧职责对等 |

Rules:

- **ELK 不替代 Langfuse**；也不把全量 `AgentEvent` 灌进 ES（噪声/成本）；只记边界、错误、关键生命周期与 HITL 决策（问卷正文可脱敏）。
- UI 事件流与运维日志是两条通道。

### 4.4 Java v1 must / defer / out

**Must (minimal replaceable chat loop)**

1. Spring API：auth + session + 原生事件流 dial  
2. 至少 1–2 个 AgentProfile（如 `general-react`、`knowledge-rag`）  
3. StateStore + ModelRegistry  
4. RAGFlow 工具 + dataset 授权  
5. Skills 加载（L1/L2；L3 可简化）  
6. HITL：敏感工具 approve + 澄清问卷最小闭环  
7. ELK：JSON 日志 + Filebeat 接入  
8. Langfuse：Middleware 基础 trace  

**Defer**

- parallel/reviewer/finance/desktop 全量 profile  
- 多 pending 澄清、审计查询 API、语义 Skill 路由、Prompt 缓存  
- Harness 可视化配置器（Langflow 替代品）  
- 完整 K8s/Helm 闭环  

**Out of v1**

- Langflow JSON 兼容、内存动态图  
- 本地 pgvector documents 栈  
- 旧 SSE 契约兼容  
- 用 ELK 重建 LLM trace UI  

### 4.5 Request data flow

1. 客户端带 JWT + `agent_id` + `sessionId` 发消息。  
2. API 解析 AgentProfile → 取/建 `HarnessAgent`。  
3. `RuntimeContext(userId, sessionId)` 调用 `streamEvents()`。  
4. 事件透出；遇 approve/澄清则暂停，客户端回写后 resume。  
5. StateStore 持久化；工具调 RAGFlow / MCP / 沙箱。  
6. 关键日志进 ELK；业务 span 进 Langfuse。  

### 4.6 Risks

- **拓扑语义迁移**：Supervisor/parallel 不能机械翻译，需按 profile 重做。  
- **前端大改**：框架优先 ⇒ `fe/` 事件解析层重写（后续 plan）。  
- **团队栈**：Python → Java 是主成本，与能力「白捡」无关，决策时单独记账。  

---

## 5. Error handling, testing, success criteria

### 5.1 Error handling

| Scenario | Behavior |
|----------|----------|
| Primary model failure | ModelRegistry failover/retry；耗尽则事件流错误结束 + ELK ERROR + Langfuse span 失败 |
| Tool / RAGFlow failure | 结果回灌 Agent；可配置重试；用户可见失败进事件流，细节进 ELK |
| Permission deny | 不执行工具；事件通知 + ELK 审计 |
| Approve timeout | 会话可恢复；超时策略可配置（取消 vs 保持 pending） |
| StateStore down | 快失败；健康检查暴露 |
| Sandbox failure | 工具错误回灌；不拖垮 API 进程 |

### 5.2 Testing (design-level)

- **Unit**: AgentProfile 解析、权限规则、RAG 工具授权、日志 MDC 字段  
- **Integration**: Harness + 内存/文件 StateStore 一轮；HITL approve 暂停/恢复  
- **Contract**: `streamEvents` → HTTP 流事件白名单快照（供 `fe/` 对齐）  
- **Observability smoke**: 一轮后 Kibana 按 `sessionId` 可查；Langfuse 有对应 trace  

### 5.3 Success criteria (for this spec)

1. 对照结论被接受：运行时用 AS Java 2.0 **覆盖**；产品壳/RAGFlow **自建**；Langflow **砍掉**。  
2. 架构边界清晰：`agent-api` vs `agent-runtime`；`flow_id` → `AgentProfile`。  
3. 可观测定案：ELK 保留 JSON 接入；Langfuse Middleware 重接；职责不混。  
4. v1 必做/延后/不做列表可直接输入 implementation plan。  

---

## 6. Decision summary

- Replace Python LangGraph BE with **AgentScope Java 2.0**.  
- API is **framework-native**; old SSE is not a compatibility target.  
- **Langflow: cut** in v1.  
- **ELK kept** for ops/audit; **Langfuse kept** for agent traces (dual track).  
- Next step after spec approval: **writing-plans** for implementation (no code in this brainstorm phase).  
