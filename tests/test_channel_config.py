import pytest
from make_news.config import load_config


def test_channels_yaml_has_default():
    cfg = load_config("channels")
    assert "default" in cfg
    assert cfg["default"]["name"] == "默认频道"
    assert cfg["default"]["intro_caption"]["channel_name"] == "新闻频道"


def test_channels_yaml_has_named_channels():
    cfg = load_config("channels")
    assert "channels" in cfg
    assert "politics" in cfg["channels"]
    assert "tech" in cfg["channels"]
    assert cfg["channels"]["politics"]["name"] == "时政频道"


def test_channels_yaml_channel_overrides():
    cfg = load_config("channels")
    politics = cfg["channels"]["politics"]
    # politics 覆盖了 reflection.thresholds.script
    assert politics["reflection"]["thresholds"]["script"] == 8.0
    # politics 覆盖了 tts.voice
    assert politics["tts"]["voice"] == "zh-CN-YunxiNeural"


# 追加到 tests/test_channel_config.py
from make_news.config import load_channel, Config, _deep_merge


def test_deep_merge_dict_recursive():
    base = {"a": 1, "b": {"x": 1, "y": 2}}
    overlay = {"b": {"y": 99, "z": 3}, "c": 4}
    merged = _deep_merge(overlay, base)
    assert merged == {"a": 1, "b": {"x": 1, "y": 99, "z": 3}, "c": 4}


def test_deep_merge_list_overrides_not_concat():
    base = {"words": ["a", "b"]}
    overlay = {"words": ["c"]}
    merged = _deep_merge(overlay, base)
    assert merged["words"] == ["c"]  # list 直接覆盖


def test_load_channel_none_returns_global_pipeline():
    cfg = load_channel(None)
    # channel=None 退化为全局 pipeline.yaml
    assert "nodes" in cfg
    assert "reflection" in cfg


def test_load_channel_merges_channel_over_default_over_global():
    cfg = load_channel("politics")
    # politics 覆盖：reflection.thresholds.script=8.0
    assert cfg["reflection"]["thresholds"]["script"] == 8.0
    # politics 未覆盖的 default 项：intro_caption.channel_name
    # 注意：politics 也定义了 intro_caption.channel_name=时政要闻，覆盖 default
    assert cfg["intro_caption"]["channel_name"] == "时政要闻"
    # default 未覆盖的全局项：nodes（来自 pipeline.yaml）
    assert "nodes" in cfg
    # politics 覆盖 tts.voice
    assert cfg["tts"]["voice"] == "zh-CN-YunxiNeural"
    # politics 未覆盖的 default reflection.max_retries 保留
    assert cfg["reflection"]["max_retries"] == 3


def test_load_channel_unknown_falls_back_to_default():
    cfg = load_channel("nonexistent")
    # 未知频道回退 default
    assert cfg["intro_caption"]["channel_name"] == "新闻频道"
    assert cfg["reflection"]["thresholds"]["script"] == 7.5  # default


def test_load_channel_tech_partial_override():
    cfg = load_channel("tech")
    # tech 只覆盖 reflection.thresholds.script=7.0，其余 reflection 项来自 default
    assert cfg["reflection"]["thresholds"]["script"] == 7.0
    assert cfg["reflection"]["thresholds"]["storyboard"] == 7.0  # default


def test_config_pipeline_with_channel():
    cfg = Config.pipeline("politics")
    assert cfg["reflection"]["thresholds"]["script"] == 8.0


def test_config_pipeline_without_channel_unchanged():
    # 无参行为不变（向后兼容）
    cfg = Config.pipeline()
    assert "nodes" in cfg
