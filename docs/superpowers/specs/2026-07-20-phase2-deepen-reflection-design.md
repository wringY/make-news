# 第二阶段：深化记忆与反思 — 设计文档

- **日期**：2026-07-20
- **状态**：已确认（待用户审阅）
- **定位**：在第一阶段 MVP 基础上深化反思能力，形成"反思飞轮"。聚焦三项：经验库、基准对比反思、多角色讨论。

---

## 1. 概述

### 1.1 目标

第一阶段反思循环是单评审员 + 绝对阈值，无历史经验参照。第二阶段补齐"经验积累 → 基准对比 → 多视角评审"闭环，让评审随运行越来越准、内容质量随经验收敛向上。

### 1.2 范围（已与用户确认）

| 决策项 | 选择 |
|--------|------|
| 第二阶段范围 | B：经验库 + 基准对比反思 + 多角色讨论（聚焦反思增强） |
| 经验库内容形态 | A：评审结果档案（轻量，存 ReviewResult + outcome） |
| 基准对比判定 | D：分位阈值 + 冷启动退化（样本<5 退化为绝对阈值） |
| 多角色讨论环节 | D：仅脚本评审，机制可配置扩展 |
| 多角色收敛策略 | A：汇总 Agent 综合 |
| 整体方案 | A：经验库 → 基准对比 → 多角色讨论，按依赖顺序串联 |

不在第二阶段范围：风格资产库、记忆 update 接口（留第三阶段）。

### 1.3 与第一阶段的关系

- 复用第一阶段的 `MemoryStore`（ChromaDB + SQLite）、`ReviewerAgent`、`decide`、反思子图三段式结构。
- `decide` 加可选 `baseline` 参数，默认 None，向后兼容第一阶段调用。
- 评审器由 `build_reviewer` 工厂按配置选择单评审员或多角色，无 `multi_role` 配置时退化为第一阶段单评审员。
- 第一阶段 59 个测试须全部保持通过。

---

## 2. 数据流全景

脚本环节（第二阶段完整形态）：

```
执行(ScriptwriterAgent)
  → 评审[多角色: editor/copywriter/compliance 并行 → 汇总Agent] → ReviewResult
  → 基准对比(ExperienceReader.recent → BaselineReport)
  → 决策(decide: 绝对阈值 + 基准信号 + critical → pass/retry/human)
  → 路由后 ExperienceWriter.write 归档
```

其他环节（分镜/素材/合成）：评审用单评审员，其余相同（基准对比 + 经验归档）。

---

## 3. 模块 1：经验库（Experience Store）

### 3.1 数据模型

一条经验记录 = 一次反思的评审档案。加到 `schema.py`：

```python
class ExperienceRecord(BaseModel):
    id: str
    stage: str                        # script/storyboard/assets/compose
    task_id: str
    score: float                      # ReviewResult.score
    dimensions: dict[str, float]
    issues: list[Issue]
    suggestions: str
    passed: bool
    outcome: Literal["passed", "retried", "human"]  # 最终去向
    # content（用于向量检索）= stage + suggestions + issues 文本拼接

    def to_memory_item(self) -> MemoryItem: ...
    @classmethod
    def from_memory_item(cls, m: MemoryItem) -> "ExperienceRecord": ...
```

存 `experience` namespace，复用现有 `MemoryStore`。`content` 由 `stage + suggestions + issues摘要` 拼接，使基准对比能按"同环节 + 语义相似"检索。结构化字段（stage/score/outcome/task_id）存 SQLite 元数据，供 filter 和统计。

### 3.2 写入：ExperienceWriter

单点写入，在反思子图路由决定后写入（此时 outcome 已确定）。

```python
# src/make_news/experience/writer.py
class ExperienceWriter:
    def __init__(self, store: MemoryStore): ...
    def write(self, stage: str, review: ReviewResult, outcome: str, task_id: str) -> str:
        record = ExperienceRecord(
            id=uuid4().hex, stage=stage, task_id=task_id,
            score=review.score, dimensions=review.dimensions,
            issues=review.issues, suggestions=review.suggestions,
            passed=review.passed, outcome=outcome,
        )
        return self.store.add(record.to_memory_item())
```

### 3.3 检索：ExperienceReader

基准对比需要的查询：取同环节最近 N 条评审档案。

```python
# src/make_news/experience/reader.py
class ExperienceReader:
    def __init__(self, store: MemoryStore): ...
    def recent(self, stage: str, k: int = 20) -> list[ExperienceRecord]:
        # search experience namespace, query=stage, filter={"stage": stage}
        # 返回 ExperienceRecord 列表（从 MemoryItem 转换）
        ...
```

冷启动：`recent` 返回空列表时，基准对比自动退化为绝对阈值（第一阶段行为）。

### 3.4 接入

- 复用 `MemoryStore`，不引入新存储。
- `run_pipeline` 已实例化 `ChromaMemoryStore`，传入子图工厂；子图内部用 `ExperienceWriter`/`ExperienceReader`。
- 测试用 tmp_path 隔离的 store，避免全局 store 残留（第一阶段教训）。

---

## 4. 模块 2：基准对比反思（Baseline-Comparison Reflection）

### 4.1 机制

反思子图在评审之后、决策之前插入基准对比步骤：

```
执行 → 评审 → 基准对比 → 决策
```

基准对比读取经验库同环节历史评审，计算分数分布，产出 `BaselineReport`：

```python
class BaselineReport(BaseModel):
    sample_size: int           # 历史样本数
    percentile: float | None   # 当前分数在历史分布中的分位（0-100）
    mean: float | None
    std: float | None
    below_baseline: bool       # 是否低于历史水平（触发更严回流）
    note: str                  # 给决策节点的说明
```

### 4.2 冷启动与判定

- **样本不足（< `min_samples`，默认 5）**：`percentile/mean/std` 全为 None，`below_baseline=False`，`note="冷启动，无历史基准"`。决策节点退化为第一阶段纯绝对阈值行为。
- **样本充足（≥ `min_samples`）**：当前分数低于历史均值 - `sigma`×标准差（默认 sigma=1.0，约 P16）时 `below_baseline=True`。

### 4.3 对决策的影响

改造 `reflection/decision.py` 的 `decide`，叠加基准对比信号：

```python
def decide(review, retry_count, max_retries, threshold,
           baseline: BaselineReport | None = None,
           baseline_retry_count: int = 0,
           max_baseline_retries: int = 1):
    # 1. critical issue → human（不变）
    # 2. score >= threshold 且 未 below_baseline → pass
    # 3. score >= threshold 但 below_baseline 且 baseline_retry_count < max_baseline_retries → retry
    # 4. score < threshold 且 retry_count < max_retries → retry
    # 5. 否则 → human
```

关键原则：基准对比**只收紧、不放宽**——低于历史会额外触发回流，但高于历史不会降低通过门槛（避免"历史普遍差就放水"）。飞轮单向收敛向上。

### 4.4 超额重试保护

第 3 条（绝对过关但相对偏低→retry）可能让原本能通过的环节额外重试。限制：基准对比触发的 retry 不超过 `max_baseline_retries`（默认 1）次，用 `meta["baseline_retries"]` 计数，与常规 `retry_counts` 分开。用尽后即使 `below_baseline` 也 pass。

### 4.5 与多角色的关系

基准对比是**所有环节通用**的（脚本/分镜/素材/合成都加），多角色讨论只用于脚本评审——两者正交。基准对比只消费 `ReviewResult.score`，不关心评审是单角色还是多角色。脚本环节多角色汇总结果的 score 与历史单角色脚本 score 同分布比较，飞轮自然衔接。

### 4.6 实现

- 新增 `reflection/baseline.py`：`BaselineComparator(reader: ExperienceReader).compare(stage, score) -> BaselineReport`。
- 改造 `subgraphs.py`：review 之后插 `compare` 节点，把 `BaselineReport` 放进 state（`meta["baseline"]` 或单独 channel），传给 decision。
- `decide` 签名加 `baseline`/`baseline_retry_count`/`max_baseline_retries` 可选参数（默认 None/0/1，向后兼容）。
- `pipeline.yaml` 加 `baseline.min_samples: 5`、`baseline.sigma: 1.0`、`baseline.max_baseline_retries: 1`。

---

## 5. 模块 3：多角色讨论（Multi-Role Discussion）

### 5.1 角色与流程

脚本评审子图的评审节点从单评审员改为多角色讨论：

```
[角色1评审] ┐
[角色2评审] ├→ [汇总Agent] → ReviewResult
[角色3评审] ┘
```

三方并行评审，各自针对自己的维度给意见；汇总 Agent 读取三方意见，综合出统一的 `ReviewResult`（综合分、合并 issues、生成 suggestions）。接口仍是 `ReviewerAgent.run(state) -> ReviewResult`，对决策节点和基准对比透明。

### 5.2 角色定义（配置化）

角色列表写在 `configs/pipeline.yaml`，第二阶段脚本环节配三个：

```yaml
multi_role:
  script:
    enabled: true
    roles:
      - name: editor
        dimension: 新闻价值与角度
        focus: 选题角度、新闻价值、事实准确性
      - name: copywriter
        dimension: 文案节奏与口语化
        focus: 播报节奏、口语自然度、听觉友好
      - name: compliance
        dimension: 合规与风险
        focus: 敏感词、合规风险、版权
    summarize_prompt: |
      你是脚本评审汇总人。读取三方评审意见，综合出一份评审结果。
      若三方意见冲突（如文案认可但合规反对），在 issues 中标记 severity=high 并说明冲突。
      输出格式：SCORE:数字\nISSUES:问题列表\nSUGGESTIONS:修改建议
```

- `enabled: false` 的环节退化为单评审员（第一阶段行为）。
- 角色可增删、`focus` 可调，不改代码。

### 5.3 数据模型

加到 `schema.py`：

```python
class RoleSpec(BaseModel):
    name: str
    dimension: str
    focus: str
```

### 5.4 实现

新增 `agents/multi_role_reviewer.py`：

```python
class MultiRoleReviewer:
    def __init__(self, llm: LLMProvider, roles: list[RoleSpec], summarize_prompt: str): ...

    async def run(self, state: dict) -> ReviewResult:
        # 1. 并行：asyncio.gather 每个角色调 LLM，各自产出意见（含维度分数 + issues）
        # 2. 汇总：summarize_prompt + 三方意见 → LLM → 解析为 ReviewResult
        ...
```

- 角色评审用 `asyncio.gather(return_exceptions=True)` 并行（三个独立 LLM 调用，无依赖）。
- 复用共享的 SCORE/ISSUES/SUGGESTIONS 解析逻辑（抽到 `reflection/review_parser.py`，`ReviewerAgent` 和 `MultiRoleReviewer` 共用）。

### 5.5 评审工厂

评审节点按环节配置选择单评审员或多角色：

```python
def build_reviewer(stage: str, llm, config) -> ReviewerAgent | MultiRoleReviewer:
    mr = config.get("multi_role", {}).get(stage, {})
    if mr.get("enabled"):
        roles = [RoleSpec(**r) for r in mr["roles"]]
        return MultiRoleReviewer(llm, roles, mr["summarize_prompt"])
    return ReviewerAgent(llm, stage)
```

子图工厂用此函数创建评审器，实现"配置驱动、代码不改"的可配置扩展。

### 5.6 与经验库/基准对比的协同

- 多角色汇总产出的 `ReviewResult` 与单评审员同构，经验库照常归档（`ExperienceWriter.write` 不区分来源）。
- 基准对比读 `ReviewResult.score` 做分布对比，多角色脚本与历史单角色脚本分数同分布比较，飞轮自然衔接。
- 第二阶段脚本环节同时启用多角色 + 基准对比，其他环节只启用基准对比。

### 5.7 成本与降级

- 多角色 = 3 次角色评审 + 1 次汇总 = 4 次 LLM 调用（单评审员是 1 次）。脚本环节值得。
- 任一角色评审失败：汇总 Agent 仍可基于剩余意见综合（`return_exceptions=True`，失败角色意见标记为缺失）。
- 全部角色失败：退化为兜底 `ReviewResult(score=7.0)`，不阻塞流程。

---

## 6. 文件结构（第二阶段新增/修改）

```
src/make_news/
├── schema.py                    # +ExperienceRecord、BaselineReport、RoleSpec
├── memory/store.py              # 复用，无需大改（search 的 filter 已支持）
├── experience/                  # 新模块
│   ├── __init__.py
│   ├── writer.py                # ExperienceWriter
│   └── reader.py                # ExperienceReader
├── reflection/
│   ├── decision.py              # 改造：decide 加 baseline 参数
│   ├── baseline.py              # 新：BaselineComparator
│   └── review_parser.py         # 新：抽共享的 SCORE/ISSUES 解析
├── agents/
│   ├── reviewer.py              # 改用 review_parser
│   └── multi_role_reviewer.py   # 新：MultiRoleReviewer + build_reviewer
├── orchestration/
│   └── subgraphs.py             # 改造：插入 compare 节点、写入经验、用 build_reviewer
└── config.py                    # pipeline.yaml 结构扩展（自动随配置）
configs/pipeline.yaml            # +multi_role、baseline 段
```

---

## 7. 配置扩展（pipeline.yaml 增补）

```yaml
reflection:
  thresholds: { script: 7.5, storyboard: 7.0, assets: 8.0, compose: 7.5 }
  max_retries: 3
  baseline:                    # 新
    min_samples: 5
    sigma: 1.0
    max_baseline_retries: 1
  multi_role:                  # 新
    script:
      enabled: true
      roles:
        - { name: editor, dimension: 新闻价值与角度, focus: 选题角度、新闻价值、事实准确性 }
        - { name: copywriter, dimension: 文案节奏与口语化, focus: 播报节奏、口语自然度、听觉友好 }
        - { name: compliance, dimension: 合规与风险, focus: 敏感词、合规风险、版权 }
      summarize_prompt: |
        你是脚本评审汇总人。读取三方评审意见，综合出一份评审结果。
        若三方意见冲突，在 issues 中标记 severity=high 并说明冲突。
        输出格式：SCORE:数字\nISSUES:问题列表\nSUGGESTIONS:修改建议
```

---

## 8. 测试策略

- **经验库**：`ExperienceWriter.write` 后 `ExperienceReader.recent` 能取回；冷启动返回空；tmp_path 隔离 store；`to_memory_item`/`from_memory_item` 往返一致。
- **基准对比**：样本<5 退化为 None；样本≥5 算分位/均值/标准差；`below_baseline` 在 mean-1σ 以下为真；`decide` 叠加基准信号后行为正确（含基准 retry 限 1 次、用尽后 pass）。
- **多角色**：三方并行产出意见、汇总成 ReviewResult；`build_reviewer` 按 enabled 选型；单角色失败用剩余意见；全失败兜底 7.0；配置 `enabled=false` 退化单评审员。
- **子图集成**：脚本环节多角色+基准对比+经验归档全链路跑通；其他环节单评审员+基准对比。
- **回归**：第一阶段 59 个测试全部保持通过（`decide` 的 `baseline` 参数默认 None 向后兼容；`build_reviewer` 默认单评审员）。
- **端到端**：`run_pipeline` 产出视频，且经验库有归档记录（连续两次运行验证飞轮写入与基准对比生效）。

---

## 9. 向后兼容

- `decide(review, retry_count, max_retries, threshold, baseline=None, baseline_retry_count=0, max_baseline_retries=1)`——现有调用不传 baseline 即可，行为不变。
- `build_reviewer` 在无 `multi_role` 配置或 `enabled: false` 时返回 `ReviewerAgent`。
- `pipeline.yaml` 新增段对旧配置友好（`.get` 带默认值）。
- `ReviewerAgent` 改用共享 `review_parser`，解析行为不变（第一阶段测试不受影响）。

---

## 10. 待实现计划细化

- `ExperienceRecord.to_memory_item`/`from_memory_item` 的字段序列化细节
- `BaselineComparator.compare` 的分位计算实现（排序 + 插值或简单百分位）
- `MultiRoleReviewer` 角色评审提示词模板
- 子图改造中 `BaselineReport` 在 state 中的传递方式（meta vs 单独 channel）
- `decide` 改造后对第一阶段 `test_decision.py` 4 个测试的兼容性验证

这些在 `writing-plans` 阶段的实现计划中细化。
