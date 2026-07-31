# 第四阶段子项目1：配置化运营（频道配置）— 设计文档

- **日期**：2026-07-31
- **状态**：已确认（待用户审阅）
- **定位**：第四阶段（运营化）的第一个子项目。把"频道"作为一等配置概念，运营在 YAML 里定义多频道（调性/模板/阈值/语音/模型/敏感词），run_pipeline 按 channel 加载合并配置，不改代码即可调频道。

---

## 1. 概述

### 1.1 目标

当前频道名（"新闻频道"）、片头模板等散落在代码硬编码，运营想改频道/模板/阈值需改代码。本子项目：
- 新建 `configs/channels.yaml`（多频道 + default 频道配置）。
- Config 层加 `load_channel` 深度合并（频道→default→全局 pipeline.yaml）。
- run_pipeline 加 `channel` 参数，下游组件读合并配置。
- intro_caption 模板化（channel_name/template 从频道配置读）。

### 1.2 范围（已与用户确认）

| 决策项 | 选择 |
|--------|------|
| 第四阶段组织 | A：逐个子项目推进 |
| 第一个子项目 | 配置化运营（频道/模板/阈值全配置驱动） |
| 频道配置粒度 | A：完整频道配置（调性/模板/阈值/语音/模型/敏感词覆盖全局） |
| 频道加载机制 | A：频道配置深度合并到全局 Config |
| 频道存储方式 | A：单一 channels.yaml 文件 + default 频道 |
| 整体方案 | A：频道配置合并层 + channels.yaml |

### 1.3 不在本子项目范围

- 频道配置热加载（YAGNI）
- 频道配置 DB 存储（YAGNI）
- 模板跨频道复用机制（频道少时直接写频道配置，YAGNI）
- 多频道并发生产（属下一个子项目"批量调度"）
- 频道级中间件/执行后端覆盖（YAGNI，中间件/执行保持全局）
- 第四阶段其余子项（批量调度、多频道多风格运行时、分发与数据回收）各自独立 spec

### 1.4 与前阶段的关系

- 复用第一阶段 config.py（load_config/Config/cached_config）。
- 复用现有 pipeline.yaml（全局执行配置：nodes/middleware/execution/reflection）。
- channels.yaml 是频道级配置，与 pipeline.yaml 互补（频道覆盖全局）。
- run_pipeline 加 channel=None 参数，None 时退化现有行为（向后兼容）。
- intro_caption（第三阶段 FlowSkill）改为读频道配置模板。

---

## 2. 模块 1：channels.yaml 频道配置结构

### 2.1 配置结构

新建 `configs/channels.yaml`：

```yaml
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

- `default`：全局默认，频道未指定的项回退到这里。
- `channels.<name>`：具名频道，只写覆盖项（深度合并 default）。
- 覆盖维度：name/tone/intro_caption/outro/subtitle_style/reflection/tts/llm/safety。

### 2.2 占位符与模板

片头模板用占位符（`{channel}`/`{topic}`），intro_caption Skill 渲染时填充。把现有硬编码的 `f"欢迎收看{channel_name}"` 收敛到配置。

### 2.3 与现有配置的关系

- `pipeline.yaml`：全局执行配置（nodes/middleware/execution/reflection 全局默认）。
- `channels.yaml`：频道级配置（调性/模板/阈值/语音/模型/敏感词覆盖）。
- 合并时：频道 channels.yaml → default → pipeline.yaml 全局（三层回退）。

---

## 3. 模块 2：Config 频道合并层

### 3.1 load_channel

`src/make_news/config.py` 加：

```python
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


def _deep_merge(overlay: dict, base: dict) -> dict:
    """深度合并：overlay 覆盖 base，dict 递归合并，非 dict 直接覆盖。"""
    result = dict(base)
    for k, v in overlay.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = _deep_merge(v, result[k])
        else:
            result[k] = v
    return result
```

- `channel=None` 退化为全局 pipeline.yaml（向后兼容）。
- 三层回退：频道 → default → 全局。
- `_deep_merge`：dict 递归合并，非 dict（标量/list）直接覆盖。

### 3.2 Config.pipeline 改造

```python
class Config:
    @staticmethod
    def pipeline(channel: str | None = None) -> dict:
        if channel is None:
            return cached_config("pipeline")
        return load_channel(channel)
```

- `Config.pipeline()` 无参 → 现有行为（缓存全局，向后兼容）。
- `Config.pipeline("politics")` → 合并后配置（频道不缓存，按需合并）。

### 3.3 run_pipeline 加 channel 参数

```python
async def run_pipeline(news_raw, url="", ..., task_id="task1",
                       checkpoint_db=None, channel: str | None = None) -> ProductionState:
```

- run_pipeline 内部用 `Config.pipeline(channel)` 读合并配置。
- build_main_graph 透传 channel 给各组件。
- channel=None 退化为全局（向后兼容现有测试）。

### 3.4 向后兼容

- `Config.pipeline()` 无参行为不变（lru_cache 全局）。
- `run_pipeline(channel=None)` 退化为现有行为。
- channels.yaml 不存在时 `load_channel` 回退全局（无频道配置也能跑）。
- 现有测试不传 channel，行为不变。

---

## 4. 模块 3：intro_caption 模板化与下游接入

### 4.1 intro_caption 模板化

`IntroCaptionFlowSkill` 改造为读频道配置：

```python
class IntroCaptionFlowSkill(FlowSkill):
    def __init__(self, channel: str | None = None, llm=None, tts=None, **kw):
        from make_news.config import Config
        ch_cfg = Config.pipeline(channel)
        intro_cfg = ch_cfg.get("intro_caption", {})
        channel_name = intro_cfg.get("channel_name", "新闻频道")
        template = intro_cfg.get("template", "欢迎收看{channel}，今日关注：{topic}")
        steps = [
            FlowStep(name="generate_caption", action="llm",
                params={"system": f"为频道【{channel_name}】生成片头字幕。模板参考：{template}。"},
                input_map={"user": "topic"}, output_key="caption_text"),
            FlowStep(name="tts_caption", action="tool", params={"tool_name": "tts"},
                input_map={"text": "caption_text", "out_path": "audio_out"}, output_key="audio_path"),
        ]
        super().__init__(name="intro_caption", description="生成片头字幕并合成语音",
                         steps=steps, llm=llm, tools={"tts": _ChannelTTS(tts)} if tts else {},
                         tags=["字幕", "片头"], **kw)
```

- channel_name/template 从频道配置读（替代硬编码）。
- 模板作为 LLM system prompt 参考（LLM 按调性生成，非死板填空）。

### 4.2 下游组件读合并配置

各组件加 `channel=None` 参数，内部用 `Config.pipeline(channel)` 读合并配置：

- `SafetyGuard(channel=None)`：sensitive_words 从合并配置 safety 读。
- `review_final_node`：传 channel 给 SafetyGuard。
- `get_tts(channel=None)`/`get_llm(channel=None)`：voice/provider 从合并配置读。
- `build_main_graph(channel=None)`：透传给各组件。

### 4.3 run_pipeline 透传 channel

```python
async def run_pipeline(news_raw, url="", ..., channel=None):
    app = build_main_graph(checkpointer=..., channel=channel, ...)
```

- 一处传入，全链路生效。

### 4.4 配置化运营验证入口

扩展 `scripts/submit_pipeline.py` 支持 `--channel`：
```python
# python scripts/submit_pipeline.py news.txt out.mp4 --channel politics
```

---

## 5. 文件结构（本子项目新增/修改）

```
configs/
└── channels.yaml              # 新：多频道 + default 配置
src/make_news/
├── config.py                   # 改造：load_channel + _deep_merge + Config.pipeline(channel)
├── orchestration/
│   └── main_graph.py           # 改造：run_pipeline/build_main_graph 加 channel
├── safety/guard.py             # 改造：SafetyGuard(channel) 读合并敏感词
├── providers/
│   ├── llm.py                  # 改造：get_llm(channel)
│   └── tts.py                  # 改造：get_tts(channel)
└── skills/intro_caption.py     # 改造：读频道模板
scripts/
└── submit_pipeline.py          # 改造：加 --channel
tests/
├── test_channel_config.py      # 新（load_channel 合并）
├── test_intro_template.py      # 新（intro_caption 模板化）
└── (现有测试回归)
```

---

## 6. 数据流

```
run_pipeline(news_raw, channel="politics")
  → Config.pipeline("politics") → 合并频道→default→全局
  → build_main_graph(channel="politics")
    → SafetyGuard(channel) 用合并后敏感词
    → get_tts(channel) 用合并后 voice
    → get_llm(channel) 用合并后 provider
    → ReviewerAgent 用合并后 reflection.thresholds
    → intro_caption(channel) 用频道模板
  → ainvoke → 产出 politics 调性视频
```

---

## 7. 测试策略

- **load_channel 合并**：频道覆盖 default 覆盖全局；channel=None 退化全局；channels.yaml 不存在回退全局；深度合并 dict 递归、list 覆盖。
- **intro_caption 模板化**：不同 channel 读到不同 channel_name/template；channel=None 用 default。
- **SafetyGuard 频道敏感词**：politics 频道用 politics.sensitive_words，未指定回退 default。
- **run_pipeline(channel=)**：传 channel 跑通，组件用合并配置；channel=None 行为不变。
- **回归**：现有测试不传 channel，行为不变；channels.yaml 不存在时全链路仍跑。
- **端到端**：FakeTTS + 不同 channel 验证频道配置生效。

---

## 8. 向后兼容

- `Config.pipeline()` 无参行为不变。
- `run_pipeline(channel=None)` 退化现有行为。
- channels.yaml 不存在时回退全局。
- 现有测试不传 channel，行为不变。

---

## 9. 待实现计划细化

- `_safe_load("channels")` 的具体实现（文件不存在返回空 dict）
- `_deep_merge` 的 list 覆盖语义（list 直接覆盖，非合并）
- 下游组件加 channel 参数对现有测试的影响（SafetyGuard/get_tts/get_llm 签名变化）
- `--channel` CLI 参数解析
- channels.yaml 与 pipeline.yaml 的 reflection 段重复（合并时频道 reflection 覆盖全局）

这些在 `writing-plans` 阶段的实现计划中细化。
