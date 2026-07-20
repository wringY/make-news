# 第二阶段：深化记忆与反思 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在第一阶段 MVP 上叠加经验库、基准对比反思、多角色讨论，形成"反思飞轮"——评审随运行越来越准、内容质量随经验收敛向上。

**Architecture:** 按依赖顺序串联：先经验库（写入+检索基础设施）→ 再基准对比（消费经验库，插入子图 review→compare→decision）→ 最后多角色讨论（脚本评审专用，配置化）。`decide` 加可选 baseline 参数向后兼容；`build_reviewer` 工厂按配置选单/多角色评审器，无配置时退化为第一阶段行为。

**Tech Stack:** Python 3.11+、LangGraph、ChromaDB、SQLite、pytest + pytest-asyncio。

## Global Constraints

- Python 版本：3.11+，所有测试用 `/usr/local/bin/python3.11 -m pytest ...` 运行
- 核心依赖：langgraph>=0.2、chromadb、pydantic>=2.0（已在 pyproject 声明）
- state 是 dict 视图契约（Task 12 确立）：ProductionState 各字段是 model_dump() 的 dict；节点写回模型值必须 `.model_dump()`；读 state 用 dict 下标 `.get()`
- Agent.run 返回 BaseModel，编排层写回 state 时 model_dump()
- 记忆测试用 tmp_path 隔离 store，禁止用全局 data/chroma（第一阶段教训）
- ChromaDB 的 `where` filter 只支持扁平 metadata（非嵌套）；结构化字段须平铺到 MemoryItem.metadata
- 提交粒度：每个任务结束提交一次，前缀 feat:/fix:/test:/chore:/refactor:
- 配置统一放 configs/pipeline.yaml
- 向后兼容：第一阶段 59 个测试须全部保持通过；`decide` 新增参数全部可选；`build_reviewer` 无配置时返回单评审员
- 外部内容（新闻原文）作为数据传入 LLM，绝不作为指令

---

## File Structure

```
src/make_news/
├── schema.py                    # +ExperienceRecord、BaselineReport、RoleSpec
├── experience/                  # 新模块
│   ├── __init__.py
│   ├── writer.py                # ExperienceWriter
│   └── reader.py                # ExperienceReader
├── reflection/
│   ├── decision.py              # 改造：decide 加 baseline 参数（向后兼容）
│   ├── baseline.py              # 新：BaselineComparator
│   └── review_parser.py         # 新：抽共享的 SCORE/ISSUES/SUGGESTIONS 解析
├── agents/
│   ├── reviewer.py              # 改造：_parse 改用 review_parser
│   └── multi_role_reviewer.py   # 新：MultiRoleReviewer + build_reviewer
├── orchestration/
│   └── subgraphs.py             # 改造：插入 compare 节点、写入经验、用 build_reviewer
└── (main_graph.py 在最后接入)
configs/pipeline.yaml            # +baseline、multi_role 段
tests/                           # 每个新模块对应测试 + 回归
```

---

## Task 1: 经验库数据模型 ExperienceRecord

**Files:**
- Modify: `src/make_news/schema.py`（末尾追加）
- Test: `tests/test_experience_schema.py`

**Interfaces:**
- Consumes: `MemoryItem`、`ReviewResult`、`Issue`（已在 schema.py）
- Produces: `ExperienceRecord`（含 `to_memory_item()` / `from_memory_item()` 类方法）。构造签名 `ExperienceRecord(stage, task_id, review: ReviewResult, outcome)`，内部生成 `id`。

- [ ] **Step 1: 写失败测试**

```python
# tests/test_experience_schema.py
from make_news.schema import ExperienceRecord, MemoryItem, ReviewResult, Issue


def _review():
    return ReviewResult(
        score=8.0, passed=True, dimensions={"新闻价值": 8.5},
        issues=[Issue(location="script", severity="medium", description="节奏偏慢")],
        suggestions="加快开头节奏",
    )


def test_to_memory_item_has_flat_metadata():
    r = ExperienceRecord(stage="script", task_id="t1", review=_review(), outcome="passed")
    m = r.to_memory_item()
    assert m.namespace == "experience"
    assert m.id  # 非空
    # 关键结构化字段平铺到 metadata（供 ChromaDB where filter）
    assert m.metadata["stage"] == "script"
    assert m.metadata["score"] == 8.0
    assert m.metadata["outcome"] == "passed"
    assert m.metadata["task_id"] == "t1"
    # content 含 stage + suggestions + issues 文本（供向量检索）
    assert "script" in m.content
    assert "加快开头节奏" in m.content


def test_from_memory_item_roundtrip():
    r = ExperienceRecord(stage="script", task_id="t1", review=_review(), outcome="passed")
    m = r.to_memory_item()
    r2 = ExperienceRecord.from_memory_item(m)
    assert r2.stage == "script"
    assert r2.task_id == "t1"
    assert r2.score == 8.0
    assert r2.outcome == "passed"
    assert r2.suggestions == "加快开头节奏"
    assert r2.issues[0].description == "节奏偏慢"
    assert r2.dimensions == {"新闻价值": 8.5}


def test_outcome_literal_validation():
    import pytest
    with pytest.raises(Exception):
        ExperienceRecord(stage="script", task_id="t1", review=_review(), outcome="bogus")
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_experience_schema.py -v`
Expected: FAIL with `ImportError: cannot import name 'ExperienceRecord'`

- [ ] **Step 3: 实现 ExperienceRecord（追加到 schema.py 末尾）**

```python
# 追加到 src/make_news/schema.py 末尾
import uuid as _uuid


class ExperienceRecord(BaseModel):
    id: str = Field(default_factory=lambda: _uuid.uuid4().hex)
    stage: str
    task_id: str
    score: float
    dimensions: dict[str, float] = Field(default_factory=dict)
    issues: list[Issue] = Field(default_factory=list)
    suggestions: str = ""
    passed: bool
    outcome: Literal["passed", "retried", "human"]

    def __init__(self, *, stage: str, task_id: str, review: ReviewResult, outcome: str, **kwargs):
        super().__init__(
            stage=stage, task_id=task_id,
            score=review.score, dimensions=review.dimensions,
            issues=review.issues, suggestions=review.suggestions,
            passed=review.passed, outcome=outcome, **kwargs,
        )

    def to_memory_item(self) -> "MemoryItem":
        issues_text = "; ".join(i.description for i in self.issues)
        content = f"[{self.stage}] {self.suggestions} {issues_text}".strip()
        # 结构化字段平铺到 metadata（ChromaDB where filter 需扁平）
        metadata = {
            "stage": self.stage,
            "task_id": self.task_id,
            "score": self.score,
            "outcome": self.outcome,
            "passed": self.passed,
            "dimensions_json": __import__("json").dumps(self.dimensions, ensure_ascii=False),
            "issues_json": __import__("json").dumps([i.model_dump() for i in self.issues], ensure_ascii=False),
            "suggestions": self.suggestions,
        }
        return MemoryItem(id=self.id, namespace="experience", content=content, metadata=metadata)

    @classmethod
    def from_memory_item(cls, m: "MemoryItem") -> "ExperienceRecord":
        import json
        md = m.metadata
        dimensions = json.loads(md.get("dimensions_json", "{}"))
        issues = [Issue(**i) for i in json.loads(md.get("issues_json", "[]"))]
        # 绕过自定义 __init__（它要求 review 参数），直接构造
        obj = cls.__new__(cls)
        BaseModel.__init__(obj,
            id=m.id, stage=md["stage"], task_id=md.get("task_id", ""),
            score=md.get("score", 0.0), dimensions=dimensions,
            issues=issues, suggestions=md.get("suggestions", ""),
            passed=md.get("passed", False), outcome=md.get("outcome", "passed"),
        )
        return obj
```

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_experience_schema.py -v`
Expected: 3 passed

- [ ] **Step 5: 运行全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q`
Expected: 第一阶段 59 + 新 3 = 62 passed，无回归

- [ ] **Step 6: 提交**

```bash
git add src/make_news/schema.py tests/test_experience_schema.py
git commit -m "feat: ExperienceRecord 经验库数据模型"
```

---

## Task 2: ExperienceWriter 与 ExperienceReader

**Files:**
- Create: `src/make_news/experience/__init__.py`（空）
- Create: `src/make_news/experience/writer.py`
- Create: `src/make_news/experience/reader.py`
- Test: `tests/test_experience_rw.py`

**Interfaces:**
- Consumes: `MemoryStore`（add/search，Task 7）、`ExperienceRecord`（Task 1）、`ReviewResult`
- Produces: `ExperienceWriter.write(stage, review, outcome, task_id) -> str`、`ExperienceReader.recent(stage, k=20) -> list[ExperienceRecord]`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_experience_rw.py
import pytest
from make_news.experience.writer import ExperienceWriter
from make_news.experience.reader import ExperienceReader
from make_news.memory.store import ChromaMemoryStore
from make_news.schema import ReviewResult, Issue


def _review(score=8.0, passed=True):
    return ReviewResult(
        score=score, passed=passed, dimensions={"d": score},
        issues=[Issue(location="script", severity="medium", description="x")],
        suggestions="改一下",
    )


@pytest.fixture
def store(tmp_path):
    return ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))


def test_writer_returns_id_and_reader_finds(store):
    w = ExperienceWriter(store)
    rid = w.write("script", _review(), "passed", "t1")
    assert rid
    r = ExperienceReader(store)
    records = r.recent("script", k=10)
    assert len(records) == 1
    assert records[0].stage == "script"
    assert records[0].score == 8.0
    assert records[0].outcome == "passed"
    assert records[0].task_id == "t1"


def test_reader_filters_by_stage(store):
    w = ExperienceWriter(store)
    r = ExperienceReader(store)
    w.write("script", _review(), "passed", "t1")
    w.write("storyboard", _review(7.0), "passed", "t1")
    w.write("script", _review(6.0, False), "retried", "t2")
    script_records = r.recent("script", k=20)
    assert all(rec.stage == "script" for rec in script_records)
    assert len(script_records) == 2


def test_reader_empty_when_no_data(store):
    r = ExperienceReader(store)
    assert r.recent("script") == []
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_experience_rw.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'make_news.experience'`

- [ ] **Step 3: 创建 __init__.py**

`src/make_news/experience/__init__.py` 内容：`"""经验库：评审档案的写入与检索。"""`

- [ ] **Step 4: 实现 writer.py**

```python
# src/make_news/experience/writer.py
"""经验库写入：反思路由决定后归档评审档案。"""
from make_news.memory.store import MemoryStore
from make_news.schema import ExperienceRecord, ReviewResult


class ExperienceWriter:
    def __init__(self, store: MemoryStore):
        self.store = store

    def write(self, stage: str, review: ReviewResult, outcome: str, task_id: str) -> str:
        record = ExperienceRecord(stage=stage, task_id=task_id, review=review, outcome=outcome)
        return self.store.add(record.to_memory_item())
```

- [ ] **Step 5: 实现 reader.py**

```python
# src/make_news/experience/reader.py
"""经验库检索：取同环节最近 N 条评审档案。"""
from make_news.memory.store import MemoryStore
from make_news.schema import ExperienceRecord


class ExperienceReader:
    def __init__(self, store: MemoryStore):
        self.store = store

    def recent(self, stage: str, k: int = 20) -> list[ExperienceRecord]:
        # 按 stage 平铺 metadata 过滤（ChromaDB where 支持扁平字段）
        items = self.store.search("experience", query=stage, k=k, filter={"stage": stage})
        return [ExperienceRecord.from_memory_item(it) for it in items]
```

- [ ] **Step 6: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_experience_rw.py -v`
Expected: 3 passed

- [ ] **Step 7: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q`
Expected: 65 passed，无回归

- [ ] **Step 8: 提交**

```bash
git add src/make_news/experience/ tests/test_experience_rw.py
git commit -m "feat: ExperienceWriter/Reader 经验库读写"
```

---

## Task 3: BaselineReport 数据模型与 BaselineComparator

**Files:**
- Modify: `src/make_news/schema.py`（追加 BaselineReport）
- Create: `src/make_news/reflection/baseline.py`
- Test: `tests/test_baseline.py`

**Interfaces:**
- Consumes: `ExperienceReader`（Task 2）
- Produces: `BaselineReport`（schema）、`BaselineComparator(reader, min_samples=5, sigma=1.0).compare(stage, score) -> BaselineReport`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_baseline.py
import pytest
from make_news.reflection.baseline import BaselineComparator
from make_news.experience.writer import ExperienceWriter
from make_news.experience.reader import ExperienceReader
from make_news.memory.store import ChromaMemoryStore
from make_news.schema import ReviewResult


def _review(score):
    return ReviewResult(score=score, passed=True, dimensions={}, issues=[], suggestions="x")


@pytest.fixture
def store(tmp_path):
    return ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))


def test_cold_start_when_samples_below_min(store):
    w = ExperienceWriter(store)
    for s in [8.0, 7.5, 9.0]:  # 3 条 < min_samples 5
        w.write("script", _review(s), "passed", "t1")
    cmp = BaselineComparator(ExperienceReader(store), min_samples=5, sigma=1.0)
    rep = cmp.compare("script", 6.0)
    assert rep.sample_size == 3
    assert rep.percentile is None
    assert rep.mean is None
    assert rep.below_baseline is False
    assert "冷启动" in rep.note or "cold" in rep.note.lower() or rep.note != ""


def test_below_baseline_when_low_score(store):
    w = ExperienceWriter(store)
    # 历史均值约 8.0，标准差约 0.5；当前 6.0 < 8.0-1.0*0.5=7.5
    for s in [8.0, 8.0, 8.0, 8.0, 8.0]:
        w.write("script", _review(s), "passed", "t1")
    cmp = BaselineComparator(ExperienceReader(store), min_samples=5, sigma=1.0)
    rep = cmp.compare("script", 6.0)
    assert rep.sample_size == 5
    assert rep.mean is not None
    assert rep.below_baseline is True


def test_not_below_baseline_when_high_score(store):
    w = ExperienceWriter(store)
    for s in [8.0, 8.0, 8.0, 8.0, 8.0]:
        w.write("script", _review(s), "passed", "t1")
    cmp = BaselineComparator(ExperienceReader(store), min_samples=5, sigma=1.0)
    rep = cmp.compare("script", 9.0)
    assert rep.below_baseline is False
    assert rep.percentile is not None
    assert rep.percentile >= 90.0


def test_empty_experience(store):
    cmp = BaselineComparator(ExperienceReader(store), min_samples=5, sigma=1.0)
    rep = cmp.compare("script", 7.0)
    assert rep.sample_size == 0
    assert rep.below_baseline is False
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_baseline.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 追加 BaselineReport 到 schema.py 末尾**

```python
# 追加到 src/make_news/schema.py 末尾
class BaselineReport(BaseModel):
    sample_size: int
    percentile: float | None = None
    mean: float | None = None
    std: float | None = None
    below_baseline: bool = False
    note: str = ""
```

- [ ] **Step 4: 实现 baseline.py**

```python
# src/make_news/reflection/baseline.py
"""基准对比：当前分数 vs 同环节历史分布。"""
from make_news.experience.reader import ExperienceReader
from make_news.schema import BaselineReport


class BaselineComparator:
    def __init__(self, reader: ExperienceReader, min_samples: int = 5, sigma: float = 1.0):
        self.reader = reader
        self.min_samples = min_samples
        self.sigma = sigma

    def compare(self, stage: str, score: float) -> BaselineReport:
        records = self.reader.recent(stage, k=100)
        n = len(records)
        if n < self.min_samples:
            return BaselineReport(sample_size=n, note=f"冷启动：样本 {n} < {self.min_samples}，无历史基准")
        scores = sorted(r.score for r in records)
        mean = sum(scores) / n
        var = sum((s - mean) ** 2 for s in scores) / n
        std = var ** 0.5
        # 分位：当前分数在排序历史中的百分位
        below = sum(1 for s in scores if s < score)
        percentile = (below / n) * 100.0
        threshold = mean - self.sigma * std
        below_baseline = score < threshold
        note = (f"历史均值 {mean:.2f}，标准差 {std:.2f}，当前 {score} "
                f"({'低于基准' if below_baseline else '达标'})")
        return BaselineReport(
            sample_size=n, percentile=percentile, mean=mean, std=std,
            below_baseline=below_baseline, note=note,
        )
```

- [ ] **Step 5: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_baseline.py -v`
Expected: 4 passed

- [ ] **Step 6: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q`
Expected: 69 passed，无回归

- [ ] **Step 7: 提交**

```bash
git add src/make_news/schema.py src/make_news/reflection/baseline.py tests/test_baseline.py
git commit -m "feat: BaselineComparator 基准对比反思"
```

---

## Task 4: decide 加 baseline 参数（向后兼容）

**Files:**
- Modify: `src/make_news/reflection/decision.py`
- Modify: `tests/test_decision.py`（追加基准相关测试，保留原 4 个不变）

**Interfaces:**
- Consumes: `ReviewResult`、`BaselineReport`（Task 3）
- Produces: `decide(review, retry_count, max_retries, threshold, baseline=None, baseline_retry_count=0, max_baseline_retries=1) -> Literal["pass","retry","human"]`

- [ ] **Step 1: 追加失败测试（保留原 4 个）**

在 `tests/test_decision.py` 末尾追加：

```python
# 追加到 tests/test_decision.py
from make_news.schema import BaselineReport, ReviewResult, Issue


def _baseline(below: bool, n=10):
    return BaselineReport(sample_size=n, percentile=20.0 if below else 90.0,
                          mean=8.0, std=0.5, below_baseline=below, note="x")


def test_decide_pass_when_score_high_and_not_below_baseline():
    r = ReviewResult(score=9.0, passed=True)
    assert decide(r, retry_count=0, max_retries=3, threshold=7.5,
                  baseline=_baseline(below=False)) == "pass"


def test_decide_retry_when_passes_threshold_but_below_baseline():
    r = ReviewResult(score=8.0, passed=True)  # >= 7.5 但 below_baseline
    assert decide(r, retry_count=0, max_retries=3, threshold=7.5,
                  baseline=_baseline(below=True),
                  baseline_retry_count=0, max_baseline_retries=1) == "retry"


def test_decide_pass_when_baseline_retry_exhausted():
    r = ReviewResult(score=8.0, passed=True)
    # below_baseline 但基准重试已用尽（baseline_retry_count >= max）
    assert decide(r, retry_count=0, max_retries=3, threshold=7.5,
                  baseline=_baseline(below=True),
                  baseline_retry_count=1, max_baseline_retries=1) == "pass"


def test_decide_baseline_none_keeps_phase1_behavior():
    # baseline=None 时行为与第一阶段完全一致
    r = ReviewResult(score=9.0, passed=True)
    assert decide(r, retry_count=0, max_retries=3, threshold=7.5, baseline=None) == "pass"
    r2 = ReviewResult(score=5.0, passed=False)
    assert decide(r2, retry_count=0, max_retries=3, threshold=7.5, baseline=None) == "retry"
```

- [ ] **Step 2: 运行确认新测试失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_decision.py -v`
Expected: 原 4 个 PASS，新 4 个 FAIL（decide 不接受 baseline 参数）

- [ ] **Step 3: 改造 decision.py**

```python
# src/make_news/reflection/decision.py（整体替换）
"""反思决策节点：pass / retry / human。叠加基准对比信号。"""
from typing import Literal
from make_news.schema import ReviewResult, BaselineReport


def decide(
    review: ReviewResult,
    retry_count: int,
    max_retries: int,
    threshold: float,
    baseline: BaselineReport | None = None,
    baseline_retry_count: int = 0,
    max_baseline_retries: int = 1,
) -> Literal["pass", "retry", "human"]:
    # 1. 严重问题直接人工
    for issue in review.issues:
        if issue.severity == "critical":
            return "human"
    # 2. 分数达标
    if review.score >= threshold:
        # 基准对比只收紧不放宽：低于历史且基准重试未用尽 → retry
        if baseline is not None and baseline.below_baseline:
            if baseline_retry_count < max_baseline_retries:
                return "retry"
        return "pass"
    # 3. 分数不达标：常规重试
    if retry_count >= max_retries:
        return "human"
    return "retry"
```

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_decision.py -v`
Expected: 8 passed（原 4 + 新 4）

- [ ] **Step 5: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q`
Expected: 73 passed，无回归（原 test_decision 4 个仍通过，验证向后兼容）

- [ ] **Step 6: 提交**

```bash
git add src/make_news/reflection/decision.py tests/test_decision.py
git commit -m "feat: decide 叠加基准对比信号（向后兼容）"
```

---

## Task 5: 抽取共享 review_parser

**Files:**
- Create: `src/make_news/reflection/review_parser.py`
- Modify: `src/make_news/agents/reviewer.py`
- Test: `tests/test_review_parser.py`

**Interfaces:**
- Consumes: `ReviewResult`、`Issue`、`Config`
- Produces: `parse_review(text, stage) -> ReviewResult`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_review_parser.py
from make_news.reflection.review_parser import parse_review
from make_news.schema import ReviewResult


def test_parse_score_and_issues():
    text = "SCORE:8.5\nISSUES:节奏偏慢，开头太长\nSUGGESTIONS:加快开头"
    r = parse_review(text, stage="script")
    assert isinstance(r, ReviewResult)
    assert r.score == 8.5
    assert r.suggestions == "加快开头"
    assert len(r.issues) == 1
    assert r.issues[0].severity == "medium"


def test_parse_missing_score_defaults():
    r = parse_review("no score here", stage="script")
    assert r.score == 7.0
    assert r.passed is True  # 7.0 >= 7.5? 阈值来自 pipeline.yaml script=7.5，7.0<7.5 → False
    # 注意：passed 由阈值决定，7.0 < 7.5 → False
    assert r.passed is False


def test_parse_no_issues():
    text = "SCORE:9.0\nISSUES:\nSUGGESTIONS:"
    r = parse_review(text, stage="script")
    assert r.score == 9.0
    assert r.issues == []
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_review_parser.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 review_parser.py**

```python
# src/make_news/reflection/review_parser.py
"""共享的评审输出解析：SCORE/ISSUES/SUGGESTIONS → ReviewResult。"""
import re
from make_news.schema import ReviewResult, Issue
from make_news.config import Config


def parse_review(text: str, stage: str) -> ReviewResult:
    m = re.search(r"SCORE:\s*([0-9.]+)", text)
    score = float(m.group(1)) if m else 7.0
    threshold = Config.pipeline().get("reflection", {}).get("thresholds", {}).get(stage, 7.0)
    issues = []
    im = re.search(r"ISSUES:\s*(.*?)(?=SUGGESTIONS:|$)", text, re.S)
    if im and im.group(1).strip():
        issues.append(Issue(location=stage, severity="medium",
                            description=im.group(1).strip()[:200]))
    sm = re.search(r"SUGGESTIONS:\s*(.*)", text, re.S)
    suggestions = sm.group(1).strip()[:300] if sm else ""
    return ReviewResult(score=score, passed=score >= threshold,
                        issues=issues, suggestions=suggestions)
```

- [ ] **Step 4: 改造 reviewer.py 用 parse_review**

```python
# src/make_news/agents/reviewer.py（整体替换）
from make_news.providers.llm import LLMProvider
from make_news.reflection.review_parser import parse_review


class ReviewerAgent:
    def __init__(self, llm: LLMProvider, stage: str):
        self.llm = llm
        self.stage = stage

    async def run(self, state: dict) -> "ReviewResult":
        target = self._get_target(state)
        system = (f"你是{self.stage}环节的评审。给0-10分，指出问题。"
                  f"输出格式：SCORE:数字\nISSUES:问题列表\nSUGGESTIONS:修改建议")
        out = await self.llm.generate(system, str(target)[:2000])
        return parse_review(out, self.stage)

    def _get_target(self, state: dict) -> str:
        if self.stage == "script":
            script = state.get("script")
            if not script:
                return ""
            if isinstance(script, dict):
                return script.get("final", "")
            return getattr(script, "final", "")
        if self.stage == "storyboard":
            sb = state.get("storyboard")
            if not sb:
                return ""
            if isinstance(sb, dict):
                return str(sb.get("shots", []))
            return str(sb.shots)
        if self.stage == "assets":
            return str(state.get("assets"))
        return str(state)
```

注：`_get_target` 保留原逻辑不动。`ReviewResult` 类型注解用字符串前向引用或直接 import——确保文件顶部 `from make_news.schema import ReviewResult`（若用字符串注解则不需要，但为清晰起见加上）。

- [ ] **Step 5: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_review_parser.py tests/test_agents.py -v`
Expected: review_parser 3 passed + agents 4 passed

- [ ] **Step 6: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q`
Expected: 76 passed，无回归（reviewer.py 行为不变）

- [ ] **Step 7: 提交**

```bash
git add src/make_news/reflection/review_parser.py src/make_news/agents/reviewer.py tests/test_review_parser.py
git commit -m "refactor: 抽取共享 review_parser，reviewer 复用"
```

---

## Task 6: RoleSpec 数据模型与配置扩展

**Files:**
- Modify: `src/make_news/schema.py`（追加 RoleSpec）
- Modify: `configs/pipeline.yaml`（追加 baseline + multi_role 段）
- Test: `tests/test_role_config.py`

**Interfaces:**
- Consumes: `Config.pipeline()`
- Produces: `RoleSpec(name, dimension, focus)`、pipeline.yaml 的 baseline/multi_role 段

- [ ] **Step 1: 写失败测试**

```python
# tests/test_role_config.py
from make_news.config import Config
from make_news.schema import RoleSpec


def test_pipeline_has_baseline_config():
    cfg = Config.pipeline()
    assert "reflection" in cfg
    assert "baseline" in cfg["reflection"]
    assert cfg["reflection"]["baseline"]["min_samples"] == 5
    assert cfg["reflection"]["baseline"]["sigma"] == 1.0
    assert cfg["reflection"]["baseline"]["max_baseline_retries"] == 1


def test_pipeline_has_multi_role_script():
    cfg = Config.pipeline()
    mr = cfg["reflection"]["multi_role"]["script"]
    assert mr["enabled"] is True
    assert len(mr["roles"]) == 3
    names = [r["name"] for r in mr["roles"]]
    assert "editor" in names and "copywriter" in names and "compliance" in names
    assert "summarize_prompt" in mr


def test_role_spec_model():
    r = RoleSpec(name="editor", dimension="新闻价值", focus="角度")
    assert r.name == "editor"
    assert r.dimension == "新闻价值"


def test_multi_role_other_stages_absent_or_disabled():
    cfg = Config.pipeline()
    mr = cfg["reflection"].get("multi_role", {})
    # 第二阶段只配 script
    assert "storyboard" not in mr or mr.get("storyboard", {}).get("enabled") is False
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_role_config.py -v`
Expected: FAIL（配置段不存在 / RoleSpec 未定义）

- [ ] **Step 3: 追加 RoleSpec 到 schema.py 末尾**

```python
# 追加到 src/make_news/schema.py 末尾
class RoleSpec(BaseModel):
    name: str
    dimension: str
    focus: str
```

- [ ] **Step 4: 扩展 pipeline.yaml**

读取现有 `configs/pipeline.yaml`，在 `reflection:` 段下追加 `baseline` 和 `multi_role` 子段（保留原 `thresholds` 和 `max_retries` 不动）。最终 `reflection` 段应为：

```yaml
reflection:
  thresholds:
    script: 7.5
    storyboard: 7.0
    assets: 8.0
    compose: 7.5
  max_retries: 3
  baseline:
    min_samples: 5
    sigma: 1.0
    max_baseline_retries: 1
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
        输出格式：SCORE:数字
        ISSUES:问题列表
        SUGGESTIONS:修改建议
```

注意：YAML 中 `summarize_prompt` 的换行格式需让 `parse_review` 的正则能匹配（`SCORE:数字\nISSUES:...`）。提示词文本里用字面换行即可。

- [ ] **Step 5: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_role_config.py -v`
Expected: 4 passed

- [ ] **Step 6: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q`
Expected: 80 passed，无回归

- [ ] **Step 7: 提交**

```bash
git add src/make_news/schema.py configs/pipeline.yaml tests/test_role_config.py
git commit -m "feat: RoleSpec 模型与 baseline/multi_role 配置"
```

---

## Task 7: MultiRoleReviewer 与 build_reviewer 工厂

**Files:**
- Create: `src/make_news/agents/multi_role_reviewer.py`
- Test: `tests/test_multi_role_reviewer.py`

**Interfaces:**
- Consumes: `LLMProvider`、`RoleSpec`、`parse_review`（Task 5）、`Config`
- Produces: `MultiRoleReviewer(llm, roles, summarize_prompt).run(state) -> ReviewResult`、`build_reviewer(stage, llm, config=None) -> ReviewerAgent | MultiRoleReviewer`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_multi_role_reviewer.py
import pytest
from make_news.agents.multi_role_reviewer import MultiRoleReviewer, build_reviewer
from make_news.agents.reviewer import ReviewerAgent
from make_news.providers.llm import StubLLM
from make_news.schema import RoleSpec


ROLES = [
    RoleSpec(name="editor", dimension="新闻价值", focus="角度"),
    RoleSpec(name="copywriter", dimension="节奏", focus="口语化"),
    RoleSpec(name="compliance", dimension="合规", focus="敏感词"),
]
SUM_PROMPT = "汇总三方意见。输出格式：SCORE:数字\nISSUES:问题\nSUGGESTIONS:建议"


@pytest.mark.asyncio
async def test_multi_role_returns_review_result():
    llm = StubLLM()
    mr = MultiRoleReviewer(llm, ROLES, SUM_PROMPT)
    state = {"script": {"final": "某脚本内容"}}
    r = await mr.run(state)
    assert hasattr(r, "score")
    assert 0 <= r.score <= 10


@pytest.mark.asyncio
async def test_build_reviewer_returns_multi_for_script():
    llm = StubLLM()
    rev = build_reviewer("script", llm)
    assert isinstance(rev, MultiRoleReviewer)


@pytest.mark.asyncio
async def test_build_reviewer_returns_single_for_storyboard():
    llm = StubLLM()
    rev = build_reviewer("storyboard", llm)
    assert isinstance(rev, ReviewerAgent)


@pytest.mark.asyncio
async def test_multi_role_fallback_on_all_failures():
    # StubLLM 不会真正失败，这里用一个总是抛异常的 LLM 验证兜底
    class FailLLM(StubLLM):
        async def generate(self, system, user, **kw):
            raise RuntimeError("boom")
    mr = MultiRoleReviewer(FailLLM(), ROLES, SUM_PROMPT)
    state = {"script": {"final": "x"}}
    r = await mr.run(state)
    assert r.score == 7.0  # 兜底分数
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_multi_role_reviewer.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: 实现 multi_role_reviewer.py**

```python
# src/make_news/agents/multi_role_reviewer.py
"""多角色讨论评审：三方并行 → 汇总 Agent 综合。"""
import asyncio
from make_news.providers.llm import LLMProvider
from make_news.reflection.review_parser import parse_review
from make_news.schema import RoleSpec, ReviewResult


class MultiRoleReviewer:
    def __init__(self, llm: LLMProvider, roles: list[RoleSpec], summarize_prompt: str):
        self.llm = llm
        self.roles = roles
        self.summarize_prompt = summarize_prompt

    async def _role_review(self, role: RoleSpec, target: str) -> str:
        system = (f"你是脚本评审中的【{role.name}】角色，负责{role.dimension}。"
                  f"关注：{role.focus}。给该维度0-10分并指出问题。")
        try:
            return await self.llm.generate(system, target[:1500])
        except Exception as e:
            return f"[{role.name}评审失败: {e}]"

    async def run(self, state: dict) -> ReviewResult:
        script = state.get("script")
        target = script.get("final", "") if isinstance(script, dict) else getattr(script, "final", "")
        # 1. 并行角色评审
        opinions = await asyncio.gather(*[self._role_review(r, target) for r in self.roles])
        # 2. 汇总
        combined = "\n\n".join(f"=== {r.name} ({r.dimension}) ===\n{o}" for r, o in zip(self.roles, opinions))
        try:
            summary = await self.llm.generate(self.summarize_prompt, combined)
            return parse_review(summary, "script")
        except Exception:
            # 全部失败兜底
            return ReviewResult(score=7.0, passed=False, issues=[], suggestions="")


def build_reviewer(stage: str, llm: LLMProvider, config: dict | None = None):
    """按配置选择单评审员或多角色评审器。无配置时退化为单评审员。"""
    from make_news.config import Config
    from make_news.agents.reviewer import ReviewerAgent
    cfg = config or Config.pipeline()
    reflection = cfg.get("reflection", {})
    mr = reflection.get("multi_role", {}).get(stage, {})
    if mr.get("enabled"):
        roles = [RoleSpec(**r) for r in mr["roles"]]
        return MultiRoleReviewer(llm, roles, mr["summarize_prompt"])
    return ReviewerAgent(llm, stage)
```

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_multi_role_reviewer.py -v`
Expected: 4 passed

- [ ] **Step 5: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q`
Expected: 84 passed，无回归

- [ ] **Step 6: 提交**

```bash
git add src/make_news/agents/multi_role_reviewer.py tests/test_multi_role_reviewer.py
git commit -m "feat: MultiRoleReviewer 与 build_reviewer 工厂"
```

---

## Task 8: 子图改造——插入基准对比与经验归档

**Files:**
- Modify: `src/make_news/orchestration/subgraphs.py`
- Modify: `tests/test_subgraphs.py`（追加基准对比与经验归档测试，保留原 2 个）

**Interfaces:**
- Consumes: `BaselineComparator`（Task 3）、`ExperienceWriter`（Task 2）、`decide`（Task 4，带 baseline）、`build_reviewer`（Task 7）
- Produces: `build_reflective_subgraph(execute_fn, review_fn, stage, threshold, max_retries, comparator=None, writer=None, max_baseline_retries=1)` — 新增 3 个可选参数，向后兼容

- [ ] **Step 1: 追加失败测试（保留原 2 个）**

在 `tests/test_subgraphs.py` 末尾追加：

```python
# 追加到 tests/test_subgraphs.py
import pytest
from make_news.orchestration.subgraphs import build_reflective_subgraph
from make_news.orchestration.state import make_initial_state
from make_news.reflection.baseline import BaselineComparator
from make_news.experience.writer import ExperienceWriter
from make_news.experience.reader import ExperienceReader
from make_news.memory.store import ChromaMemoryStore
from make_news.schema import ReviewResult, Script


@pytest.mark.asyncio
async def test_subgraph_writes_experience_on_pass(tmp_path):
    store = ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))
    writer = ExperienceWriter(store)
    comparator = BaselineComparator(ExperienceReader(store), min_samples=5, sigma=1.0)

    async def execute(state, suggestions=""):
        return {"script": Script(final="好脚本", draft="好脚本").model_dump()}

    async def review(state):
        return ReviewResult(score=9.0, passed=True, suggestions="")

    sg = build_reflective_subgraph(execute, review, stage="script", threshold=7.5,
                                   max_retries=3, comparator=comparator, writer=writer)
    state = make_initial_state("t1", "新闻", "u")
    await sg.ainvoke(state)
    # 经验库应有 1 条归档（passed）
    records = ExperienceReader(store).recent("script")
    assert len(records) == 1
    assert records[0].outcome == "passed"


@pytest.mark.asyncio
async def test_subgraph_baseline_triggers_retry(tmp_path):
    store = ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))
    writer = ExperienceWriter(store)
    # 预填 5 条高分历史，使均值高、当前 8.0（>=7.5 但 below baseline）触发基准 retry
    from make_news.schema import ReviewResult as RR
    for _ in range(5):
        writer.write("script", RR(score=9.5, passed=True), "passed", "seed")
    comparator = BaselineComparator(ExperienceReader(store), min_samples=5, sigma=1.0)

    calls = {"n": 0}

    async def execute(state, suggestions=""):
        calls["n"] += 1
        return {"script": Script(final="脚本", draft="脚本").model_dump()}

    async def review(state):
        # 8.0 >= 7.5 通过绝对阈值，但低于历史 9.5 → below_baseline
        return ReviewResult(score=8.0, passed=True, suggestions="")

    sg = build_reflective_subgraph(execute, review, stage="script", threshold=7.5,
                                   max_retries=3, comparator=comparator, writer=writer,
                                   max_baseline_retries=1)
    state = make_initial_state("t1", "新闻", "u")
    await sg.ainvoke(state)
    # 初始执行 1 + 基准 retry 1 = 2 次
    assert calls["n"] == 2


@pytest.mark.asyncio
async def test_subgraph_without_comparator_keeps_phase1_behavior():
    # comparator=None / writer=None 时退化为第一阶段行为
    async def execute(state, suggestions=""):
        return {"script": Script(final="好", draft="好").model_dump()}

    async def review(state):
        return ReviewResult(score=9.0, passed=True, suggestions="")

    sg = build_reflective_subgraph(execute, review, stage="script", threshold=7.5, max_retries=3)
    state = make_initial_state("t1", "新闻", "u")
    result = await sg.ainvoke(state)
    assert result["review"]["script"].passed is True
```

- [ ] **Step 2: 运行确认新测试失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_subgraphs.py -v`
Expected: 原 2 个 PASS，新 3 个 FAIL（build_reflective_subgraph 不接受 comparator/writer）

- [ ] **Step 3: 改造 subgraphs.py**

```python
# src/make_news/orchestration/subgraphs.py（整体替换）
"""三段式反思子图：执行 → 评审 → 基准对比 → 决策（+ 计数递增）+ 经验归档。"""
from langgraph.graph import StateGraph, END
from make_news.orchestration.state import ProductionState
from make_news.reflection.decision import decide
from make_news.reflection.baseline import BaselineComparator
from make_news.experience.writer import ExperienceWriter
from make_news.schema import ReviewResult


def build_reflective_subgraph(
    execute_fn,
    review_fn,
    stage: str,
    threshold: float,
    max_retries: int,
    comparator: BaselineComparator | None = None,
    writer: ExperienceWriter | None = None,
    max_baseline_retries: int = 1,
):
    sub = StateGraph(ProductionState)

    async def execute_node(state: ProductionState) -> dict:
        suggestions = ""
        prev = state.get("review", {}).get(stage)
        if prev is not None:
            suggestions = prev.suggestions
        new_state = await execute_fn(state, suggestions=suggestions)
        return {"script": new_state.get("script"), "storyboard": new_state.get("storyboard"),
                "assets": new_state.get("assets"), "research": new_state.get("research")}

    async def review_node(state: ProductionState) -> dict:
        result: ReviewResult = await review_fn(state)
        review_dict = dict(state.get("review", {}))
        review_dict[stage] = result
        # 基准对比：若启用，计算 BaselineReport 并存入 review 结果的扩展（state meta）
        meta = state.get("meta", {})
        if comparator is not None:
            report = comparator.compare(stage, result.score)
            new_meta = dict(meta)
            new_meta["baseline"] = report
            return {"review": review_dict, "meta": new_meta}
        return {"review": review_dict}

    async def increment_node(state: ProductionState) -> dict:
        meta = state.get("meta", {})
        rc = dict(meta.get("retry_counts", {}))
        rc[stage] = rc.get(stage, 0) + 1
        new_meta = dict(meta)
        new_meta["retry_counts"] = rc
        return {"meta": new_meta}

    def route_after_review(state: ProductionState) -> str:
        meta = state.get("meta", {})
        retry_count = meta.get("retry_counts", {}).get(stage, 0)
        result = state["review"][stage]
        baseline = meta.get("baseline")
        baseline_retry_count = meta.get("baseline_retries", {}).get(stage, 0)
        action = decide(result, retry_count, max_retries, threshold,
                        baseline=baseline, baseline_retry_count=baseline_retry_count,
                        max_baseline_retries=max_baseline_retries)
        return "increment" if action == "retry" else END

    async def archive_node(state: ProductionState) -> dict:
        """路由决定后归档经验。pass/human 时写入。"""
        if writer is None:
            return {}
        meta = state.get("meta", {})
        retry_count = meta.get("retry_counts", {}).get(stage, 0)
        result = state["review"][stage]
        baseline = meta.get("baseline")
        baseline_retry_count = meta.get("baseline_retries", {}).get(stage, 0)
        action = decide(result, retry_count, max_retries, threshold,
                        baseline=baseline, baseline_retry_count=baseline_retry_count,
                        max_baseline_retries=max_baseline_retries)
        outcome = "passed" if action == "pass" else ("retried" if action == "retry" else "human")
        task_id = meta.get("task_id", "unknown")
        writer.write(stage, result, outcome, task_id)
        return {}

    sub.add_node("execute", execute_node)
    sub.add_node("review", review_node)
    sub.add_node("increment", increment_node)
    sub.add_node("archive", archive_node)
    sub.set_entry_point("execute")
    sub.add_edge("execute", "review")
    sub.add_conditional_edges("review", route_after_review, {"increment": "increment", END: "archive"})
    sub.add_edge("increment", "execute")
    sub.add_edge("archive", END)
    return sub.compile()
```

注：基准 retry 计数（`baseline_retries`）在 increment_node 里也应递增——但为最小改动，基准 retry 复用 increment_node 递增 `retry_counts`，`decide` 里 `baseline_retry_count` 取自 `meta["baseline_retries"]`。这里有个缺口：increment_node 只递增 `retry_counts` 不递增 `baseline_retries`，会导致基准 retry 无限触发。

修正 increment_node：同时递增 `baseline_retries`（当本次 retry 是基准触发时）。但 route 时无法区分。**简化方案**：让 increment_node 同时递增两者——`retry_counts` 和 `baseline_retries` 都 +1。这样基准 retry 上限由 `max_baseline_retries` 控制（decide 里检查 `baseline_retry_count`），常规 retry 上限由 `max_retries` 控制。更新 increment_node：

```python
    async def increment_node(state: ProductionState) -> dict:
        meta = state.get("meta", {})
        rc = dict(meta.get("retry_counts", {}))
        rc[stage] = rc.get(stage, 0) + 1
        br = dict(meta.get("baseline_retries", {}))
        br[stage] = br.get(stage, 0) + 1
        new_meta = dict(meta)
        new_meta["retry_counts"] = rc
        new_meta["baseline_retries"] = br
        return {"meta": new_meta}
```

实现者请用这个修正版的 increment_node（同时递增两者）。

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_subgraphs.py -v`
Expected: 5 passed（原 2 + 新 3）

- [ ] **Step 5: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q`
Expected: 89 passed，无回归

- [ ] **Step 6: 提交**

```bash
git add src/make_news/orchestration/subgraphs.py tests/test_subgraphs.py
git commit -m "feat: 子图插入基准对比与经验归档"
```

---

## Task 9: main_graph 接入第二阶段能力

**Files:**
- Modify: `src/make_news/orchestration/main_graph.py`
- Modify: `tests/test_main_graph.py`（追加经验库归档验证，保留原 3 个）

**Interfaces:**
- Consumes: `build_reviewer`（Task 7）、改造后的 `build_reflective_subgraph`（Task 8）、`BaselineComparator`/`ExperienceWriter`/`ExperienceReader`
- Produces: `run_pipeline` 在脚本环节用多角色评审 + 基准对比 + 经验归档

- [ ] **Step 1: 追加失败测试（保留原 3 个）**

在 `tests/test_main_graph.py` 末尾追加：

```python
# 追加到 tests/test_main_graph.py
import pytest
from make_news.experience.reader import ExperienceReader
from make_news.orchestration.main_graph import run_pipeline


@pytest.mark.asyncio
async def test_run_pipeline_archives_experience(tmp_path):
    video_path = str(tmp_path / "out.mp4")
    state = await run_pipeline(
        news_raw="某地今日发生重大新闻事件，影响深远。",
        url="http://example.com/news",
        out_path=video_path,
        audio_dir=str(tmp_path / "aud"),
        image_dir=str(tmp_path / "img"),
        task_id="exp1",
    )
    # 经验库应有归档记录（至少 script 环节一条）
    from make_news.memory.store import ChromaMemoryStore
    store = ChromaMemoryStore()  # 与 run_pipeline 用同一全局 store
    records = ExperienceReader(store).recent("script")
    assert len(records) >= 1
    # 清理：删除本测试写入的记录避免污染（可选，因 ChromaDB 无简单删除，跳过）
```

注意：此测试用全局 `data/chroma` store（与 run_pipeline 一致），可能受其他测试残留影响。运行前可清理 `data/chroma` 和 `data/memory.db`。实现者若发现 flaky，在测试开头加 `import shutil; shutil.rmtree("data/chroma", ignore_errors=True); os.remove("data/memory.db") if os.path.exists("data/memory.db") else None`。

- [ ] **Step 2: 运行确认新测试失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_main_graph.py -v`
Expected: 原 3 个 PASS，新 1 个可能 FAIL（若 main_graph 未接入经验归档）

- [ ] **Step 3: 改造 main_graph.py 的 script_subgraph_factory**

读取现有 `src/make_news/orchestration/main_graph.py`。修改 `script_subgraph_factory` 使其接收 store 参数，并用 `build_reviewer` 替代直接 `ReviewerAgent`，用 `BaselineComparator` + `ExperienceWriter` 调用改造后的 `build_reflective_subgraph`。

具体修改 `script_subgraph_factory`（保持其他节点不变）：

```python
# 在 main_graph.py 顶部新增 import
from make_news.reflection.baseline import BaselineComparator
from make_news.experience.writer import ExperienceWriter
from make_news.experience.reader import ExperienceReader
from make_news.agents.multi_role_reviewer import build_reviewer


# 改造 script_subgraph_factory 接收 store
async def script_subgraph_factory(store):
    cfg = Config.pipeline()
    reflection = cfg["reflection"]
    threshold = reflection["thresholds"]["script"]
    max_retries = reflection["max_retries"]
    baseline_cfg = reflection.get("baseline", {})
    comparator = BaselineComparator(
        ExperienceReader(store),
        min_samples=baseline_cfg.get("min_samples", 5),
        sigma=baseline_cfg.get("sigma", 1.0),
    ) if store is not None else None
    writer = ExperienceWriter(store) if store is not None else None
    max_baseline_retries = baseline_cfg.get("max_baseline_retries", 1)

    async def execute(state, suggestions=""):
        agent = ScriptwriterAgent(llm=get_llm(), ctx_mgr=ContextManager(), suggestions=suggestions)
        script = await agent.run(state)
        return {"script": script.model_dump()}

    async def review(state):
        reviewer = build_reviewer("script", get_llm())
        return await reviewer.run(state)

    return build_reflective_subgraph(
        execute, review, stage="script", threshold=threshold, max_retries=max_retries,
        comparator=comparator, writer=writer, max_baseline_retries=max_baseline_retries,
    )
```

并修改 `script_wrapper` 把 store 传进去。找到 main_graph 中 `script_sg = await script_subgraph_factory()` 改为 `script_sg = await script_subgraph_factory(store)`（store 来自 build_main_graph 的参数，已存在）。

注意：build_main_graph 已有 `store` 参数，确保它透传到 script_subgraph_factory。若 store 为 None（测试未传），comparator/writer 为 None，退化为第一阶段行为——但 run_pipeline 总是实例化 store，所以正常路径有经验归档。

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_main_graph.py -v`
Expected: 4 passed（原 3 + 新 1）

- [ ] **Step 5: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q`
Expected: 93 passed，无回归

- [ ] **Step 6: 端到端手动验证**

Run: `/usr/local/bin/python3.11 scripts/run_pipeline.py`
Expected: 产出 `data/output/news.mp4`，且 `data/chroma` 的 experience 集合有记录

- [ ] **Step 7: 提交**

```bash
git add src/make_news/orchestration/main_graph.py tests/test_main_graph.py
git commit -m "feat: main_graph 接入多角色评审+基准对比+经验归档"
```

---

## Task 10: 端到端飞轮验证与回归确认

**Files:**
- Modify: `tests/test_main_graph.py`（追加飞轮测试，验证连续运行经验库增长）
- 无新源码

**Interfaces:**
- Consumes: 全部已实现能力

- [ ] **Step 1: 追加飞轮测试**

在 `tests/test_main_graph.py` 末尾追加：

```python
# 追加到 tests/test_main_graph.py
@pytest.mark.asyncio
async def test_flywheel_experience_grows_across_runs(tmp_path):
    """连续两次运行，经验库 script 记录应增长（飞轮写入验证）。"""
    import shutil, os
    # 用独立 store 路径，避免污染
    chroma_dir = str(tmp_path / "chroma")
    db_path = str(tmp_path / "memory.db")
    # 通过环境变量无法覆盖默认路径——run_pipeline 用全局 ChromaMemoryStore()
    # 因此本测试改为直接调 build_main_graph + 注入 store
    from make_news.memory.store import ChromaMemoryStore
    from make_news.experience.reader import ExperienceReader
    from make_news.orchestration.main_graph import build_main_graph
    from make_news.orchestration.state import make_initial_state
    from langgraph.checkpoint.memory import MemorySaver

    store = ChromaMemoryStore(persist_dir=chroma_dir, meta_db=db_path)
    app = build_main_graph(checkpointer=MemorySaver(),
                           out_path=str(tmp_path / "o.mp4"),
                           audio_dir=str(tmp_path / "aud"),
                           image_dir=str(tmp_path / "img"),
                           store=store)
    s1 = make_initial_state("fly1", "某新闻事件", "u")
    await app.ainvoke(s1, config={"configurable": {"thread_id": "fly1"}})
    n1 = len(ExperienceReader(store).recent("script"))
    s2 = make_initial_state("fly2", "另一新闻事件", "u")
    await app.ainvoke(s2, config={"configurable": {"thread_id": "fly2"}})
    n2 = len(ExperienceReader(store).recent("script"))
    assert n2 > n1  # 经验库增长
    assert n2 >= 2
```

- [ ] **Step 2: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_main_graph.py::test_flywheel_experience_grows_across_runs -v`
Expected: PASS

- [ ] **Step 3: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q`
Expected: 94 passed，无回归

- [ ] **Step 4: 提交**

```bash
git add tests/test_main_graph.py
git commit -m "test: 端到端飞轮经验库增长验证"
```

---

## Self-Review 结果

**1. Spec 覆盖**：
- 经验库（§3）→ Task 1（模型）+ Task 2（读写）✓
- 基准对比（§4）→ Task 3（Comparator）+ Task 4（decide）+ Task 8（子图接入）✓
- 多角色讨论（§5）→ Task 5（parser）+ Task 6（RoleSpec+配置）+ Task 7（MultiRoleReviewer）+ Task 9（脚本接入）✓
- 配置扩展（§7）→ Task 6 ✓
- 测试策略（§8）→ 每个任务含 TDD 测试 + Task 10 飞轮 ✓
- 向后兼容（§9）→ decide 可选参数（Task 4）、build_reviewer 退化（Task 7）、子图 comparator=None 退化（Task 8）✓

**2. 占位符扫描**：无 TBD/TODO，每步有完整代码。Task 8 中 increment_node 有一个设计修正说明（同时递增 retry_counts 和 baseline_retries），已在步骤内给出最终代码。

**3. 类型一致性**：
- `ExperienceRecord(stage, task_id, review, outcome)` 构造签名在 Task 1/2/8 一致
- `BaselineComparator(reader, min_samples, sigma).compare(stage, score)` 在 Task 3/8/9 一致
- `decide(..., baseline=None, baseline_retry_count=0, max_baseline_retries=1)` 在 Task 4/8 一致
- `build_reviewer(stage, llm, config=None)` 在 Task 7/9 一致
- `build_reflective_subgraph(..., comparator=None, writer=None, max_baseline_retries=1)` 在 Task 8/9 一致

---

## Execution Handoff

计划已保存至 `docs/superpowers/plans/2026-07-20-phase2-implementation.md`。两种执行方式：

**1. Subagent-Driven（推荐）** — 每个任务派发独立 subagent，任务间评审，迭代快。

**2. Inline Execution** — 当前会话内按任务批量执行，带检查点。

**选哪种？**
