# tests/test_channel_manager.py
import pytest
from make_news.execution.channel_manager import ChannelManager


def test_list_channels_from_yaml():
    cm = ChannelManager()
    channels = cm.list_channels()
    assert "politics" in channels
    assert "tech" in channels


def test_is_registered():
    cm = ChannelManager()
    assert cm.is_registered("politics") is True
    assert cm.is_registered("nonexistent") is False


def test_memory_paths_channel_isolated():
    cm = ChannelManager(base_dir="data")
    paths = cm.memory_paths("politics")
    assert paths["chroma"] == "data/chroma_politics"
    assert paths["meta_db"] == "data/memory_politics.db"


def test_memory_paths_none_global():
    cm = ChannelManager(base_dir="data")
    paths = cm.memory_paths(None)
    assert paths["chroma"] == "data/chroma"
    assert paths["meta_db"] == "data/memory.db"


def test_checkpoint_dir_channel_isolated():
    cm = ChannelManager(base_dir="data")
    assert cm.checkpoint_dir("politics") == "data/checkpoints/politics"


def test_checkpoint_dir_none_global():
    cm = ChannelManager(base_dir="data")
    assert cm.checkpoint_dir(None) == "data/checkpoints"
