# 第四阶段子项目1：配置化运营（频道配置） 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 新建 channels.yaml（多频道 + default），Config 层加 load_channel 深度合并（频道→default→全局），run_pipeline 加 channel 参数，下游组件读合并配置，intro_caption 模板化。

**Architecture:** configs/channels.yaml 定义多频道；config.py 加 load_channel + _deep_merge + Config.pipeline(channel)；run_pipeline/build_main_graph 加 channel 参数，内部用 Config.pipeline(channel) 读合并配置传给下游（下游签名不变，靠 build_main_graph 传值）；intro_caption 读频道模板。向后兼容：channel=None 退化全局，channels.yaml 不存在回退全局。

**Tech Stack:** Python 3.11+、pydantic v2、pyyaml、pytest + pytest-asyncio。

## Global Constraints

- Python 版本：3.11+，所有测试用 `/usr/local/bin/python3.11 -m pytest ...` 运行
- 核心依赖：pydantic>=2.0、pyyaml（已在 pyproject 声明）
- state 是 dict 视图契约（Task 12 确立）
- 配置统一放 configs/ 目录，YAML 格式
- 提交粒度：每个任务结束提交一次，前缀 feat:/fix:/test:/chore:/refactor:
- 向后兼容：第一/二/三阶段全部测试须保持通过；`Config.pipeline()` 无参行为不变；`run_pipeline(channel=None)` 退化；channels.yaml 不存在时回退全局
- 深度合并语义：dict 递归合并，list/标量直接覆盖
- edge-tts 当前外部 503，端到端测试用 FakeTTS（生成静音 mp3）绕过

---

## File Structure

```
configs/
└── channels.yaml              # 新：多频道 + default 配置
src/make_news/
├── config.py                   # 改造：load_channel + _deep_merge + Config.pipeline(channel)
├── orchestration/
│   └── main_graph.py           # 改造：run_pipeline/build_main_graph 加 channel
├── safety/guard.py             # 改造：SafetyGuard 读合并敏感词（靠 build_main_graph 传值）
├── providers/
│   ├── llm.py                  # get_llm 已有 config 参数，build_main_graph 传合并配置
│   └── tts.py                  # get_tts 已有 config 参数，build_main_graph 传合并配置
└── skills/intro_caption.py     # 改造：读频道模板
scripts/
└── submit_pipeline.py          # 改造：加 --channel
tests/
├── test_channel_config.py      # 新（load_channel 合并）
└── (现有测试回归)
```

---

## Task 1: channels.yaml 配置文件

**Files:**
- Create: `configs/channels.yaml`
- Test: `tests/test_channel_config.py`（仅 channels.yaml 结构断言）

**Interfaces:**
- Consumes: 无
- Produces: `configs/channels.yaml`（default + channels.politics/tech）

- [ ] **Step 1: 写失败测试**

```python
# tests/test_channel_config.py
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
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_channel_config.py -v`
Expected: FAIL with `FileNotFoundError`（channels.yaml 不存在）

- [ ] **Step 3: 创建 channels.yaml**

```yaml
# configs/channels.yaml
default:
  name: 默认频道
  tone: 客观中立
  intro_caption:
    channel_name: 新闻频道
    template: 欢迎收看{channel}，今日关注：{topic}
  outro: 感谢收看，下期再见
  subtitle_style:
    font: 思源黑体
    color: white
  reflection:
    thresholds: { script: 7.5, storyboard: 7.0, assets: 8.0, compose: 7.5 }
    max_retries: 3
  tts:
    voice: zh-CN-XiaoxiaoNeural
  llm:
    provider: stub
  safety:
    sensitive_words: [敏感词1, 敏感词2]

channels:
  politics:
    name: 时政频道
    tone: 严肃权威
    intro_caption:
      channel_name: 时政要闻
      template: "{channel}为您播报，今日要闻：{topic}"
    reflection:
      thresholds: { script: 8.0 }
    tts:
      voice: zh-CN-YunxiNeural
  tech:
    name: 科技频道
    tone: 轻松前沿
    intro_caption:
      channel_name: 科技前沿
    reflection:
      thresholds: { script: 7.0 }
    tts:
      voice: zh-CN-XiaoyiNeural
```

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_channel_config.py -v`
Expected: 3 passed

- [ ] **Step 5: 提交**

```bash
git add configs/channels.yaml tests/test_channel_config.py
git commit -m "feat: channels.yaml 频道配置文件"
```

---

## Task 2: Config load_channel 与深度合并

**Files:**
- Modify: `src/make_news/config.py`
- Modify: `tests/test_channel_config.py`（追加 load_channel 测试）

**Interfaces:**
- Consumes: `load_config`（现有）
- Produces: `load_channel(channel=None) -> dict`、`_deep_merge(overlay, base) -> dict`、`Config.pipeline(channel=None) -> dict`

- [ ] **Step 1: 追加失败测试**

在 `tests/test_channel_config.py` 末尾追加：

```python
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
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_channel_config.py -v`
Expected: 前 3 个 PASS，新增 FAIL with `ImportError: cannot import name 'load_channel'`

- [ ] **Step 3: 改造 config.py**

读取现有 `src/make_news/config.py`。整体替换为：

```python
# src/make_news/config.py
"""配置加载。配置文件放 configs/ 目录。"""
import os
import yaml
from functools import lru_cache

_DEFAULT_DIR = os.environ.get("MAKE_NEWS_CONFIGS", "configs")


def load_config(name: str, configs_dir: str | None = None) -> dict:
    """加载 configs/<name>.yaml。"""
    base = configs_dir or _DEFAULT_DIR
    path = os.path.join(base, f"{name}.yaml")
    if not os.path.isfile(path):
        raise FileNotFoundError(f"配置文件不存在: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


@lru_cache(maxsize=8)
def cached_config(name: str) -> dict:
    return load_config(name)


def _safe_load(name: str) -> dict:
    """加载配置，文件不存在返回空 dict。"""
    try:
        return load_config(name)
    except FileNotFoundError:
        return {}


def _deep_merge(overlay: dict, base: dict) -> dict:
    """深度合并：overlay 覆盖 base，dict 递归合并，非 dict（标量/list）直接覆盖。"""
    result = dict(base)
    for k, v in overlay.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = _deep_merge(v, result[k])
        else:
            result[k] = v
    return result


def load_channel(channel: str | None = None) -> dict:
    """加载合并后的配置：频道 channels.yaml → default → pipeline.yaml 全局。

    channel=None 时返回 pipeline.yaml 全局（向后兼容）。
    """
    base = load_config("pipeline")
    channels_cfg = _safe_load("channels")
    if not channels_cfg:
        return base
    default = channels_cfg.get("default", {})
    if channel is None or channel not in channels_cfg.get("channels", {}):
        return _deep_merge(default, base)
    ch = channels_cfg["channels"][channel]
    merged = _deep_merge(default, base)
    return _deep_merge(ch, merged)


class Config:
    """便捷访问器。"""

    @staticmethod
    def models() -> dict:
        return cached_config("models")

    @staticmethod
    def pipeline(channel: str | None = None) -> dict:
        if channel is None:
            return cached_config("pipeline")
        return load_channel(channel)

    @staticmethod
    def safety() -> dict:
        return cached_config("safety")
```

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_channel_config.py -v`
Expected: 11 passed（原 3 + 新 8）

- [ ] **Step 5: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 140 passed（现有非端到端）+ 8 新增 = 148 passed，无回归

- [ ] **Step 6: 提交**

```bash
git add src/make_news/config.py tests/test_channel_config.py
git commit -m "feat: Config load_channel 深度合并频道配置"
```

---

## Task 3: run_pipeline/build_main_graph 加 channel 参数

**Files:**
- Modify: `src/make_news/orchestration/main_graph.py`
- Modify: `tests/test_main_graph.py`（追加 channel 测试，保留现有）

**Interfaces:**
- Consumes: `Config.pipeline(channel)`（Task 2）
- Produces: `run_pipeline(..., channel=None)`、`build_main_graph(..., channel=None)`

- [ ] **Step 1: 追加失败测试（保留现有）**

在 `tests/test_main_graph.py` 末尾追加：

```python
# 追加到 tests/test_main_graph.py
@pytest.mark.asyncio
async def test_run_pipeline_with_channel(tmp_path):
    """传 channel 跑通，组件用合并配置；channel=None 行为不变。用 FakeTTS 绕过 edge-tts。"""
    import os, subprocess
    from unittest.mock import patch
    from make_news.orchestration.main_graph import run_pipeline
    import make_news.orchestration.main_graph as mg

    class FakeTTS:
        async def generate(self, text, out_path):
            os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
            subprocess.run(['ffmpeg', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=24000:cl=mono',
                            '-t', '1', '-c:a', 'libmp3lame', out_path], check=True, capture_output=True)
            return out_path

    with patch.object(mg, 'get_tts', return_value=FakeTTS()):
        # channel=None 行为不变
        result_none = await run_pipeline(
            news_raw="某新闻事件", url="u",
            out_path=str(tmp_path / "o_none.mp4"), audio_dir=str(tmp_path / "aud"),
            image_dir=str(tmp_path / "img"), task_id="ch_none", channel=None)
        assert os.path.isfile(result_none["video"]["path"])
        # channel="politics" 跑通（用合并配置）
        result_pol = await run_pipeline(
            news_raw="某新闻事件", url="u",
            out_path=str(tmp_path / "o_pol.mp4"), audio_dir=str(tmp_path / "aud"),
            image_dir=str(tmp_path / "img"), task_id="ch_pol", channel="politics")
        assert os.path.isfile(result_pol["video"]["path"])
```

- [ ] **Step 2: 运行确认新测试失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_main_graph.py::test_run_pipeline_with_channel -v`
Expected: FAIL with `run_pipeline` 不接受 `channel` 参数（TypeError）

- [ ] **Step 3: 改造 main_graph.py**

读取现有 `src/make_news/orchestration/main_graph.py`。需改两处：

1. `build_main_graph` 签名加 `channel=None`，内部用 `Config.pipeline(channel)` 替代 `Config.pipeline()` 读合并配置传给各组件。

找到 `build_main_graph` 定义（约第 133 行）和其内部 `app_config = Config.pipeline()` 行，改为：

```python
def build_main_graph(checkpointer=None, out_path="data/output/news.mp4",
                     audio_dir="data/output/audio", image_dir="data/output/images",
                     store=None, tracing_client=None, interrupt_before=None,
                     channel: str | None = None):
    """组装并编译主图。

    interrupt_before: 节点名列表，在这些节点前中断（测试中途崩溃恢复用）。
    channel: 频道名，None 用全局配置，具名用合并后频道配置。
    """
    graph = StateGraph(ProductionState)
    script_sg = None
    # ... script_wrapper 等不变 ...
    app_config = Config.pipeline(channel)  # 合并后配置
    # ... _wrap / add_node / add_edge 不变 ...
    return graph.compile(checkpointer=checkpointer, interrupt_before=interrupt_before or ())
```

注意：`build_main_graph` 内部各组件创建处（如 `script_subgraph_factory`、`make_assets_node`、`review_final_node`、`get_tts`/`get_llm` 调用）需用合并后配置。具体：
- `script_subgraph_factory(store)` 内部 `cfg = Config.pipeline()` 改为 `cfg = Config.pipeline(channel)`，需把 channel 传入（改签名为 `script_subgraph_factory(store, channel)`）。
- `make_assets_node` 内 `get_tts()` / `get_image()` 不变（get_tts 已接受 config，但这里用默认；频道 voice 通过 Config.pipeline(channel) 在 get_tts 内部读——但 get_tts 当前读 Config.models()。需让 get_tts 接受合并配置）。

**关键简化**：get_tts/get_llm 当前读 `Config.models()`，频道配置的 tts.voice/llm.provider 在 channels.yaml 的 tts/llm 段，与 models.yaml 结构不同。为最小改动，让 build_main_graph 直接用合并配置的 tts.voice 构造 TTSProvider，绕过 get_tts 的 models.yaml 读取：

在 `make_assets_node` 内改为：
```python
def make_assets_node(audio_dir, image_dir, store, channel=None):
    async def assets_node(state):
        ch_cfg = Config.pipeline(channel)
        voice = ch_cfg.get("tts", {}).get("voice", "zh-CN-XiaoxiaoNeural")
        from make_news.providers.tts import EdgeTTSProvider
        tts = EdgeTTSProvider(voice=voice)
        img_provider = get_image()
        if hasattr(img_provider, "out_dir"):
            img_provider.out_dir = image_dir
        assets = await generate_assets(state, tts=tts, image_provider=img_provider,
                                       audio_dir=audio_dir, store=store)
        return {"assets": assets.model_dump()}
    return assets_node
```

`review_final_node` 改为接受 channel，SafetyGuard 用合并敏感词：
```python
def make_review_node(channel=None):
    async def review_final_node(state):
        from make_news.providers.reviewer import get_reviewer
        ch_cfg = Config.pipeline(channel)
        sensitive_words = ch_cfg.get("safety", {}).get("sensitive_words")
        guard = SafetyGuard(sensitive_words=sensitive_words, reviewer=get_reviewer())
        # ... 其余不变 ...
    return review_final_node
```

注意：`review_final_node` 当前是模块级函数，改为 `make_review_node(channel)` 工厂返回闭包，build_main_graph 内 `graph.add_node("review", _wrap("review", make_review_node(channel)))`。

2. `run_pipeline` 签名加 `channel=None`，传给 `build_main_graph`：

```python
async def run_pipeline(news_raw, url="", out_path=..., task_id="task1",
                       checkpoint_db=None, channel: str | None = None) -> ProductionState:
    # ... 不变 ...
    app = build_main_graph(checkpointer=..., channel=channel, ...)
    # ... 不变 ...
```

实现者注意：以上是改造要点，具体行号需读 main_graph.py 确认。保留 checkpoint_db 的 aget_state+ainvoke(None) 逻辑（第三阶段 P2 修复）不变。`script_subgraph_factory` 改签名传 channel。各处 `Config.pipeline()` 改 `Config.pipeline(channel)`。

- [ ] **Step 4: 运行确认新测试通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_main_graph.py::test_run_pipeline_with_channel -v`
Expected: PASS

- [ ] **Step 5: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 148 passed，无回归

- [ ] **Step 6: 提交**

```bash
git add src/make_news/orchestration/main_graph.py tests/test_main_graph.py
git commit -m "feat: run_pipeline/build_main_graph 加 channel 参数"
```

---

## Task 4: intro_caption 模板化

**Files:**
- Modify: `src/make_news/skills/intro_caption.py`
- Modify: `tests/test_skills.py`（intro_caption 测试加 channel 验证）

**Interfaces:**
- Consumes: `Config.pipeline(channel)`（Task 2）
- Produces: `IntroCaptionFlowSkill(channel=None, llm, tts)` 读频道模板

- [ ] **Step 1: 追加失败测试**

在 `tests/test_skills.py` 末尾追加：

```python
# 追加到 tests/test_skills.py
@pytest.mark.asyncio
async def test_intro_caption_reads_channel_template(tmp_path):
    """不同 channel 读到不同 channel_name；channel=None 用 default。"""
    from make_news.skills.intro_caption import IntroCaptionFlowSkill
    from make_news.providers.llm import StubLLM

    class FakeTTS:
        async def generate(self, text, out_path):
            import os
            os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
            with open(out_path, "wb") as f:
                f.write(b"\x00")
            return out_path

    audio_out = str(tmp_path / "intro.mp3")
    # channel=None 用 default（新闻频道）
    skill_none = IntroCaptionFlowSkill(channel=None, llm=StubLLM(), tts=FakeTTS())
    ctx_none = await skill_none.execute(topic="今日要闻", audio_out=audio_out)
    assert "caption_text" in ctx_none

    # channel="politics" 用时政要闻
    skill_pol = IntroCaptionFlowSkill(channel="politics", llm=StubLLM(), tts=FakeTTS())
    ctx_pol = await skill_pol.execute(topic="今日要闻", audio_out=audio_out)
    assert "caption_text" in ctx_pol
    # StubLLM 回显 system prompt，politics 的 channel_name 时政要闻应在输出中
    assert "时政要闻" in ctx_pol["caption_text"]
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_skills.py::test_intro_caption_reads_channel_template -v`
Expected: FAIL——IntroCaptionFlowSkill 不接受 channel 参数 或 时政要闻 不在输出（当前硬编码新闻频道）

- [ ] **Step 3: 改造 intro_caption.py**

读取现有 `src/make_news/skills/intro_caption.py`。整体替换 `IntroCaptionFlowSkill.__init__` 为读频道配置：

```python
# src/make_news/skills/intro_caption.py
"""片头字幕 Skill：流程型（LLM 生成字幕文本 + TTS 合成语音），读频道配置模板。"""
from make_news.skills.flow import FlowSkill
from make_news.schema import FlowStep


class _ChannelTTS:
    """把 TTSProvider 包装成 FlowSkill tool 接口（generate(text, out_path)）。"""
    def __init__(self, tts):
        self._tts = tts

    async def generate(self, text, out_path):
        return await self._tts.generate(text, out_path)


class IntroCaptionFlowSkill(FlowSkill):
    """片头字幕流程：step1 LLM 生成字幕文本，step2 TTS 合成语音。读频道配置模板。"""

    def __init__(self, channel: str | None = None, llm=None, tts=None, **kw):
        from make_news.config import Config
        ch_cfg = Config.pipeline(channel)
        intro_cfg = ch_cfg.get("intro_caption", {})
        channel_name = intro_cfg.get("channel_name", "新闻频道")
        template = intro_cfg.get("template", "欢迎收看{channel}，今日关注：{topic}")
        steps = [
            FlowStep(
                name="generate_caption",
                action="llm",
                params={"system": f"你是片头字幕撰写人。为频道【{channel_name}】生成一句片头字幕，包含用户给的主题。模板参考：{template}。直接输出字幕文本。"},
                input_map={"user": "topic"},
                output_key="caption_text",
            ),
            FlowStep(
                name="tts_caption",
                action="tool",
                params={"tool_name": "tts"},
                input_map={"text": "caption_text", "out_path": "audio_out"},
                output_key="audio_path",
            ),
        ]
        tools = {"tts": _ChannelTTS(tts)} if tts is not None else {}
        super().__init__(
            name="intro_caption",
            description="生成片头字幕文本并合成语音",
            steps=steps,
            llm=llm,
            tools=tools,
            tags=["字幕", "片头"],
            **kw,
        )
```

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_skills.py -v`
Expected: 全部通过（含新 test_intro_caption_reads_channel_template + 现有 test_intro_caption_generates_text）

注意：现有 `test_intro_caption_generates_text` 用 `IntroCaptionFlowSkill(channel_name="测试频道", llm=StubLLM(), tts=FakeTTS())`——改造后 __init__ 签名变为 `(channel, llm, tts)`，无 channel_name 参数。需同步更新现有测试：
- 找到 `tests/test_skills.py` 中的 `test_intro_caption_generates_text`，把 `IntroCaptionFlowSkill(channel_name="测试频道", llm=StubLLM(), tts=FakeTTS())` 改为 `IntroCaptionFlowSkill(channel=None, llm=StubLLM(), tts=FakeTTS())`，断言 `"新闻频道" in ctx["caption_text"]`（default 频道名，StubLLM 回显 system prompt 含"新闻频道"）。

- [ ] **Step 5: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 149 passed，无回归

- [ ] **Step 6: 提交**

```bash
git add src/make_news/skills/intro_caption.py tests/test_skills.py
git commit -m "feat: intro_caption 读频道配置模板"
```

---

## Task 5: submit_pipeline 加 --channel

**Files:**
- Modify: `scripts/submit_pipeline.py`
- Test: 手动验证

**Interfaces:**
- Consumes: `run_pipeline(channel)`（Task 3）

- [ ] **Step 1: 改造 submit_pipeline.py**

读取现有 `scripts/submit_pipeline.py`。加 `--channel` 参数解析，传给 executor.submit：

```python
# scripts/submit_pipeline.py（改造要点）
import argparse

async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("news_file", nargs="?", default="configs/sample_news.txt")
    parser.add_argument("out_path", nargs="?", default="data/output/news.mp4")
    parser.add_argument("--channel", default=None, help="频道名（如 politics/tech）")
    args = parser.parse_args()

    with open(args.news_file, "r", encoding="utf-8") as f:
        news_raw = f.read().strip()

    executor = get_executor()
    print(f"[submit] executor={type(executor).__name__}, channel={args.channel}")
    task_id = await executor.submit(
        news_raw=news_raw,
        url=args.news_file,
        out_path=args.out_path,
        task_id="submit1",
        channel=args.channel,
    )
    # ... 轮询逻辑不变 ...
```

注意：保留现有轮询 get_status 逻辑。`executor.submit` 需把 channel 透传到 run_pipeline——InlineExecutor.submit 当前 `await run_pipeline(news_raw=..., url=..., task_id=..., **kwargs)`，channel 在 kwargs 中会透传。确认 InlineExecutor 不 pop channel（应保留在 kwargs 传给 run_pipeline）。若 InlineExecutor pop 了 task_id 但保留其余 kwargs，channel 会传给 run_pipeline。验证这一点，必要时调整 InlineExecutor。

- [ ] **Step 2: 手动验证**

Run: `/usr/local/bin/python3.11 scripts/submit_pipeline.py configs/sample_news.txt /tmp/ch_test.mp4 --channel politics`
Expected: 输出 `[submit] executor=InlineExecutor, channel=politics`，最终产出 mp4（edge-tts 可用时；503 期间 status=failed 但 channel 解析正确）

- [ ] **Step 3: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 149 passed，无回归

- [ ] **Step 4: 提交**

```bash
git add scripts/submit_pipeline.py
git commit -m "feat: submit_pipeline 加 --channel 参数"
```

---

## Task 6: 端到端回归确认

**Files:**
- 无新文件，仅运行验证

**Interfaces:**
- Consumes: 全部已实现能力

- [ ] **Step 1: 全量非端到端测试**

Run: `/usr/local/bin/python3.11 -m pytest -q --ignore=tests/test_main_graph.py`
Expected: 149 passed，无回归

- [ ] **Step 2: 端到端 FakeTTS + channel 验证**

Run:
```bash
/usr/local/bin/python3.11 -c "
import asyncio, os, tempfile, subprocess
from unittest.mock import patch
class FakeTTS:
    async def generate(self, text, out_path):
        os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)
        subprocess.run(['ffmpeg','-y','-f','lavfi','-i','anullsrc=r=24000:cl=mono','-t','1','-c:a','libmp3lame',out_path], check=True, capture_output=True)
        return out_path
from make_news.orchestration.main_graph import run_pipeline
import make_news.orchestration.main_graph as mg
async def main():
    d=tempfile.mkdtemp()
    with patch.object(mg,'get_tts', return_value=FakeTTS()):
        r = await run_pipeline(news_raw='某新闻事件', url='u', out_path=os.path.join(d,'o.mp4'), audio_dir=os.path.join(d,'aud'), image_dir=os.path.join(d,'img'), task_id='e2e', channel='politics')
    print('politics video:', os.path.isfile(r['video']['path']))
asyncio.run(main())
"
```
Expected: `politics video: True`

- [ ] **Step 3: 提交（如有修复则提交，否则跳过）**

若 Step 1-2 全过且无改动，本任务无需提交。若有修复，`git commit -m "fix: 端到端回归修复"`。

---

## Self-Review 结果

**1. Spec 覆盖**：
- channels.yaml 结构（§2）→ Task 1 ✓
- load_channel + _deep_merge + Config.pipeline(channel)（§3）→ Task 2 ✓
- run_pipeline/build_main_graph channel 参数（§3.3）→ Task 3 ✓
- intro_caption 模板化（§4.1）→ Task 4 ✓
- submit_pipeline --channel（§4.4）→ Task 5 ✓
- 下游读合并配置（§4.2）→ Task 3（build_main_graph 传合并 sensitive_words/voice）✓
- 向后兼容（§8）→ Task 2（channel=None/configs不存在回退）、Task 3（channel=None 退化）、Task 4（channel=None 用 default）✓
- 测试策略（§7）→ 每任务 TDD + Task 6 端到端 ✓
- 范围边界（不做热加载/DB/模板复用/多频道并发/频道级中间件）✓

**2. 占位符扫描**：无 TBD/TODO，每步有完整代码或明确改造要点。Task 3 因 main_graph.py 较长，给出改造要点（script_subgraph_factory 签名、make_assets_node/make_review_node 工厂化、Config.pipeline(channel)），实现者需读现有代码定位行号——这是必要的，因 main_graph.py 改动点分散。

**3. 类型一致性**：
- `load_channel(channel=None) -> dict` 在 Task 2/3/4 一致
- `_deep_merge(overlay, base) -> dict` 在 Task 2 一致
- `Config.pipeline(channel=None)` 在 Task 2/3/4 一致
- `run_pipeline(..., channel=None)` 在 Task 3/5 一致
- `build_main_graph(..., channel=None)` 在 Task 3 一致
- `IntroCaptionFlowSkill(channel=None, llm, tts)` 在 Task 4 一致

---

## Execution Handoff

计划已保存至 `docs/superpowers/plans/2026-07-31-phase4-channel-config-plan.md`。两种执行方式：

**1. Subagent-Driven（推荐）** — 每个任务派发独立 subagent，任务间评审，迭代快。

**2. Inline Execution** — 当前会话内按任务批量执行，带检查点。

**选哪种？**
