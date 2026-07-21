# 第三阶段子项目1：Skills 深化 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 Skills 模块叠加流程型 Skill（声明式步骤序列 FlowSkill）和动态 Skill 发现（语义检索 discover），不触碰编排层。

**Architecture:** 新增 FlowStep 模型 + FlowSkill 基类（执行器按序跑步骤、ctx 传递、返回完整 ctx）；SkillRegistry 加 store 可选参数，注入时注册即向量化索引到 ChromaDB skills namespace，discover 做语义检索，store=None 退化为关键词匹配；intro_caption 升级为 FlowSkill 示例；ScriptwriterAgent 加可选 registry 注入演示主动发现。

**Tech Stack:** Python 3.11+、pydantic v2、ChromaDB、pytest + pytest-asyncio。

## Global Constraints

- Python 版本：3.11+，所有测试用 `/usr/local/bin/python3.11 -m pytest ...` 运行
- 核心依赖：pydantic>=2.0、chromadb（已在 pyproject 声明）
- state 是 dict 视图契约（Task 12 确立）
- 记忆测试用 tmp_path 隔离 store，禁止用全局 data/chroma
- ChromaDB 的 `where` filter 只支持扁平 metadata
- 提交粒度：每个任务结束提交一次，前缀 feat:/fix:/test:/chore:/refactor:
- 向后兼容：第一/二阶段全部测试须保持通过；SkillRegistry `store=None` 退化关键词匹配；ScriptwriterAgent `registry=None` 行为不变
- Skill execute 签名现状：sensitive_scan/fact_check 同步，asset_dedup/oral_rewrite async（第一阶段遗留）——FlowSkill 统一 async，Registry.execute 不 await（调用方自行 await async Skill）

---

## File Structure

```
src/make_news/
├── schema.py                    # +FlowStep 模型
├── skills/
│   ├── base.py                  # 改造：SkillRegistry 加 store + discover
│   ├── flow.py                  # 新：FlowSkill 基类 + 执行器
│   └── intro_caption.py         # 改造：升级为 FlowSkill
└── agents/
    └── scriptwriter.py          # 改造：加可选 registry 注入
tests/
├── test_flow_skill.py           # 新
├── test_skill_discover.py       # 新
└── test_skills.py               # 回归（intro_caption 测试 async 化）
```

---

## Task 1: FlowStep 数据模型

**Files:**
- Modify: `src/make_news/schema.py`（末尾追加）
- Test: `tests/test_flow_step_schema.py`

**Interfaces:**
- Consumes: 无
- Produces: `FlowStep(name, action, params, input_map, output_key)`，action 为 `Literal["llm", "tool", "skill"]`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_flow_step_schema.py
import pytest
from make_news.schema import FlowStep


def test_flow_step_minimal():
    s = FlowStep(name="gen", action="llm", output_key="text")
    assert s.name == "gen"
    assert s.action == "llm"
    assert s.output_key == "text"
    assert s.params == {}
    assert s.input_map == {}


def test_flow_step_full_fields():
    s = FlowStep(
        name="tts",
        action="tool",
        params={"tool_name": "tts"},
        input_map={"text": "caption_text"},
        output_key="audio_path",
    )
    assert s.params["tool_name"] == "tts"
    assert s.input_map["text"] == "caption_text"


def test_flow_step_invalid_action():
    with pytest.raises(Exception):
        FlowStep(name="x", action="bogus", output_key="y")
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_flow_step_schema.py -v`
Expected: FAIL with `ImportError: cannot import name 'FlowStep'`

- [ ] **Step 3: 追加 FlowStep 到 schema.py 末尾**

```python
# 追加到 src/make_news/schema.py 末尾
class FlowStep(BaseModel):
    name: str
    action: Literal["llm", "tool", "skill"]
    params: dict = Field(default_factory=dict)
    input_map: dict = Field(default_factory=dict)
    output_key: str

    model_config = {"arbitrary_types_allowed": True}
```

注意：`Literal` 和 `Field` 已在 schema.py 顶部 import（现有模型已用），无需重复 import。若文件顶部无 `Literal`，需补 `from typing import Literal`。

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_flow_step_schema.py -v`
Expected: 3 passed

- [ ] **Step 5: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q`
Expected: 91 passed（第一/二阶段）+ 3 = 94 passed，无回归

- [ ] **Step 6: 提交**

```bash
git add src/make_news/schema.py tests/test_flow_step_schema.py
git commit -m "feat: FlowStep 流程步骤模型"
```

---

## Task 2: FlowSkill 基类与执行器

**Files:**
- Create: `src/make_news/skills/flow.py`
- Test: `tests/test_flow_skill.py`

**Interfaces:**
- Consumes: `Skill`（skills/base.py）、`FlowStep`（Task 1）、`LLMProvider`（providers/llm.py）
- Produces: `FlowSkill(name, description, steps, llm=None, tools=None, registry=None, tags=None)`，`async execute(**kwargs) -> dict`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_flow_skill.py
import pytest
from make_news.skills.flow import FlowSkill
from make_news.schema import FlowStep
from make_news.providers.llm import StubLLM


class FakeTTS:
    async def generate(self, text, out_path):
        import os
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        with open(out_path, "wb") as f:
            f.write(b"\x00")
        return out_path


def test_flow_skill_runs_steps_in_order():
    steps = [
        FlowStep(name="gen", action="llm", params={"system": "生成字幕"},
                 input_map={"user": "topic"}, output_key="caption_text"),
        FlowStep(name="tts", action="tool", params={"tool_name": "tts"},
                 input_map={"text": "caption_text", "out_path": "audio_out"},
                 output_key="audio_path"),
    ]
    skill = FlowSkill(name="intro", description="片头", steps=steps,
                      llm=StubLLM(), tools={"tts": FakeTTS()})
    import asyncio
    ctx = asyncio.get_event_loop().run_until_complete(
        skill.execute(topic="今日要闻", audio_out="/tmp/test_intro.mp3")
    )
    assert "caption_text" in ctx
    assert "audio_path" in ctx
    assert "今日要闻" in ctx["caption_text"]  # StubLLM 回显 user 输入


def test_flow_skill_input_map_resolves_from_prior_step():
    steps = [
        FlowStep(name="gen", action="llm", params={"system": "s"},
                 input_map={"user": "topic"}, output_key="text"),
        FlowStep(name="echo", action="llm", params={"system": "s2"},
                 input_map={"user": "text"}, output_key="text2"),
    ]
    skill = FlowSkill(name="chain", description="链式", steps=steps, llm=StubLLM())
    import asyncio
    ctx = asyncio.get_event_loop().run_until_complete(skill.execute(topic="hello"))
    # step2 的 user 取自 step1 的输出 text
    assert "hello" in ctx["text2"]


def test_flow_skill_step_failure_raises():
    class FailLLM(StubLLM):
        async def generate(self, system, user, **kw):
            raise RuntimeError("boom")
    steps = [FlowStep(name="gen", action="llm", params={"system": "s"},
                      input_map={"user": "topic"}, output_key="text")]
    skill = FlowSkill(name="fail", description="f", steps=steps, llm=FailLLM())
    import asyncio
    with pytest.raises(RuntimeError):
        asyncio.get_event_loop().run_until_complete(skill.execute(topic="x"))


def test_flow_skill_action_skill_calls_registry():
    """action=skill 调用已注册 Skill。"""
    from make_news.skills.base import SkillRegistry
    from make_news.skills.base import Skill

    class EchoSkill(Skill):
        name: str = "echo"
        description: str = "回显"
        def execute(self, text="", **kw):
            return f"echo:{text}"

    reg = SkillRegistry()
    reg.register(EchoSkill())
    steps = [FlowStep(name="call", action="skill", params={"skill_name": "echo"},
                      input_map={"text": "topic"}, output_key="echoed")]
    skill = FlowSkill(name="caller", description="c", steps=steps, llm=StubLLM(), registry=reg)
    import asyncio
    ctx = asyncio.get_event_loop().run_until_complete(skill.execute(topic="hi"))
    assert ctx["echoed"] == "echo:hi"
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_flow_skill.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'make_news.skills.flow'`

- [ ] **Step 3: 实现 flow.py**

```python
# src/make_news/skills/flow.py
"""流程型 Skill：声明式步骤序列执行器。"""
from typing import Any
from make_news.skills.base import Skill, SkillRegistry
from make_news.schema import FlowStep


class FlowSkill(Skill):
    steps: list[FlowStep] = []

    def __init__(self, *, name: str, description: str, steps: list[FlowStep],
                 llm=None, tools: dict | None = None, registry: SkillRegistry | None = None,
                 tags: list[str] | None = None, **kw):
        super().__init__(name=name, description=description,
                         steps=steps, tags=tags or [], **kw)
        self._llm = llm
        self._tools = tools or {}
        self._registry = registry

    async def execute(self, **kwargs) -> dict:
        ctx = dict(kwargs)
        for step in self.steps:
            inp = self._resolve_inputs(step, ctx)
            result = await self._run_step(step, inp)
            ctx[step.output_key] = result
        return ctx

    def _resolve_inputs(self, step: FlowStep, ctx: dict) -> dict:
        """按 input_map 从 ctx 取值组装本步输入。"""
        inp = {}
        for inp_key, source in step.input_map.items():
            inp[inp_key] = ctx.get(source)
        return inp

    async def _run_step(self, step: FlowStep, inp: dict) -> Any:
        if step.action == "llm":
            if self._llm is None:
                raise RuntimeError(f"step {step.name} action=llm 但未注入 llm")
            system = step.params.get("system", "")
            user = inp.get("user", "")
            return await self._llm.generate(system, str(user))
        if step.action == "tool":
            tool_name = step.params.get("tool_name")
            tool = self._tools.get(tool_name)
            if tool is None:
                raise RuntimeError(f"step {step.name} 工具不存在: {tool_name}")
            # 工具的 generate 等方法按 inp 关键字调用
            return await tool.generate(**inp)
        if step.action == "skill":
            if self._registry is None:
                raise RuntimeError(f"step {step.name} action=skill 但未注入 registry")
            skill_name = step.params.get("skill_name")
            skill = self._registry.get(skill_name)
            if skill is None:
                raise RuntimeError(f"step {step.name} Skill 不存在: {skill_name}")
            result = skill.execute(**inp)
            # Skill.execute 可能是 async（返回 coroutine）
            import inspect
            if inspect.isawaitable(result):
                result = await result
            return result
        raise RuntimeError(f"未知 action: {step.action}")
```

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_flow_skill.py -v`
Expected: 4 passed

- [ ] **Step 5: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q`
Expected: 98 passed，无回归

- [ ] **Step 6: 提交**

```bash
git add src/make_news/skills/flow.py tests/test_flow_skill.py
git commit -m "feat: FlowSkill 流程型 Skill 执行器"
```

---

## Task 3: SkillRegistry 加 store 与 discover

**Files:**
- Modify: `src/make_news/skills/base.py`
- Test: `tests/test_skill_discover.py`

**Interfaces:**
- Consumes: `MemoryStore`（memory/store.py）、`MemoryItem`（schema）
- Produces: `SkillRegistry(store=None)`、`discover(task_description, k=3) -> list[Skill]`；store=None 退化关键词匹配

- [ ] **Step 1: 写失败测试**

```python
# tests/test_skill_discover.py
import pytest
from make_news.skills.base import SkillRegistry, Skill
from make_news.memory.store import ChromaMemoryStore


class _Base(Skill):
    def execute(self, **kw):
        return None


class OralRewrite(_Base):
    name: str = "oral_rewrite"
    description: str = "把书面文本改写为播报口语"
    tags: list[str] = ["脚本", "改写"]


class FactCheck(_Base):
    name: str = "fact_check"
    description: str = "对脚本中的事实声明做核查"
    tags: list[str] = ["审核", "事实"]


class AssetDedup(_Base):
    name: str = "asset_dedup"
    description: str = "检索记忆库中可复用的素材"
    tags: list[str] = ["素材", "检索"]


@pytest.fixture
def store(tmp_path):
    return ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))


def test_discover_semantic_returns_relevant(store):
    reg = SkillRegistry(store=store)
    reg.register(OralRewrite())
    reg.register(FactCheck())
    reg.register(AssetDedup())
    # 任务：改写脚本为口语 → oral_rewrite 应在 top
    results = reg.discover("把脚本改成口语化播报", k=3)
    names = [s.name for s in results]
    assert "oral_rewrite" in names
    assert names[0] == "oral_rewrite"


def test_discover_without_store_degrades_to_keyword():
    reg = SkillRegistry()  # store=None
    reg.register(OralRewrite())
    reg.register(FactCheck())
    results = reg.discover("事实核查")
    names = [s.name for s in results]
    assert "fact_check" in names  # 关键词匹配 description 含"事实"


def test_register_without_store_does_not_index():
    # store=None 时 register 不应报错，仍可 get
    reg = SkillRegistry()
    reg.register(OralRewrite())
    assert reg.get("oral_rewrite") is not None


def test_discover_empty_registry(store):
    reg = SkillRegistry(store=store)
    assert reg.discover("anything") == []


def test_backward_compat_search_still_works():
    reg = SkillRegistry()
    reg.register(OralRewrite())
    reg.register(FactCheck())
    # 现有 search 方法仍工作
    results = reg.search("改写", tags=None)
    assert any(s.name == "oral_rewrite" for s in results)
```

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_skill_discover.py -v`
Expected: FAIL with `discover` 不存在或 `store` 参数不接受

- [ ] **Step 3: 改造 base.py**

```python
# src/make_news/skills/base.py（整体替换）
"""Skill 模型与 Registry。"""
from abc import ABC, abstractmethod
from pydantic import BaseModel, Field
from typing import Any


class Skill(BaseModel, ABC):
    name: str
    description: str
    version: str = "0.1.0"
    tags: list[str] = Field(default_factory=list)

    model_config = {"arbitrary_types_allowed": True}

    @abstractmethod
    def execute(self, **kwargs) -> Any:
        ...


class SkillRegistry:
    def __init__(self, store=None):
        self._skills: dict[str, Skill] = {}
        self._store = store  # 注入 MemoryStore 启用语义发现；None 退化关键词匹配

    def register(self, skill: Skill) -> None:
        self._skills[skill.name] = skill
        if self._store is not None:
            from make_news.schema import MemoryItem
            self._store.add(MemoryItem(
                id=f"skill_{skill.name}",
                namespace="skills",
                content=f"{skill.name} {skill.description} {' '.join(skill.tags)}",
                metadata={"name": skill.name, "tags": ",".join(skill.tags)},
            ))

    def get(self, name: str) -> Skill | None:
        return self._skills.get(name)

    def search(self, query: str, tags: list[str] | None = None) -> list[Skill]:
        results = []
        for s in self._skills.values():
            if tags and not any(t in s.tags for t in tags):
                continue
            if query in s.description or query in s.name:
                results.append(s)
        return results

    def discover(self, task_description: str, k: int = 3) -> list[Skill]:
        """按任务描述语义检索相关 Skill，返回 top-K Skill 对象。"""
        if self._store is None:
            return self.search(task_description)
        items = self._store.search("skills", query=task_description, k=k)
        skills = []
        for it in items:
            s = self.get(it.metadata.get("name", ""))
            if s is not None:
                skills.append(s)
        return skills

    def execute(self, name: str, **kwargs) -> Any:
        skill = self.get(name)
        if not skill:
            raise KeyError(f"Skill 不存在: {name}")
        return skill.execute(**kwargs)
```

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_skill_discover.py -v`
Expected: 5 passed

- [ ] **Step 5: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q`
Expected: 103 passed，无回归（现有 test_skills.py 的 SkillRegistry() 调用仍工作）

- [ ] **Step 6: 提交**

```bash
git add src/make_news/skills/base.py tests/test_skill_discover.py
git commit -m "feat: SkillRegistry 加 store 与 discover 语义检索"
```

---

## Task 4: 升级 intro_caption 为 FlowSkill

**Files:**
- Modify: `src/make_news/skills/intro_caption.py`
- Modify: `tests/test_skills.py`（把 test_intro_caption_generates_text async 化）

**Interfaces:**
- Consumes: `FlowSkill`（Task 2）、`FlowStep`（Task 1）、`LLMProvider`、`TTSProvider`
- Produces: `IntroCaptionFlowSkill(channel_name, llm, tts, audio_dir)`，`async execute(topic, audio_out) -> dict`（含 caption_text + audio_path）

- [ ] **Step 1: 修改 test_skills.py 的 intro_caption 测试为 async**

找到 `tests/test_skills.py` 中的：

```python
def test_intro_caption_generates_text():
    skill = IntroCaptionSkill(channel_name="测试频道")
    out = skill.execute(topic="今日要闻")
    assert "测试频道" in out
```

替换为：

```python
@pytest.mark.asyncio
async def test_intro_caption_generates_text(tmp_path):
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
    skill = IntroCaptionFlowSkill(channel_name="测试频道", llm=StubLLM(), tts=FakeTTS())
    ctx = await skill.execute(topic="今日要闻", audio_out=audio_out)
    assert "caption_text" in ctx
    assert "audio_path" in ctx
    assert ctx["audio_path"] == audio_out
```

注意：`tests/test_skills.py` 顶部需有 `import pytest`（若已有则不重复）。旧 `IntroCaptionSkill` 类的导入（`from make_news.skills.intro_caption import IntroCaptionSkill`）若被其他测试引用需一并更新；当前仅 test_intro_caption 引用，改为 `IntroCaptionFlowSkill`。

- [ ] **Step 2: 运行确认失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_skills.py::test_intro_caption_generates_text -v`
Expected: FAIL with `ImportError: cannot import name 'IntroCaptionFlowSkill'`

- [ ] **Step 3: 改造 intro_caption.py 为 FlowSkill**

```python
# src/make_news/skills/intro_caption.py（整体替换）
"""片头字幕 Skill：流程型（LLM 生成字幕文本 + TTS 合成语音）。"""
from make_news.skills.flow import FlowSkill
from make_news.schema import FlowStep


class _ChannelTTS:
    """把 TTSProvider 包装成 FlowSkill tool 接口（generate(text, out_path)）。"""
    def __init__(self, tts):
        self._tts = tts

    async def generate(self, text, out_path):
        return await self._tts.generate(text, out_path)


class IntroCaptionFlowSkill(FlowSkill):
    """片头字幕流程：step1 LLM 生成字幕文本，step2 TTS 合成语音。"""

    def __init__(self, channel_name: str = "新闻频道", llm=None, tts=None, **kw):
        from make_news.schema import FlowStep
        steps = [
            FlowStep(
                name="generate_caption",
                action="llm",
                params={"system": f"你是片头字幕撰写人。为频道【{channel_name}】生成一句片头字幕，包含用户给的主题。直接输出字幕文本。"},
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
        self._channel = channel_name
```

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_skills.py::test_intro_caption_generates_text -v`
Expected: PASS

- [ ] **Step 5: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q`
Expected: 103 passed，无回归（test_skills.py 其余测试不受影响）

- [ ] **Step 6: 提交**

```bash
git add src/make_news/skills/intro_caption.py tests/test_skills.py
git commit -m "feat: intro_caption 升级为 FlowSkill"
```

---

## Task 5: ScriptwriterAgent 加可选 registry 注入

**Files:**
- Modify: `src/make_news/agents/scriptwriter.py`
- Modify: `tests/test_agents.py`（追加 discover 示例测试，保留原 4 个）

**Interfaces:**
- Consumes: `SkillRegistry`（Task 3）、`LLMProvider`、`ContextManager`
- Produces: `ScriptwriterAgent(llm, ctx_mgr, registry=None, suggestions="")`，注入 registry 时 discover 并把 skill 描述作为上下文提示

- [ ] **Step 1: 追加失败测试（保留原 4 个）**

在 `tests/test_agents.py` 末尾追加：

```python
# 追加到 tests/test_agents.py
@pytest.mark.asyncio
async def test_scriptwriter_uses_discovered_skills(tmp_path):
    """注入 registry 时，ScriptwriterAgent 发现 Skill 并把描述加入上下文（不自动执行）。"""
    from make_news.agents.scriptwriter import ScriptwriterAgent
    from make_news.skills.base import SkillRegistry, Skill
    from make_news.memory.store import ChromaMemoryStore
    from make_news.providers.llm import StubLLM
    from make_news.context.manager import ContextManager
    from make_news.orchestration.state import make_initial_state

    class FakeSkill(Skill):
        name: str = "oral_rewrite"
        description: str = "把书面文本改写为播报口语"
        def execute(self, **kw):
            return None

    store = ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))
    reg = SkillRegistry(store=store)
    reg.register(FakeSkill())

    state = make_initial_state("t1", "新闻", "http://x")
    state["research"]["full"] = "研报内容"
    # 用一个能记录 system/user 的 LLM 验证 skill_hint 进了上下文
    captured = {"user": ""}

    class CaptureLLM(StubLLM):
        async def generate(self, system, user, **kw):
            captured["user"] = user
            captured["system"] = system
            return "脚本"
    agent = ScriptwriterAgent(llm=CaptureLLM(), ctx_mgr=ContextManager(), registry=reg)
    await agent.run(state)
    # skill 描述应出现在传给 LLM 的上下文里
    assert "oral_rewrite" in captured["user"] or "oral_rewrite" in captured.get("system", "")


@pytest.mark.asyncio
async def test_scriptwriter_without_registry_unchanged():
    """不注入 registry 时行为不变（向后兼容）。"""
    from make_news.agents.scriptwriter import ScriptwriterAgent
    from make_news.providers.llm import StubLLM
    from make_news.context.manager import ContextManager
    from make_news.orchestration.state import make_initial_state

    state = make_initial_state("t1", "新闻", "http://x")
    state["research"]["full"] = "研报内容"
    agent = ScriptwriterAgent(llm=StubLLM(), ctx_mgr=ContextManager())
    script = await agent.run(state)
    assert script.draft  # 与原 test_scriptwriter_produces_script 行为一致
```

- [ ] **Step 2: 运行确认新测试失败**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_agents.py -v`
Expected: 原 4 个 PASS，新 2 个 FAIL（ScriptwriterAgent 不接受 registry）

- [ ] **Step 3: 改造 scriptwriter.py**

```python
# src/make_news/agents/scriptwriter.py（整体替换）
from make_news.providers.llm import LLMProvider
from make_news.context.manager import ContextManager
from make_news.schema import Script


class ScriptwriterAgent:
    def __init__(self, llm: LLMProvider, ctx_mgr: ContextManager,
                 suggestions: str = "", registry=None):
        self.llm = llm
        self.ctx = ContextManager() if ctx_mgr is None else ctx_mgr
        self.suggestions = suggestions
        self.registry = registry

    async def run(self, state: dict) -> Script:
        skill_hint = ""
        if self.registry is not None:
            skills = self.registry.discover("撰写新闻播报脚本，把研报改写为口语化播报稿")
            if skills:
                skill_hint = "可用技能：" + "；".join(
                    f"{s.name}:{s.description}" for s in skills
                )
        ctx = self.ctx.build(
            state,
            required=["research.full"],
            optional=["news_item.summary"],
            system_prompt="你是新闻播报脚本撰写人，输出 1-2 分钟口语化播报稿。",
            suggestions=(self.suggestions + ("\n" + skill_hint if skill_hint else "")).strip(),
        )
        out = await self.llm.generate("你是新闻播报脚本撰写人，输出口语化播报稿。", ctx["messages"])
        return Script(draft=out, final=out, versions=[out])
```

- [ ] **Step 4: 运行确认通过**

Run: `/usr/local/bin/python3.11 -m pytest tests/test_agents.py -v`
Expected: 6 passed（原 4 + 新 2）

- [ ] **Step 5: 全量回归**

Run: `/usr/local/bin/python3.11 -m pytest -q`
Expected: 105 passed，无回归

- [ ] **Step 6: 提交**

```bash
git add src/make_news/agents/scriptwriter.py tests/test_agents.py
git commit -m "feat: ScriptwriterAgent 加可选 registry 注入演示动态发现"
```

---

## Task 6: 端到端回归确认

**Files:**
- 无新文件，仅运行验证

**Interfaces:**
- Consumes: 全部已实现能力

- [ ] **Step 1: 全量测试**

Run: `/usr/local/bin/python3.11 -m pytest -q`
Expected: 105 passed，无回归

- [ ] **Step 2: 端到端 run_pipeline 仍可用**

Run: `/usr/local/bin/python3.11 scripts/run_pipeline.py`
Expected: 产出 `data/output/news.mp4`，无异常

- [ ] **Step 3: 确认 intro_caption FlowSkill 在端到端未被破坏**

run_pipeline 不直接调 intro_caption（它是示例 Skill），但确认 import 链无破损：

Run: `/usr/local/bin/python3.11 -c "from make_news.skills.intro_caption import IntroCaptionFlowSkill; print('ok')"`
Expected: 输出 `ok`

- [ ] **Step 4: 提交（如有修复则提交，否则跳过）**

若 Step 1-3 全过且无改动，本任务无需提交。若有任何修复，`git commit -m "fix: 端到端回归修复"`。

---

## Self-Review 结果

**1. Spec 覆盖**：
- FlowStep 模型（§2.1）→ Task 1 ✓
- FlowSkill 基类 + 执行器（§2.2）→ Task 2 ✓
- intro_caption 升级为 FlowSkill（§2.4）→ Task 4 ✓
- SkillRegistry store + discover（§3.1/§3.2）→ Task 3 ✓
- ScriptwriterAgent registry 注入（§3.3）→ Task 5 ✓
- 向后兼容（§7）→ Task 3（store=None 退化）、Task 5（registry=None 不变）、Task 4（intro_caption async 化处理）✓
- 测试策略（§6）→ 每任务 TDD + Task 6 端到端回归 ✓

**2. 占位符扫描**：无 TBD/TODO，每步有完整代码。

**3. 类型一致性**：
- `FlowStep(name, action, params, input_map, output_key)` 在 Task 1/2/4 一致
- `FlowSkill(name, description, steps, llm, tools, registry, tags)` 在 Task 2/4 一致
- `SkillRegistry(store=None)` + `discover(task_description, k=3)` 在 Task 3/5 一致
- `ScriptwriterAgent(llm, ctx_mgr, suggestions="", registry=None)` 在 Task 5 一致
- `IntroCaptionFlowSkill(channel_name, llm, tts)` 在 Task 4 一致

---

## Execution Handoff

计划已保存至 `docs/superpowers/plans/2026-07-21-phase3-skills-plan.md`。两种执行方式：

**1. Subagent-Driven（推荐）** — 每个任务派发独立 subagent，任务间评审，迭代快。

**2. Inline Execution** — 当前会话内按任务批量执行，带检查点。

**选哪种？**
