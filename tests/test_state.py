from make_news.orchestration.state import ProductionState, make_initial_state

def test_make_initial_state():
    s = make_initial_state(task_id="t1", news_raw="原文", url="http://x")
    assert s["meta"]["task_id"] == "t1"
    assert s["news_item"]["raw"] == "原文"
    assert s["review"] == {}
    assert s["assets"]["images"] == []

def test_state_has_all_fields():
    s = make_initial_state(task_id="t1", news_raw="", url="")
    for key in ["news_item", "research", "script", "storyboard", "assets", "video", "review", "meta"]:
        assert key in s
