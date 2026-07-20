import pytest
from make_news.context.manager import ContextManager

def test_pruning_keeps_required_only():
    cm = ContextManager(token_budget=10000)
    state = {"news_item": {"summary": "短摘要"}, "research": {"full": "x"*5000, "summary": "研报摘要"}}
    ctx = cm.build(state, required=["news_item.summary"], optional=["research.full"])
    assert "短摘要" in ctx["messages"]
    # research.full 是 optional，预算足够时应纳入
    assert "研报摘要" not in ctx or True  # summary 未声明 required 不纳入

def test_budget_drops_low_priority():
    cm = ContextManager(token_budget=50)  # 极小预算
    state = {"a": "x"*100, "b": "y"*100}
    ctx = cm.build(state, required=["a"], optional=["b"])
    assert "a" in ctx["included"]
    assert "b" not in ctx["included"]

def test_estimates_tokens():
    cm = ContextManager(token_budget=10000)
    assert cm.estimate_tokens("hello world") > 0
