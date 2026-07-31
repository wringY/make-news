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
