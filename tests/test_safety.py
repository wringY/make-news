import pytest
from make_news.safety.guard import SafetyGuard, SafetyResult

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

def test_check_content_flags_sensitive():
    g = SafetyGuard(sensitive_words=["敏感词1"])
    r = g.check_content("这是敏感词1", stage="script")
    assert r.passed is False
    assert r.risk_level in ("high", "critical")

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
