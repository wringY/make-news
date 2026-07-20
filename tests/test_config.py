from make_news.config import load_config

def test_load_models_config(tmp_path, monkeypatch):
    import make_news.config as cfg
    # 指向项目自带 configs
    cfg_root = "configs"
    c = load_config("models", configs_dir=cfg_root)
    assert "llm" in c
    assert "default_provider" in c["llm"]

def test_load_pipeline_config():
    from make_news.config import load_config
    c = load_config("pipeline")
    assert "nodes" in c
    assert "reflection" in c

def test_missing_config_raises(tmp_path):
    import pytest
    from make_news.config import load_config
    with pytest.raises(FileNotFoundError):
        load_config("nonexistent", configs_dir=str(tmp_path))
