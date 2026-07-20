# Multi-Agent 新闻视频生产系统 — 设计文档

- **日期**：2026-07-20
- **状态**：已确认（待用户审阅）
- **定位**：基于 Harness Engineering 理念的多 Agent 新闻视频生产系统，分阶段演进

---

## 1. 项目概述

### 1.1 目标

构建一个能稳定批量产出新闻视频的 Multi-Agent 系统，覆盖从资讯采集到成片输出的端到端流程。系统以 **Harness Engineering** 理念为指导：可观测、可回退、可插拔、基础设施与业务逻辑分离。

### 1.2 核心决策（已与用户确认）

| 决策项 | 选择 |
|--------|------|
| Agent 框架 | LangGraph（主图 + 子图 + checkpoint） |
| 多模型策略 | 统一抽象接口 + 关键节点显式指定（C 方案） |
| 工作流形态 | 管线为骨架 + 关键节点反思循环 + 创意环节多角色协作（D 方案） |
| 系统规模 | 分阶段演进，先 MVP 再深化（D 方案） |
| MVP 路径 | 链路与架构并行演进（D 方案） |
| 整体架构 | 分层架构 + 子图编排（方案 B） |

### 1.3 生产链路

```
[选题采集] → [内容研报] → [脚本撰写] → [分镜设计] → [素材生成] → [视频合成] → [质量审核] → [成品输出]
```

---

## 2. 整体架构（分层 + 子图编排）

采用三层架构，七个核心模块各归其位：

```
┌─────────────────────────────────────────────┐
│  编排层 (Orchestration Layer)                │
│  - 主 StateGraph（生产流水线）                │
│  - 每个生产环节 = 一个子图(subgraph)          │
│  - 反思循环作为子图内部的边                   │
└──────────────┬──────────────────────────────┘
               │ 依赖（向下调用）
┌──────────────▼──────────────────────────────┐
│  能力层 (Capability Layer)                   │
│  - LLM 抽象 (Provider 统一接口 + 显式 override)│
│  - TTS/图像/视频合成 Provider                │
│  - 各角色 Agent (Editor/Researcher/...)      │
└──────────────┬──────────────────────────────┘
               │ 被横切关注点包裹（中间件）
┌──────────────▼──────────────────────────────┐
│  基础设施层 (Infrastructure Layer)           │
│  - 记忆系统 (向量库 + 状态持久化)             │
│  - 上下文管理 (状态对象 + 压缩策略)           │
│  - 安全防护 (输入校验/内容审核/权限)          │
│  - Skills 管理 (可插拔技能注册)               │
│  - 中间件 (日志/追踪/限流/重试)               │
└─────────────────────────────────────────────┘
```

**设计原则**：
- 每个模块边界清晰、可独立测试
- 编排层只管"流程"，不关心"怎么做"
- 横切关注点通过中间件统一注入，不侵入业务节点
- 分层天然适配分阶段演进（先填上层、再补下层）

### 目录结构

```
make-news/
├── src/make_news/
│   ├── orchestration/      # 编排引擎：主图、子图、checkpoint
│   ├── memory/             # 记忆系统：MemoryStore、三类记忆
│   ├── reflection/         # 反思循环：评审Agent、决策、ReviewResult
│   ├── context/            # 上下文管理：ContextManager、裁剪/预算
│   ├── middleware/         # 中间件：洋葱协议 + 五类实现
│   ├── skills/             # Skills管理：Registry、内置Skill
│   ├── safety/             # 安全防护：SafetyGuard
│   ├── providers/          # 能力层：LLM/TTS/图像/视频 Provider 抽象
│   ├── agents/             # 各角色Agent
│   └── config/             # 配置：模型/阈值/中间件挂载
├── tests/
├── docs/
└── configs/
```

---

## 3. 模块 1：编排引擎（Orchestration Engine）

### 3.1 主图结构

主图是一个线性的 `StateGraph`，每个节点是一个子图，代表一个生产环节：

```
[选题采集] → [内容研报] → [脚本撰写] → [分镜设计] → [素材生成] → [视频合成] → [质量审核] → [成品输出]
```

- **State 对象**：贯穿全流程的共享状态，包含 `news_item`、`research_report`、`script`、`storyboard`、`assets`、`video`、`quality_score` 等字段。每个子图读写自己负责的字段。
- **检查点（Checkpoint）**：用 LangGraph 的 checkpointer（SQLite/Redis 后端）持久化每一步状态，支持中断恢复、回退重跑。

### 3.2 子图内部结构（三段式）

每个生产环节的子图统一遵循三段式模式：

```
[执行节点] → [评审节点(反思)] → [决策节点]
                            ↓ 不达标
                        [修正回流] → [执行节点]
```

- **执行节点**：调用能力层的 Agent/Provider 完成实际工作。
- **评审节点**：反思 Agent 对产出打分，输出分数和改进意见。创意环节可多角色讨论后汇总。
- **决策节点**：基于分数决定 `通过` / `回流修正` / `人工介入`。设置最大重试次数防止死循环。

### 3.3 异步与并发

- 主图用 LangGraph 异步执行（`ainvoke`），素材生成等可并发环节用并行节点。
- 长任务（视频合成）通过 checkpointer 持久化后可释放执行线程，完成后回调续跑。

### 3.4 人机协作入口

- 在决策节点的"人工介入"分支，通过 `interrupt` 机制暂停图执行，等待人工审核/修改后注入状态继续。

---

## 4. 模块 2：记忆系统（Memory System）

### 4.1 三种记忆类型

**1. 短期记忆（Working Memory / 会话级）**
- 存当前任务的中间产物（原始新闻、研报草稿、脚本版本、分镜、素材引用）。
- 挂在 LangGraph State 上，随 checkpoint 持久化。
- 生命周期：单次任务结束即归档。

**2. 长期记忆（Long-term Memory / 跨任务）**
- 素材库：历史生成的图片、音频、视频片段及元数据。
- 知识库：新闻实体、事件脉络、已报道选题（去重和关联）。
- 风格资产：频道调性、片头片尾模板、配色、字幕样式。
- 经验库：脚本结构效果、分镜节奏问题、反思评审结论。
- 存储：向量数据库（ChromaDB 默认，接口抽象可换 Milvus/Pinecone）+ 结构化元数据（SQLite/Postgres）。

**3. 情景记忆（Episodic Memory / 任务档案）**
- 存每次任务的完整轨迹：每步决策、反思分数、人工修改记录、最终成品。
- 以任务 ID 为 key 的结构化档案（checkpoint 快照 + 决策日志）。
- 作用：可追溯、可复盘、可回退。

### 4.2 统一记忆接口

```python
class MemoryStore(ABC):
    def add(self, namespace: str, item: MemoryItem) -> str: ...
    def search(self, namespace: str, query: str, k: int, filter: dict) -> list[MemoryItem]: ...
    def get(self, namespace: str, item_id: str) -> MemoryItem: ...
    def update(self, namespace: str, item_id: str, patches: dict) -> None: ...
```

- `namespace` 区分记忆域：`materials` / `knowledge` / `style` / `episodes` / `experience`。
- 上层 Agent 只调 `search/add`，不关心背后存储。

### 4.3 记忆与编排的接入点

- 选题采集：`search(knowledge)` 判断是否已报道、找关联事件。
- 脚本撰写：`search(experience)` 参考历史脚本结构；`search(style)` 注入调性。
- 素材生成：生成前 `search(materials)` 命中可复用素材则跳过生成。
- 反思循环：评审时 `search(experience)` 用历史案例做对比基准。
- 任务结束：写入 `episodes` 和对应长期记忆域。

### 4.4 MVP 简化

- 短期记忆直接用 State。
- 长期/情景记忆接 ChromaDB + SQLite，先实现 `add`/`search`/`get`，`update` 留空。
- 素材去重和选题去重两个高价值场景先跑通。

---

## 5. 模块 3：反思循环（Reflection Loop）

### 5.1 三种反思形态

**1. 单评审员打分（轻量，确定性强的环节）**
- 素材生成、视频合成等有明确标准的环节，单评审 Agent 按检查清单打分。

**2. 多角色讨论（重量，创意性强的环节）**
- 选题、脚本等无唯一答案的环节，多角色（主编/文案/审核）各自给意见，汇总 Agent 综合修改建议。

**3. 基准对比（数据驱动，依赖记忆系统）**
- 评审时从记忆库 `search(experience)` 拉取同类历史案例对比。

### 5.2 评审标准化输出

```python
class ReviewResult(BaseModel):
    score: float          # 0-10 综合分
    passed: bool          # 是否达到通过线（由决策节点判定，非评审自定）
    dimensions: dict      # 分项分
    issues: list[Issue]   # [{位置, 严重度, 描述, 修改建议}]
    suggestions: str      # 给执行Agent的自然语言修改指引
```

- 评审与决策职责分离：评审只出 `ReviewResult`，决策节点按阈值判去留。
- `suggestions` 直接喂给执行节点作为下一轮约束，形成闭环。

### 5.3 决策节点三条出路

```
                ┌─ score >= 通过线 ──→ 通过，进入下一环节
ReviewResult ───┼─ 回流次数 < 上限 且 可修正 ──→ 回流修正（带 suggestions）
                └─ 回流次数达上限 或 严重问题 ──→ 人工介入（interrupt）
```

- 通过线按环节配置（脚本 7.5，素材 8.0 等），存配置文件。
- 回流上限默认 3 次，用尽转人工介入。
- 严重问题（`severity=critical`，如事实错误、合规风险）直接跳人工。

### 5.4 反思元信息留存

每次反思过程写入记忆系统 `experience` 域：通过案例作基准样本、回流案例记录故障修复模式、人工案例校准阈值。形成正向飞轮。

### 5.5 MVP 简化

- 先实现单评审员打分，覆盖脚本、分镜、素材、成片四个节点。
- 多角色讨论留接口先不实现。
- 基准对比等记忆库有数据后生效，MVP 空跑。
- 决策三出路（含 interrupt）全部实现。

---

## 6. 模块 4：上下文管理（Context Management）

### 6.1 三层上下文

**1. 全局上下文（Task Context）**
- 挂在 State 上的完整状态。体量大，从不整体喂给单 Agent，只作数据源被裁剪引用。

**2. 环节上下文（Step Context）**
- 某环节执行时实际需要的信息（如分镜只需脚本+风格资产+历史分镜）。由管理器按"需求清单"裁剪组装。

**3. 调用上下文（Call Context）**
- 最终塞进单次 LLM 调用的 messages。在环节上下文上叠加记忆检索、反思建议、系统提示。真正关心 token 预算。

### 6.2 ContextManager 四能力

**① 裁剪（Pruning）**
- 每个环节声明 `required_fields`（必需）和 `optional_fields`（可选）。管理器只取必需，可选按预算动态纳入。

**② 压缩（Summarization）**
- 长文本进调用上下文前用轻量模型生成摘要。渐进式摘要（全文→结构化摘要→关键要点）按需取粒度。摘要缓存进记忆系统。

**③ 检索增强（Retrieval）**
- 结合记忆系统按 query 主动检索历史经验/素材注入。上下文不在手里，在库里。

**④ 预算控制（Budgeting）**
- token 预算 = `模型上限 - 预留输出 - 系统提示`。
- 按优先级填充：系统提示 > 必需字段 > 反思建议 > 检索结果 > 可选字段。
- 超预算的低优先级内容丢弃或再压缩，并记日志（可观测）。

### 6.3 与反思循环协同

- 回流修正时 `ReviewResult.suggestions` 作为高优先级内容注入下一轮。
- 多轮回流中，历史评审意见被压缩成"已修正问题清单"，避免上下文被旧意见撑爆。

### 6.4 状态对象字段分层

```python
class ProductionState(TypedDict):
    news_item: NewsItem          # {raw, summary, entities}
    research: ResearchReport     # {full, summary, key_points}
    script: Script               # {draft, final, versions}
    storyboard: Storyboard       # {shots, pace_score}
    assets: AssetManifest        # {images, audios, refs}
    video: VideoArtifact         # {path, duration, quality}
    review: dict[str, ReviewResult]  # 各环节最新评审
    meta: TaskMeta               # {task_id, retry_counts, budget}
```

- 字段内部有 `full`/`summary` 子字段，裁剪时按需取。
- `review` 集中存各环节评审结果。

### 6.5 MVP 简化

- 裁剪 + 预算控制先实现（防爆 token 底线）。
- 压缩用轻量模型简单摘要，不做渐进式多粒度。
- 检索增强先接记忆 `search`，query 用环节固定模板。
- 状态字段分层是裁剪基础，不能省。

---

## 7. 模块 5：中间件（Middleware）

### 7.1 洋葱模型

```
请求 → [日志] → [追踪] → [限流] → [重试] → [缓存] → [业务节点]
                                                       ↓
响应 ← [日志] ← [追踪] ← [限流] ← [重试] ← [缓存] ← [业务节点]
```

业务节点不感知中间件，运维能力靠中间件叠加。

### 7.2 统一中间件协议

```python
class Middleware(ABC):
    async def __call__(
        self,
        ctx: NodeContext,
        call_next: Callable
    ) -> NodeResult:
        # 前置处理
        result = await call_next(ctx)
        # 后置处理
        return result
```

- 节点最终被包成 `Logging(Tracing(RateLimit(Retry(Cache(node)))))`。
- 顺序由配置决定，不同节点挂不同中间件链。

### 7.3 五类核心中间件

**1. 日志（Logging）**：结构化 JSON 日志，带 `task_id`/`node_name`/`step`，错误时附 traceback。
**2. 追踪（Tracing）**：trace_id + span_id 调用链，先写文件/SQLite，后续接 Langfuse/OTel。
**3. 限流（RateLimit）**：按外部 API 配额令牌桶限流，配额耗尽排队或转人工。
**4. 重试（Retry）**：瞬时错误（超时、5xx、429）指数退避重试，区分可/不可重试错误。
**5. 缓存（Cache）**：幂等 LLM 调用和素材生成按输入哈希缓存，命中记日志。

### 7.4 与编排引擎接入

中间件不侵入图结构，包在节点执行器外层：

```
LangGraph 主图
  └─ 节点A (子图)
       └─ 执行器 ── 被中间件链包裹 ──> 实际业务逻辑
```

- 提供 `with_middleware(node, middlewares)` 装饰器。
- 配置驱动：YAML 声明每个节点挂哪些中间件。

### 7.5 MVP 简化

- 五类全实现，每类最简版：日志/追踪写本地、限流单机令牌桶、重试固定指数退避 3 次、缓存本地文件。
- 协议和装饰器机制不能省（可插拔的根）。

---

## 8. 模块 6：Skills 管理（Skills Management）

### 8.1 Skill 边界

| 概念 | 粒度 | 例子 |
|------|------|------|
| Provider | 单一外部调用 | 调 Claude API、调 TTS |
| Agent | 一个角色+提示词 | 主编 Agent |
| **Skill** | 可复用能力片段 | 事实核查、敏感词扫描、片头字幕 |
| Node/子图 | 编排单元 | 脚本撰写子图 |

- Skill 介于工具和 Agent 之间：比 Provider 多业务语义，比 Agent 轻。
- 一个 Agent 可挂多个 Skill；一个子图可调多个 Skill。

### 8.2 Skill 标准化定义

```python
class Skill(BaseModel):
    name: str                    # "fact_check"
    description: str             # 用途说明
    version: str
    inputs: list[ParamSpec]
    outputs: OutputSpec
    prompt_template: str         # 可空（纯工具型）
    tools: list[str]             # 依赖工具/Provider
    examples: list[Example]      # few-shot，可空
    tags: list[str]              # ["审核","脚本"]
```

- `description` + `tags` 让 Agent 运行时按需检索 Skill。

### 8.3 中心化注册与发现

```python
class SkillRegistry:
    def register(self, skill: Skill) -> None: ...
    def get(self, name: str, version: str) -> Skill: ...
    def search(self, query: str, tags: list) -> list[Skill]: ...
    def execute(self, name: str, inputs: dict) -> Any: ...
```

- 静态注册：启动时注册内置 Skill。
- 动态发现：Agent 运行时按任务检索挂载。
- 执行托管：Skill 执行也走中间件链。

### 8.4 三类形态

**1. 提示词型**：纯提示词模板+few-shot，无外部工具。例：`oral_rewrite`。
**2. 工具型**：封装固定工具调用流程。例：`asset_dedup_search`。
**3. 流程型**：小的固定流程/迷你子图。例：`intro_caption`。

### 8.5 MVP 简化

- `Skill` 结构 + `SkillRegistry`（注册/获取/执行）先实现，`search` 先用标签匹配。
- 内置 3-5 个高价值 Skill：`fact_check`、`sensitive_word_scan`、`asset_dedup_search`、`intro_caption`、`oral_rewrite`。
- 流程型先不做，动态发现先不做（Registry 预留 `search`）。

---

## 9. 模块 7：安全防护（Safety & Security）

### 9.1 维度一：内容安全

**1. 事实核查**：复用 `fact_check` Skill，核查关键事实声明，存疑触发 `critical` 走人工。
**2. 敏感词与合规扫描**：复用 `sensitive_word_scan` Skill，本地词表 + 可选第三方 API，按严重度分级处置。
**3. 版权与素材溯源**：记录素材来源和授权状态，生成式素材标记模型来源，素材清单随成品存档。
**4. 成品终审**：输出前强制关卡，整合所有检查 + 视觉/听觉快速审核（黑屏、静音检测）。不通过不输出。

### 9.2 维度二：系统安全

**1. 输入校验**：schema 校验 + 清洗，防注入、防超长；外部内容（新闻原文）作为数据而非指令传入（防 prompt injection）。
**2. 权限与配额**：操作分级（自动/需确认/仅管理员），密钥集中管理最小权限，配额复用限流中间件。
**3. 敏感数据保护**：记忆系统数据按敏感度分级，日志脱敏，任务档案保留期可配。

### 9.3 统一拦截层 SafetyGuard

```python
class SafetyGuard:
    def check_content(self, content, stage) -> SafetyResult: ...
    def check_input(self, payload, source) -> SafetyResult: ...
    def final_gate(self, video_artifact) -> SafetyResult: ...

class SafetyResult(BaseModel):
    passed: bool
    risk_level: Literal["none","low","medium","high","critical"]
    findings: list[Finding]
    action: Literal["pass","warn","block","human_review"]
```

- 作为中间件挂载到关键节点（采集/脚本/字幕/输出）。
- `block` 中断流程，`human_review` 触发 interrupt，与反思决策一致。
- 检查记录写入记忆 `experience` 域。

### 9.4 纵深防御

```
输入校验 → 各环节内容检查 → 反思循环(含合规维度) → 成品终审
```

每层独立可配置开关和阈值。

### 9.5 MVP 简化

- `SafetyGuard` 框架 + 三入口先实现。
- 内容侧：敏感词扫描（本地词表）+ 基础事实核查（标记存疑）+ 终审基础检测。
- 系统侧：输入 schema 校验 + 提示词注入隔离 + 密钥集中管理。
- 第三方审核 API 留接口不接。

---

## 10. MVP 范围与演进路线

### 10.1 MVP 目标

用真实链路驱动架构落地，产出一支可看的 1-2 分钟新闻视频，七个模块都有骨架但功能精简。

### 10.2 MVP 各模块交付边界

| 模块 | MVP 交付 | 暂不做 |
|------|---------|--------|
| 编排引擎 | 主图线性 + 子图三段式 + checkpoint + interrupt | 复杂并行调度、分布式执行 |
| 记忆系统 | 短期(State) + ChromaDB/SQLite + `add/search/get` | `update`、风格资产库、经验库深度 |
| 反思循环 | 单评审打分 + 决策三出路 | 多角色讨论、基准对比 |
| 上下文管理 | 裁剪 + 预算控制 + 简单压缩 | 渐进式摘要、动态检索 query |
| 中间件 | 五类简版 + 洋葱协议 | 分布式限流、外部追踪系统 |
| Skills 管理 | Registry + 3-5 内置 Skill + 显式调用 | 流程型 Skill、动态语义发现 |
| 安全防护 | SafetyGuard + 敏感词/事实核查/输入校验/密钥管理 | 第三方审核 API、版权深度校验 |

### 10.3 MVP 端到端链路

```
RSS新闻源 → 采集(输入校验) → 研报(轻量摘要) → 脚本(单评审反思)
  → 分镜(固定模板) → 素材生成(TTS+图片,去重检索)
  → FFmpeg合成 → 终审(SafetyGuard) → 成品输出
```

固定一个新闻源、固定片头片尾模板，关键节点挂反思和安全检查，全程 checkpoint + 追踪。

### 10.4 技术栈定型

| 组件 | MVP 选择 | 接口预留 |
|------|---------|---------|
| 框架 | LangGraph | — |
| 大模型 | Claude（创意节点）+ 轻量模型（摘要） | OpenAI、本地模型 |
| TTS | EdgeTTS | ElevenLabs |
| 图像 | FLUX/DALL-E | 接口抽象 |
| 视频合成 | FFmpeg | — |
| 向量库 | ChromaDB | Milvus、Pinecone |
| 结构化存储 | SQLite | Postgres |
| 异步任务 | LangGraph 原生异步 | Redis/Celery（第三阶段） |

### 10.5 演进路线

**第二阶段：深化记忆与反思**
- 补全经验库 → 启用基准对比反思 → 多角色讨论脚本评审 → 风格资产库 → 记忆 `update`。

**第三阶段：扩展能力与规模**
- 流程型 Skill + 动态 Skill 发现 → 分布式执行（Redis/Celery）→ 外部追踪（Langfuse）→ 第三方审核 API。

**第四阶段：运营化**
- 配置化运营 → 批量生产调度 → 多频道多风格 → 成品分发与数据回收（播放反馈反哺记忆系统）。

---

## 11. 横切设计要点

### 11.1 可观测性
- 全链路 trace_id + span_id（追踪中间件）。
- 结构化日志 + checkpoint 状态快照。
- 情景记忆存业务轨迹，追踪存技术调用链，互补。

### 11.2 可回退性
- checkpoint 持久化每步状态，支持从任意节点重跑。
- 记忆系统版本化（Skill `version`、素材来源标记）。

### 11.3 可插拔性
- Provider 统一抽象（LLM/TTS/图像）配置切换。
- 中间件洋葱协议配置驱动挂载。
- Skill Registry 注册/发现/执行。
- SafetyGuard 各层独立开关。

### 11.4 质量飞轮
- 反思过程 → 记忆 `experience` → 基准对比 → 更准评审 → 更高质量 → 更多经验。正向循环。

---

## 12. 待后续细化（实现计划阶段）

- 各 Provider 抽象的具体接口签名
- LangGraph State 的完整 TypedDict 定义与子图状态映射
- 配置文件 schema（模型/阈值/中间件挂载/Skill 注册）
- MVP 各节点的具体 Agent 提示词与评审检查清单
- 测试策略（单元测试各模块 + 端到端冒烟测试）

这些将在 `writing-plans` 阶段的实现计划中细化。
