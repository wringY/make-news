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
