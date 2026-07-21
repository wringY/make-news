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
