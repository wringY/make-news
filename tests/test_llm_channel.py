# tests/test_llm_channel.py
"""get_llm channel 接入：频道级模型选择覆盖维度。

验证设计文档 §4.2/§6 的 get_llm(channel) 契约：
- get_llm(channel="politics") 用合并配置的 llm.provider（覆盖 models.yaml default_provider）
- get_llm() 无参行为不变（向后兼容）
- get_llm(channel=None) 退化到 Config.models()
"""
import os
import pytest
from make_news.providers.llm import get_llm, StubLLM, ClaudeLLM


def _write_configs(monkeypatch, tmp_path, channels_yaml, models_yaml=None):
    """把临时 channels.yaml/models.yaml 写到 tmp_path/configs 并 patch _DEFAULT_DIR。

    config.py 在模块导入时捕获 _DEFAULT_DIR = os.environ.get(...)，
    故运行时改环境变量无效——直接 monkeypatch 模块属性。
    cached_config 用 lru_cache，需清缓存避免污染。
    """
    import make_news.config as cfgmod
    cfg_dir = tmp_path / "configs"
    cfg_dir.mkdir()
    (cfg_dir / "channels.yaml").write_text(channels_yaml, encoding="utf-8")
    if models_yaml is not None:
        (cfg_dir / "models.yaml").write_text(models_yaml, encoding="utf-8")
    (cfg_dir / "pipeline.yaml").write_text(
        "nodes: [collect]\nreflection:\n  thresholds:\n    script: 7.5\n  max_retries: 3\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(cfgmod, "_DEFAULT_DIR", str(cfg_dir))
    # 清 lru_cache，强制重读临时配置
    cfgmod.cached_config.cache_clear()


def _clear_env(monkeypatch):
    import make_news.config as cfgmod
    # 恢复默认目录并清缓存
    monkeypatch.setattr(cfgmod, "_DEFAULT_DIR", "configs")
    cfgmod.cached_config.cache_clear()


def test_get_llm_no_arg_backward_compatible():
    """get_llm() 无参：读 Config.models() 的 default_provider，行为不变。"""
    llm = get_llm()
    assert isinstance(llm, StubLLM)


def test_get_llm_channel_none_degrades():
    """get_llm(channel=None) 退化到 Config.models()（与无参等价）。"""
    assert isinstance(get_llm(channel=None), StubLLM)


def test_get_llm_channel_uses_merged_provider(tmp_path, monkeypatch):
    """get_llm(channel="politics") 用合并配置的 llm.provider。

    构造临时 channels.yaml：default 用 stub，politics 覆盖 provider: claude。
    models.yaml 仍 default_provider: stub（无 channel 时是 stub）。
    预期：get_llm(channel="politics") 返回 ClaudeLLM（频道覆盖生效），
          get_llm() 无参仍是 StubLLM（models.yaml 未被改）。
    """
    channels_yaml = """
default:
  name: 默认频道
  llm:
    provider: stub
channels:
  politics:
    name: 时政频道
    llm:
      provider: claude
"""
    models_yaml = """
llm:
  default_provider: stub
  providers:
    stub:
      type: stub
    claude:
      type: claude
      model: claude-opus-4-8
      api_key_env: ANTHROPIC_API_KEY
"""
    _write_configs(monkeypatch, tmp_path, channels_yaml, models_yaml)
    try:
        # 频道覆盖：politics 选 claude
        llm_pol = get_llm(channel="politics")
        assert isinstance(llm_pol, ClaudeLLM), (
            f"channel=politics 应用合并配置 llm.provider=claude，got {type(llm_pol).__name__}"
        )
        # 无频道：回退 models.yaml default_provider=stub
        llm_none = get_llm()
        assert isinstance(llm_none, StubLLM)
        # default 频道：provider=stub
        llm_def = get_llm(channel="default")
        assert isinstance(llm_def, StubLLM)
    finally:
        _clear_env(monkeypatch)


def test_get_llm_channel_falls_back_to_default_provider(tmp_path, monkeypatch):
    """频道配置未设 llm.provider 时回退 models.yaml default_provider。

    构造 channels.yaml：default 无 llm 段，politics 也无 llm 段。
    合并后 llm 仅有 models.yaml 的 default_provider=stub。
    预期：get_llm(channel="politics") 回退到 default_provider=stub。
    """
    channels_yaml = """
default:
  name: 默认频道
channels:
  politics:
    name: 时政频道
"""
    models_yaml = """
llm:
  default_provider: stub
  providers:
    stub:
      type: stub
"""
    _write_configs(monkeypatch, tmp_path, channels_yaml, models_yaml)
    try:
        llm = get_llm(channel="politics")
        assert isinstance(llm, StubLLM)
    finally:
        _clear_env(monkeypatch)


def test_get_llm_config_arg_still_works():
    """config 显式传入（旧接口）仍工作，channel=None 时不覆盖。"""
    cfg = {"llm": {"default_provider": "stub", "providers": {"stub": {"type": "stub"}}}}
    assert isinstance(get_llm(config=cfg), StubLLM)


def test_get_llm_channel_overrides_config_arg(tmp_path, monkeypatch):
    """channel 优先于 config：channel 给定时忽略 config 参数。"""
    channels_yaml = """
default:
  name: 默认频道
  llm:
    provider: stub
channels:
  politics:
    name: 时政频道
    llm:
      provider: claude
"""
    models_yaml = """
llm:
  default_provider: stub
  providers:
    stub:
      type: stub
    claude:
      type: claude
      model: claude-opus-4-8
      api_key_env: ANTHROPIC_API_KEY
"""
    _write_configs(monkeypatch, tmp_path, channels_yaml, models_yaml)
    # 传一个指向 stub 的 config，但 channel=politics 应覆盖为 claude
    dummy_cfg = {"llm": {"default_provider": "stub", "providers": {"stub": {"type": "stub"}}}}
    try:
        llm = get_llm(config=dummy_cfg, channel="politics")
        assert isinstance(llm, ClaudeLLM), (
            f"channel 优先于 config，应为 ClaudeLLM，got {type(llm).__name__}"
        )
    finally:
        _clear_env(monkeypatch)
