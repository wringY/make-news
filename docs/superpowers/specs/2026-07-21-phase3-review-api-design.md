# 第三阶段子项目3：第三方审核 API — 设计文档

- **日期**：2026-07-21
- **状态**：已确认（待用户审阅）
- **定位**：第三阶段（扩展能力与规模）的第三个子项目。引入第三方内容审核能力，接入 SafetyGuard，增强内容安全（本地敏感词扫描 + 第三方审核纵深防御）。

---

## 1. 概述

### 1.1 目标

第一阶段 SafetyGuard 的 check_content 只用本地敏感词列表扫描。本子项目：
- 新增 `ContentReviewProvider` 抽象 + Stub 实现（与既有 Provider 模式一致）。
- SafetyGuard 注入 reviewer，check_content 联合本地扫描 + 第三方审核。
- 审核失败降级为仅本地扫描（不阻断生产）。

### 1.2 范围（已与用户确认）

| 决策项 | 选择 |
|--------|------|
| 审核服务选择 | A：抽象 ContentReviewProvider 接口 + Stub 实现 |
| 与 SafetyGuard 关系 | A：SafetyGuard 注入 reviewer，check_content 联合检查 |
| 审核失败降级 | A：降级为仅本地扫描 + 记 low finding，不阻断 |
| 整体方案 | A：审核 Provider 抽象 + SafetyGuard 注入 |

### 1.3 不在本子项目范围

- 真实第三方服务接入（OpenAI Moderation / 阿里云内容安全等，留后续，接口就绪后新增 Provider 即可）
- 图像/音频审核（只做文本审核，YAGNI）
- 审核结果缓存（过早优化）
- 审核配置热更新（YAGNI）
- 第三阶段其余子项（分布式执行）独立 spec

### 1.4 与前阶段的关系

- 复用第一阶段 Provider 抽象模式（LLMProvider/TTSProvider/ImageProvider），新增 ContentReviewProvider 同层。
- SafetyGuard 注入 reviewer，reviewer=None 退化为第一阶段纯本地扫描。
- check_content 由同步变 async（调 reviewer.review）——test_safety.py 的 check_content 测试需 async 化。
- review_final_node（main_graph）需 await check_content + 注入 reviewer。

---

## 2. 模块 1：ContentReviewProvider 抽象与 Stub

### 2.1 ReviewVerdict 数据模型

第三方审核返回结构。加到 `schema.py`：

```python
class ReviewVerdict(BaseModel):
    flagged: bool
    risk_level: Literal["none", "low", "medium", "high", "critical"] = "none"
    categories: list[str] = []
    detail: str = ""
```

### 2.2 ContentReviewProvider 抽象

新建 `src/make_news/providers/reviewer.py`：

```python
class ContentReviewProvider(ABC):
    @abstractmethod
    async def review(self, text: str) -> ReviewVerdict: ...
```

### 2.3 Stub 实现

```python
class StubContentReviewer(ContentReviewProvider):
    """不联网的桩实现，按本地 banned_phrases 模拟审核。"""
    def __init__(self, banned_phrases: list[str] | None = None):
        self._banned = banned_phrases or []

    async def review(self, text: str) -> ReviewVerdict:
        hits = [p for p in self._banned if p and p in text]
        if not hits:
            return ReviewVerdict(flagged=False)
        return ReviewVerdict(
            flagged=True, risk_level="high",
            categories=["banned_phrase"], detail=f"命中: {','.join(hits)}",
        )
```

### 2.4 工厂与配置

`get_reviewer(config=None)` 按 models.yaml 的 `reviewer.default_provider` 选型，默认 stub。`configs/models.yaml` 增补：

```yaml
reviewer:
  default_provider: stub
  providers:
    stub:
      type: stub
      banned_phrases: [违禁词1, 违禁词2]
```

- 与 LLMProvider/TTSProvider/ImageProvider 同层，统一抽象 + 工厂 + 配置切换。
- Stub 不联网，测试用 Stub 验证 SafetyGuard 联合检查逻辑。

---

## 3. 模块 2：SafetyGuard 注入 reviewer

### 3.1 改造后的 SafetyGuard

`__init__` 加 `reviewer: ContentReviewProvider | None = None`：

```python
class SafetyGuard:
    def __init__(self, sensitive_words=None, max_length=None, reviewer=None):
        cfg = Config.safety()
        self.enabled = cfg.get("enabled", True)
        self.sensitive_words = sensitive_words if sensitive_words is not None else cfg.get("sensitive_words", [])
        self.max_length = max_length if max_length is not None else cfg.get("input_validation", {}).get("max_length", 50000)
        self._reviewer = reviewer

    async def check_content(self, content: str, stage: str = "") -> SafetyResult:
        if not self.enabled:
            return SafetyResult(passed=True)
        findings = []
        # 1. 本地敏感词扫描（不变）
        for w in self.sensitive_words:
            if w and w in content:
                findings.append(Finding(kind="sensitive_word", location=stage,
                                        severity="high", description=f"命中敏感词: {w}", action="block"))
        # 2. 第三方审核（若注入）
        if self._reviewer is not None:
            try:
                verdict = await self._reviewer.review(content)
                if verdict.flagged:
                    sev = verdict.risk_level if verdict.risk_level != "none" else "high"
                    findings.append(Finding(kind="third_party_review", location=stage,
                                            severity=sev, description=verdict.detail, action="block"))
            except Exception as e:
                findings.append(Finding(kind="review_unavailable", location=stage,
                                        severity="low", description=f"第三方审核不可用: {e}", action="warn"))
        return self._build(findings)
```

### 3.2 关键变化

- `check_content` 由同步变 **async**（调 reviewer.review 是 async）。
- `reviewer=None` 时退化为第一阶段纯本地扫描（同步逻辑包在 async 函数里，行为不变）。
- 审核失败降级：try/except 捕获，记 `review_unavailable` low finding，不阻断，本地扫描兜底。
- findings 合并后由既有 `_build` 取最高 severity 决策。

### 3.3 check_input / final_gate 不变

- `check_input`（输入校验）不调 reviewer——第三方审核针对产出内容（脚本/字幕），输入校验仍只做长度/schema，保持同步。
- `final_gate` 汇总各环节 SafetyResult，逻辑不变。check_content 产出的 SafetyResult（含第三方审核 findings）照常进入 final_gate 汇总。

---

## 4. 模块 3：接入主图

### 4.1 review_final_node 改造

`main_graph.py` 的 `review_final_node` 调 `await guard.check_content(...)` 并注入 reviewer：

```python
async def review_final_node(state):
    from make_news.providers.reviewer import get_reviewer
    guard = SafetyGuard(reviewer=get_reviewer())
    findings_pre = []
    script = state.get("script") or {}
    if script:
        final_text = script.get("final", "") if isinstance(script, dict) else getattr(script, "final", "")
        findings_pre.append(await guard.check_content(final_text, stage="script"))
    gate = guard.final_gate({"findings_pre": findings_pre})
    if not gate.passed:
        raise RuntimeError(f"终审未通过: risk={gate.risk_level} action={gate.action}")
    return {}
```

- `get_reviewer()` 从 models.yaml 读配置（默认 stub）。stub 不联网、零依赖。
- 生产接真实服务时只需配 models.yaml + 装 SDK，review_final_node 代码不变。

---

## 5. 文件结构（本子项目新增/修改）

```
src/make_news/
├── schema.py                    # +ReviewVerdict
├── providers/
│   └── reviewer.py              # 新：ContentReviewProvider + Stub + get_reviewer
├── safety/guard.py              # 改造：reviewer 注入 + check_content async + 降级
└── orchestration/main_graph.py  # 改造：review_final_node await + 注入 reviewer
configs/models.yaml              # +reviewer 段
tests/
├── test_reviewer_provider.py    # 新
├── test_safety.py               # 改造：check_content 测试 async 化 + 第三方审核测试
└── (现有 test_main_graph.py 回归)
```

---

## 6. 数据流

```
review_final_node
  → SafetyGuard(reviewer=get_reviewer())  # stub 或真实
  → await check_content(script.final, "script")
    → 本地敏感词扫描 → findings
    → reviewer.review(text) → ReviewVerdict → findings（flagged 时）
    → 审核失败 → low finding（降级，不阻断）
    → _build(findings) → SafetyResult
  → final_gate 汇总 → 不通过则 raise
```

---

## 7. 测试策略

- **ContentReviewProvider/Stub**：Stub review 命中 banned_phrases 返回 flagged=True + high；未命中返回 flagged=False；get_reviewer 按 models.yaml 选型。
- **SafetyGuard 联合检查**（async）：
  - reviewer=None 退化（纯本地扫描，行为同第一阶段）；
  - reviewer 注入且命中 → findings 含 third_party_review，决策 block；
  - 本地 clean + 第三方命中 → 第三方触发拦截；
  - 审核失败（reviewer.review 抛异常）→ 记 review_unavailable low finding，不阻断，本地扫描结果仍生效；
  - check_input 仍同步（不变）。
- **review_final_node**：注入 stub reviewer，脚本含 banned_phrase 时终审 raise；clean 脚本通过。
- **回归**：第一/二/三阶段子项目1/2 全部测试保持通过；test_safety.py 的 check_content 测试 async 化。
- **端到端**：edge-tts 当前 503，端到端测试用 FakeTTS 验证（不阻塞）；review_final_node 的审核逻辑用 stub 验证。

---

## 8. 向后兼容

- `SafetyGuard(reviewer=None)` 退化第一阶段本地扫描（check_content 变 async 但逻辑等价）。
- `get_reviewer()` 默认返回 Stub（models.yaml default_provider=stub），不联网。
- `test_safety.py` check_content 测试 async 化（唯一对第一阶段测试的改动）。
- `review_final_node` await check_content（main_graph 小改动，行为兼容）。

---

## 9. 待实现计划细化

- `get_reviewer` 工厂的具体实现（读 models.yaml reviewer 段）
- `test_safety.py` 现有 check_content 测试的 async 化（保留断言、加 await）
- 审核失败降级测试的 FakeReviewer 构造（review 抛异常）
- review_final_node 改造对现有 test_main_graph.py 的影响核查
- Stub banned_phrases 从 models.yaml 读取

这些在 `writing-plans` 阶段的实现计划中细化。
