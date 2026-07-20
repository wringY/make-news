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
