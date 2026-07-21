# 第三阶段子项目3：第三方审核 API 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 新增 ContentReviewProvider 抽象 + Stub 实现，SafetyGuard 注入 reviewer 使 check_content 联合本地敏感词扫描 + 第三方审核（审核失败降级本地扫描），接入 review_final_node。

**Architecture:** 新建 providers/reviewer.py（ContentReviewProvider 抽象 + StubContentReviewer + get_reviewer 工厂）；改造 safety/guard.py（reviewer 注入、check_content 变 async、审核失败降级 low finding）；改造 main_graph.py（review_final_node await check_content + 注入 reviewer）；models.yaml 加 reviewer 段。向后兼容：reviewer=None 退化第一阶段，check_content async 化但逻辑等价。

**Tech Stack:** Python 3.11+、pydantic v2、pytest + pytest-asyncio。

## Global Constraints

- Python 版本：3.11+，所有测试用 `/usr/local/bin/python3.11 -m pytest ...` 运行
- 核心依赖：pydantic>=2.0（已在 pyproject 声明）
- state 是 dict 视图契约（Task 12 确立）
- 提交粒度：每个任务结束提交一次，前缀 feat:/fix:/test:/chore:/refactor:
- 向后兼容：第一/二/三阶段子项目1/2 全部测试须保持通过；`SafetyGuard(reviewer=None)` 退化第一阶段本地扫描；`get_reviewer()` 默认返回 Stub
- check_content 由同步变 async；check_input/final_gate 保持同步不变
- 审核失败降级：reviewer.review 抛异常时记 low finding 不阻断，本地扫描兜底
- edge-tts 当前外部 503，端到端测试用 FakeTTS 验证（不阻塞）；审核逻辑用 stub 验证

---

## File Structure

```
src/make_news/
├── schema.py                    # +ReviewVerdict
├── providers/
│   └── reviewer.py              # 新：ContentReviewProvider + StubContentReviewer + get_reviewer
├── safety/guard.py              # 改造：reviewer 注入 + check_content async + 降级
└── orchestration/main_graph.py  # 改造：review_final_node await + 注入 reviewer
configs/models.yaml              # +reviewer 段
tests/
├── test_reviewer_provider.py    # 新
├── test_safety.py               # 改造：check_content 测试 async 化 + 第三方审核测试
└── (现有 test_main_graph.py 回归)
```

---

## Task 1: ReviewVerdict 模型与 ContentReviewProvider 抽象 + Stub

**Files:**
- Modify: `src/make_news/schema.py`（末尾追加 ReviewVerdict）
- Create: `src/make_news/providers/reviewer.py`
- Modify: `configs/models.yaml`（增补 reviewer 段）
- Test: `tests/test_reviewer_provider.py`

**Interfaces:**
- Consumes: `Config.models()`（config.py）
- Produces: `ReviewVerdict(flagged, risk_level, categories, detail)`、`ContentReviewProvider.review(text) -> ReviewVerdict`、`StubContentReviewer(banned_phrases)`、`get_reviewer(config=None) -> ContentReviewProvider`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_reviewer_provider.py
import pytest
from make_news.providers.reviewer import ContentReviewProvider, StubContentReviewer, get_reviewer
from make_news.schema import ReviewVerdict


@pytest.mark.asyncio
async def test_stub_review_clean_text():
    r = StubContentReviewer(banned_phrases=["违禁词1"])
    v = await r.review("正常文本")
    assert isinstance(v, ReviewVerdict)
    assert v.flagged is False
    assert v.risk_level == "none"


@pytest.mark.asyncio
async def test_stub_review_flagged():
    r = StubContentReviewer(banned_phrases=["违禁词1", "违禁词2"])
    v = await r.review("这是违禁词1的内容")
    assert v.flagged is True
    assert v.risk_level == "high"
    assert "banned_phrase" in v.categories
    assert "违禁词1" in v.detail


def test_get_reviewer_returns_stub_by_default():
    r = get_reviewer()
    assert isinstance(r, StubContentReviewer)


def test_review_verdict_model():
    v = ReviewVerdict(flagged=True, risk_level="critical", categories=["hate"], detail="x")
    assert v.flagged is True
    assert v.risk_level == "critical"
    assert v.categories == ["hate"]


def test_content_review_provider_is_abstract():
    import pytest
    with pytest.raises(TypeError):
        ContentReviewProvider()
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_reviewer_provider.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'make_news.providers.reviewer'`

- [ ] **Step 3: 追加 ReviewVerdict 到 schema.py 末尾**

```python
# 追加到 src/make_news/schema.py 末尾
class ReviewVerdict(BaseModel):
    flagged: bool
    risk_level: Literal["none", "low", "medium", "high", "critical"] = "none"
    categories: list[str] = Field(default_factory=list)
    detail: str = ""
```

注意：`Literal` 和 `Field` 已在 schema.py 顶部 import（现有模型在用），无需重复。

- [ ] **Step 4: 实现 providers/reviewer.py**

```python
# src/make_news/providers/reviewer.py
"""第三方内容审核 Provider 抽象 + Stub 实现。"""
from abc import ABC, abstractmethod
from make_news.schema import ReviewVerdict


class ContentReviewProvider(ABC):
    @abstractmethod
    async def review(self, text: str) -> ReviewVerdict: ...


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


def get_reviewer(config: dict | None = None) -> ContentReviewProvider:
    from make_news.config import Config
    cfg = config or Config.models()
    reviewer_cfg = cfg.get("reviewer", {})
    name = reviewer_cfg.get("default_provider", "stub")
    spec = reviewer_cfg.get("providers", {}).get(name, {})
    if spec.get("type", "stub") == "stub":
        return StubContentReviewer(banned_phrases=spec.get("banned_phrases", []))
    raise ValueError(f"未知 reviewer provider: {name}")
```

- [ ] **Step 5: 增补 models.yaml reviewer 段**

读取 `configs/models.yaml`，在顶层追加 reviewer 段（与现有 llm/tts/image 段并列）：

```yaml
reviewer:
  default_provider: stub
  providers:
    stub:
      type: stub
      banned_phrases:
        - 违禁词1
        - 违禁词2
```

- [ ] **Step 6: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_reviewer_provider.py -v`
Expected: 5 passed

- [ ] **Step 7: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 113 passed（现有非端到端）+ 5 = 118 passed，无回归（test_main_graph 因 edge-tts 503 已忽略）

- [ ] **Step 8: 提交**

```bash
git add src/make_news/schema.py src/make_news/providers/reviewer.py configs/models.yaml tests/test_reviewer_provider.py
git commit -m "feat: ContentReviewProvider 抽象与 Stub 实现"
```

---

## Task 2: SafetyGuard 注入 reviewer + check_content async

**Files:**
- Modify: `src/make_news/safety/guard.py`
- Modify: `tests/test_safety.py`（check_content 测试 async 化 + 新增第三方审核测试）

**Interfaces:**
- Consumes: `ContentReviewProvider`（Task 1）、`ReviewVerdict`（Task 1）、`Finding`/`SafetyResult`（现有）
- Produces: `SafetyGuard(sensitive_words=None, max_length=None, reviewer=None)`、`async check_content(content, stage) -> SafetyResult`

- [ ] **Step 1: 改造 test_safety.py**

将 `tests/test_safety.py` 整体替换为（保留 check_input/final_gate 同步测试，check_content 测试 async 化并新增第三方审核测试）：

```python
# tests/test_safety.py（整体替换）
import pytest
from make_news.safety.guard import SafetyGuard, SafetyResult
from make_news.providers.reviewer import StubContentReviewer


def test_check_input_passes_clean():
    g = SafetyGuard()
    r = g.check_input({"text": "正常新闻"}, source="rss")
    assert r.passed is True
    assert r.action == "pass"


def test_check_input_blocks_too_long():
    g = SafetyGuard(max_length=10)
    r = g.check_input({"text": "x" * 100}, source="rss")
    assert r.passed is False
    assert r.action == "block"


@pytest.mark.asyncio
async def test_check_content_flags_sensitive():
    g = SafetyGuard(sensitive_words=["敏感词1"])
    r = await g.check_content("这是敏感词1", stage="script")
    assert r.passed is False
    assert r.risk_level in ("high", "critical")


@pytest.mark.asyncio
async def test_check_content_clean_without_reviewer():
    """reviewer=None 退化第一阶段：纯本地扫描，clean 文本通过。"""
    g = SafetyGuard(sensitive_words=["敏感词1"])
    r = await g.check_content("正常文本", stage="script")
    assert r.passed is True


@pytest.mark.asyncio
async def test_check_content_with_reviewer_flagged():
    """第三方审核命中：findings 含 third_party_review，决策 block。"""
    reviewer = StubContentReviewer(banned_phrases=["违禁词X"])
    g = SafetyGuard(sensitive_words=[], reviewer=reviewer)
    r = await g.check_content("这是违禁词X的内容", stage="script")
    assert r.passed is False
    kinds = [f.kind for f in r.findings]
    assert "third_party_review" in kinds


@pytest.mark.asyncio
async def test_check_content_local_clean_reviewer_hits():
    """本地 clean + 第三方命中 → 第三方触发拦截。"""
    reviewer = StubContentReviewer(banned_phrases=["违禁词Y"])
    g = SafetyGuard(sensitive_words=["别的词"], reviewer=reviewer)
    r = await g.check_content("包含违禁词Y", stage="script")
    assert r.passed is False


@pytest.mark.asyncio
async def test_check_content_reviewer_failure_degrades():
    """审核失败（review 抛异常）→ 记 low finding 不阻断，本地扫描结果生效。"""
    class FailReviewer(StubContentReviewer):
        async def review(self, text):
            raise RuntimeError("审核服务不可用")
    g = SafetyGuard(sensitive_words=[], reviewer=FailReviewer())
    r = await g.check_content("正常文本", stage="script")
    # 审核失败降级：本地扫描 clean → passed=True，但有 review_unavailable low finding
    assert r.passed is True
    kinds = [f.kind for f in r.findings]
    assert "review_unavailable" in kinds


@pytest.mark.asyncio
async def test_check_content_reviewer_failure_with_local_hit_still_blocks():
    """审核失败 + 本地命中 → 本地扫描仍 block（兜底）。"""
    class FailReviewer(StubContentReviewer):
        async def review(self, text):
            raise RuntimeError("down")
    g = SafetyGuard(sensitive_words=["敏感词1"], reviewer=FailReviewer())
    r = await g.check_content("敏感词1", stage="script")
    assert r.passed is False
    kinds = [f.kind for f in r.findings]
    assert "sensitive_word" in kinds
    assert "review_unavailable" in kinds


def test_final_gate_blocks_when_findings_critical():
    g = SafetyGuard()
    r = SafetyResult(passed=False, risk_level="critical", findings=[], action="block")
    gate = g.final_gate({"findings_pre": [r]})
    assert gate.action == "human_review"
    assert gate.passed is False


def test_final_gate_passes_clean():
    g = SafetyGuard()
    gate = g.final_gate({"findings_pre": []})
    assert gate.passed is True
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_safety.py -v`
Expected: FAIL——check_content 仍同步、不接受 reviewer（TypeError / 旧测试 await 同步结果报错）

- [ ] **Step 3: 改造 guard.py**

将 `src/make_news/safety/guard.py` 的 `SafetyGuard` 类改造（check_content 变 async + reviewer 注入 + 降级）。整体替换 SafetyGuard 类（保留 Finding/SafetyResult/_SEVERITY_RANK/_ACTION_FROM_SEVERITY 不变）：

```python
# src/make_news/safety/guard.py 中 SafetyGuard 类整体替换为：
class SafetyGuard:
    def __init__(self, sensitive_words: list[str] | None = None, max_length: int | None = None,
                 reviewer=None):
        cfg = Config.safety()
        self.enabled = cfg.get("enabled", True)
        self.sensitive_words = sensitive_words if sensitive_words is not None else cfg.get("sensitive_words", [])
        self.max_length = max_length if max_length is not None else cfg.get("input_validation", {}).get("max_length", 50000)
        self._reviewer = reviewer  # None 时纯本地扫描（向后兼容第一阶段）

    def check_input(self, payload: dict, source: str = "rss") -> SafetyResult:
        if not self.enabled:
            return SafetyResult(passed=True)
        text = str(payload.get("text", ""))
        findings = []
        if len(text) > self.max_length:
            findings.append(Finding(kind="input_length", severity="high",
                                    description=f"输入超长 {len(text)} > {self.max_length}", action="block"))
        return self._build(findings)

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
                # 降级：审核失败不阻断，记 low finding，继续用本地扫描结果
                findings.append(Finding(kind="review_unavailable", location=stage,
                                        severity="low", description=f"第三方审核不可用: {e}", action="warn"))
        return self._build(findings)

    def final_gate(self, context: dict) -> SafetyResult:
        """终审：汇总前面各环节的检查结果。"""
        pre = context.get("findings_pre", [])
        worst = "none"
        for r in pre:
            if isinstance(r, SafetyResult) and r.risk_level != "none":
                if _SEVERITY_RANK[r.risk_level] > _SEVERITY_RANK[worst]:
                    worst = r.risk_level
        passed = worst in ("none", "low")
        action = _ACTION_FROM_SEVERITY.get(worst, "pass") if worst != "none" else "pass"
        if worst == "critical":
            action = "human_review"
        return SafetyResult(passed=passed, risk_level=worst, action=action)

    def _build(self, findings: list[Finding]) -> SafetyResult:
        if not findings:
            return SafetyResult(passed=True, risk_level="none", action="pass")
        worst = max(findings, key=lambda f: _SEVERITY_RANK[f.severity])
        return SafetyResult(
            passed=worst.action not in ("block", "human_review"),
            risk_level=worst.severity,
            findings=findings,
            action=worst.action,
        )
```

注意：`final_gate` 在第一阶段 Task 10 修复后 critical 走 human_review，此处保留该逻辑（`if worst == "critical": action = "human_review"`）。`_build` 不变。

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_safety.py -v`
Expected: 9 passed（原 5 改造 + 新 4 第三方审核）

- [ ] **Step 5: 全量回归（非端到端）**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 122 passed，无回归

- [ ] **Step 6: 提交**

```bash
git add src/make_news/safety/guard.py tests/test_safety.py
git commit -m "feat: SafetyGuard 注入 reviewer，check_content async 联合审核"
```

---

## Task 3: review_final_node 接入 reviewer

**Files:**
- Modify: `src/make_news/orchestration/main_graph.py`
- Modify: `tests/test_main_graph.py`（追加 review_final_node 审核测试，保留现有）

**Interfaces:**
- Consumes: `SafetyGuard(reviewer=...)`（Task 2）、`get_reviewer()`（Task 1）
- Produces: `review_final_node` 注入 reviewer + await check_content

- [ ] **Step 1: 追加测试（保留现有）**

在 `tests/test_main_graph.py` 末尾追加：

```python
# 追加到 tests/test_main_graph.py
@pytest.mark.asyncio
async def test_review_final_node_blocks_banned_phrase():
    """review_final_node 注入 stub reviewer，脚本含 banned_phrase 时终审 raise。"""
    from unittest.mock import patch
    from make_news.orchestration.main_graph import review_final_node
    from make_news.providers.reviewer import StubContentReviewer
    from make_news.orchestration.state import make_initial_state

    # review_final_node 内部 new SafetyGuard(reviewer=get_reviewer())，patch get_reviewer
    with patch('make_news.orchestration.main_graph.get_reviewer',
               return_value=StubContentReviewer(banned_phrases=["违禁词Z"])):
        state = make_initial_state("rev1", "n", "u")
        state["script"]["final"] = "这是违禁词Z的脚本内容"
        with pytest.raises(RuntimeError, match="终审未通过"):
            await review_final_node(state)


@pytest.mark.asyncio
async def test_review_final_node_passes_clean_script():
    """clean 脚本（无敏感词无违禁词）终审通过。"""
    from unittest.mock import patch
    from make_news.orchestration.main_graph import review_final_node
    from make_news.providers.reviewer import StubContentReviewer
    from make_news.orchestration.state import make_initial_state

    with patch('make_news.orchestration.main_graph.get_reviewer',
               return_value=StubContentReviewer(banned_phrases=["违禁词Z"])):
        state = make_initial_state("rev2", "n", "u")
        state["script"]["final"] = "这是一段正常的新闻脚本"
        result = await review_final_node(state)
        assert result == {}  # 通过返回空 patch
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_main_graph.py::test_review_final_node_blocks_banned_phrase tests/test_main_graph.py::test_review_final_node_passes_clean_script -v`
Expected: FAIL——review_final_node 未 await check_content（check_content 已 async），且未注入 reviewer

- [ ] **Step 3: 改造 main_graph.py 的 review_final_node**

读取现有 `src/make_news/orchestration/main_graph.py` 的 `review_final_node`（约第 112-125 行）。整体替换为：

```python
async def review_final_node(state: ProductionState) -> dict:
    """终审：注入第三方审核，await check_content，汇总安全检查。critical 走 human_review。"""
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

注意：`get_reviewer` 在函数内 import（避免顶部循环依赖，与现有 main_graph 风格一致）。`SafetyGuard` 已在 main_graph 顶部 import。

- [ ] **Step 4: 运行确认新测试通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_main_graph.py::test_review_final_node_blocks_banned_phrase tests/test_main_graph.py::test_review_final_node_passes_clean_script -v`
Expected: 2 passed

- [ ] **Step 5: 全量回归（非端到端）**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 124 passed，无回归

- [ ] **Step 6: 端到端验证（FakeTTS 绕过 edge-tts）**

Run（用 FakeTTS 验证 review_final_node 在真实链路中工作）：
```bash
/usr/local/bin/python3.11 -c "
import asyncio, os, tempfile, subprocess
from unittest.mock import patch
class FakeTTS:
    async def generate(self, text, out_path):
        os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)
        subprocess.run(['ffmpeg','-y','-f','lavfi','-i','anullsrc=r=24000:cl=mono','-t','1','-c:a','libmp3lame',out_path], check=True, capture_output=True)
        return out_path
from make_news.orchestration.main_graph import build_main_graph
from make_news.orchestration.state import make_initial_state
from make_news.memory.store import ChromaMemoryStore
from langgraph.checkpoint.memory import MemorySaver
async def main():
    d=tempfile.mkdtemp()
    store=ChromaMemoryStore(persist_dir=os.path.join(d,'c'), meta_db=os.path.join(d,'m.db'))
    import make_news.orchestration.main_graph as mg
    with patch.object(mg,'get_tts', return_value=FakeTTS()):
        app=build_main_graph(checkpointer=MemorySaver(), out_path=os.path.join(d,'o.mp4'), audio_dir=os.path.join(d,'aud'), image_dir=os.path.join(d,'img'), store=store)
        state=make_initial_state('e2e','某地今日发生重大新闻事件，影响深远。','u')
        result=await app.ainvoke(state, config={'configurable':{'thread_id':'e2e'}})
    print('video:', os.path.isfile(result.get('video',{}).get('path','')))
asyncio.run(main())
"
```
Expected: 输出 `video: True`（review_final_node 在真实链路中通过，未误拦 clean 脚本）

- [ ] **Step 7: 提交**

```bash
git add src/make_news/orchestration/main_graph.py tests/test_main_graph.py
git commit -m "feat: review_final_node 注入第三方审核并 await check_content"
```

---

## Task 4: 端到端回归确认

**Files:**
- 无新文件，仅运行验证

**Interfaces:**
- Consumes: 全部已实现能力

- [ ] **Step 1: 全量非端到端测试**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 124 passed，无回归

- [ ] **Step 2: import 链验证**

Run: `/usr/local/bin/python3.11 -c "from make_news.providers.reviewer import ContentReviewProvider, StubContentReviewer, get_reviewer; from make_news.safety.guard import SafetyGuard; print('ok')"`
Expected: 输出 `ok`

- [ ] **Step 3: 端到端 FakeTTS 验证（edge-tts 503 期间）**

Run: 重复 Task 3 Step 6 的 FakeTTS 端到端命令
Expected: `video: True`

- [ ] **Step 4: 提交（如有修复则提交，否则跳过）**

若 Step 1-3 全过且无改动，本任务无需提交。若有修复，`git commit -m "fix: 端到端回归修复"`。

---

## Self-Review 结果

**1. Spec 覆盖**：
- ReviewVerdict + ContentReviewProvider + Stub + get_reviewer（§2）→ Task 1 ✓
- SafetyGuard 注入 reviewer + check_content async + 降级（§3）→ Task 2 ✓
- review_final_node 接入（§4）→ Task 3 ✓
- 向后兼容（§8）→ Task 1（get_reviewer 默认 stub）、Task 2（reviewer=None 退化、check_input/final_gate 同步不变）、Task 3（review_final_node await）✓
- 测试策略（§7）→ 每任务 TDD + Task 4 端到端 ✓
- 范围边界（不做真实服务/图像音频/缓存/热更新）✓

**2. 占位符扫描**：无 TBD/TODO，每步有完整代码。Task 3 Step 1 第一个测试块末尾的 `pass` 是占位过渡（实际断言在第二个 with patch 块），已在该测试内给出真实断言——实现者应删除第一个空 with 块或保留不影响。检查：第一个测试的逻辑实际在第二个 with patch 块完成（直接单元测 review_final_node），第一个 with patch 块是冗余探索代码。**实现者注意：第一个测试只保留直接单元测 review_final_node 的部分（第二个 with patch 块），删除第一个空的 build_main_graph 探索块。**

**3. 类型一致性**：
- `ReviewVerdict(flagged, risk_level, categories, detail)` 在 Task 1/2 一致
- `ContentReviewProvider.review(text) -> ReviewVerdict` 在 Task 1/2 一致
- `StubContentReviewer(banned_phrases)` 在 Task 1/2/3 一致
- `SafetyGuard(sensitive_words=None, max_length=None, reviewer=None)` 在 Task 2/3 一致
- `async check_content(content, stage) -> SafetyResult` 在 Task 2/3 一致
- `get_reviewer(config=None)` 在 Task 1/3 一致

---

## Execution Handoff

计划已保存至 `docs/superpowers/plans/2026-07-21-phase3-review-api-plan.md`。两种执行方式：

**1. Subagent-Driven（推荐）** — 每个任务派发独立 subagent，任务间评审，迭代快。

**2. Inline Execution** — 当前会话内按任务批量执行，带检查点。

**选哪种？**
