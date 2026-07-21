# 第三阶段子项目 1：Skills 深化（流程型 Skill + 动态发现）— 设计文档

- **日期**：2026-07-21
- **状态**：已确认（待用户审阅）
- **定位**：第三阶段（扩展能力与规模）的第一个子项目。深化 Skills 模块：新增流程型 Skill（声明式步骤序列）+ 动态 Skill 发现（语义检索）。范围限定在 skills 模块内部增强，不触碰编排层。

---

## 1. 概述

### 1.1 目标

第一阶段 Skills 模块只有提示词型和工具型 Skill，且 SkillRegistry 的 search 是字符串包含匹配。本子项目补齐：
- **流程型 Skill**：把多步骤流程（如"生成片头字幕"= LLM 生成文本 + TTS 合成）显式化为声明式步骤序列，可观测、可复用。
- **动态 Skill 发现**：Agent 运行时按任务描述语义检索相关 Skill，复用 ChromaDB 向量检索。

### 1.2 范围（已与用户确认）

| 决策项 | 选择 |
|--------|------|
| 第三阶段组织 | A：逐个子项目推进，每个独立 spec→plan→实现→合并 |
| 第一个子项目 | Skills 深化（流程型 + 动态发现） |
| 流程型 Skill 形态 | A：声明式步骤序列（FlowStep + 执行器） |
| 动态发现机制 | A：语义检索，复用 ChromaDB |
| 动态发现接入点 | A：Agent 主动检索 |
| 整体方案 | A：Skills 模块内部增强，不触碰编排层 |

### 1.3 不在本子项目范围

- 流程型 Skill 的条件分支/循环（YAGNI，留后续）
- discover 的结果缓存（过早优化）
- 让所有 Agent 都接入 discover（只做 ScriptwriterAgent 一个示例）
- LLM 路由式发现（留未来）
- 第三阶段其余子项（分布式执行、外部追踪、第三方审核）各自独立 spec

### 1.4 与前阶段的关系

- 复用第一阶段 `MemoryStore`（ChromaMemoryStore）做语义检索索引，零新外部依赖。
- 复用第一阶段 `LLMProvider`/`TTSProvider` 作为流程型 Skill 的 action 执行后端。
- `SkillRegistry` 加 `store` 可选参数，`store=None` 时退化为现有关键词匹配——第一阶段 test_skills.py 保持通过。
- `intro_caption` 从提示词型升级为流程型，execute 由同步变 async——这是对第一阶段测试的唯一潜在影响，计划阶段明确处理。

---

## 2. 模块 1：流程型 Skill（FlowSkill）

### 2.1 步骤模型 FlowStep

一个步骤声明动作类型 + 输入映射 + 输出名。加到 `schema.py`：

```python
class FlowStep(BaseModel):
    name: str                                    # 步骤名（如 "generate_caption"）
    action: Literal["llm", "tool", "skill"]      # 动作类型
    params: dict = {}                            # 静态参数（如 llm 的 system prompt、tool 名、skill 名）
    input_map: dict = {}                         # 输入映射：本步输入键 → 来源（前步 output_key / 初始输入）
    output_key: str                              # 本步输出存入上下文的键

    model_config = {"arbitrary_types_allowed": True}
```

- `action="llm"`：调 LLMProvider.generate，`params` 含 `system`（system prompt），user 内容从 input_map 取。
- `action="tool"`：调注入的工具函数（如 TTS、image generate），`params` 指定 `tool_name`，工具从 FlowSkill 注入的 tools 字典取。
- `action="skill"`：调另一个已注册 Skill，`params` 指定 `skill_name`，从注入的 registry 取。

### 2.2 FlowSkill 基类

新增 `src/make_news/skills/flow.py`：

```python
class FlowSkill(Skill):
    steps: list[FlowStep]

    def __init__(self, *, name, description, steps, llm=None, tools=None, registry=None, tags=None, **kw):
        # 注入 llm、工具字典、registry（用于 action=skill）
        ...

    async def execute(self, **kwargs) -> dict:
        ctx = dict(kwargs)  # 执行上下文：初始输入 + 各步输出
        for step in self.steps:
            inp = self._resolve_inputs(step, ctx)
            result = await self._run_step(step, inp)
            ctx[step.output_key] = result
        return ctx  # 返回完整上下文
```

- 执行器维护 `ctx` 字典，每步输出存入 `ctx[output_key]`，后续步骤通过 `input_map` 引用。
- `_resolve_inputs(step, ctx)`：按 `input_map` 从 ctx 取值，组装成本步输入。
- `_run_step(step, inp)`：按 action 分发到 llm/tool/skill。某步失败抛异常（不静默吞）。
- 返回完整 ctx（流程型 Skill 通常产出多个中间物，如字幕文本 + 音频路径）。

### 2.3 与现有 Skill 的关系

- `FlowSkill` 继承 `Skill`，仍是 BaseModel，注册到 SkillRegistry 不变。
- `execute` 为 async。现有 Skill 的 execute 签名不一致是第一阶段遗留（asset_dedup/oral_rewrite 已 async，sensitive_scan/fact_check 同步）。FlowSkill 统一用 async，Registry.execute 不 await（保持现有契约，调用方自行 await async Skill）。

### 2.4 示例：升级 intro_caption 为流程型

把现有 `intro_caption`（仅生成字幕文本）升级为流程型，验证多步骤编排：
- step1 (action=llm): 根据主题生成片头字幕文本 → `caption_text`
- step2 (action=tool, tool_name=tts): 把字幕文本合成语音 → `audio_path`
- 返回 `{caption_text, audio_path}`

需注入 LLMProvider 和 TTS 工具（`tools={"tts": tts_provider}` 或直接注入 tts）。

---

## 3. 模块 2：动态 Skill 发现（SkillRegistry.discover）

### 3.1 Skill 索引构建

SkillRegistry 注册 Skill 时，把 Skill 的 `name + description + tags` 向量化存入 ChromaDB 的 `skills` namespace。改造 `skills/base.py`：

```python
class SkillRegistry:
    def __init__(self, store: MemoryStore | None = None):
        self._skills: dict[str, Skill] = {}
        self._store = store  # 注入启用语义发现；None 退化关键词匹配

    def register(self, skill: Skill) -> None:
        self._skills[skill.name] = skill
        if self._store is not None:
            self._store.add(MemoryItem(
                id=f"skill_{skill.name}",
                namespace="skills",
                content=f"{skill.name} {skill.description} {' '.join(skill.tags)}",
                metadata={"name": skill.name, "tags": ",".join(skill.tags)},
            ))
```

- `store=None` 时退化为现有关键词 search（向后兼容，第一阶段测试不受影响）。
- `store` 注入时，注册即索引。

### 3.2 discover 接口

```python
    def discover(self, task_description: str, k: int = 3) -> list[Skill]:
        """按任务描述语义检索相关 Skill，返回 top-K Skill 对象。"""
        if self._store is None:
            return self.search(task_description)  # 退化：关键词匹配
        items = self._store.search("skills", query=task_description, k=k)
        skills = []
        for it in items:
            s = self.get(it.metadata.get("name", ""))
            if s is not None:
                skills.append(s)
        return skills
```

- 语义检索返回 MemoryItem，再通过 `metadata.name` 映射回内存中的 Skill 实例（向量库只做检索索引，实例仍在 `_skills`）。
- 退化路径：无 store 时调现有 `search`。

### 3.3 与 Agent 的接入（主动检索示例）

给 ScriptwriterAgent 加可选 registry 注入，演示 Agent 主动发现 Skill：

```python
class ScriptwriterAgent:
    def __init__(self, llm, ctx_mgr, registry: SkillRegistry | None = None, suggestions=""):
        self.registry = registry
        ...

    async def run(self, state):
        skill_hint = ""
        if self.registry is not None:
            skills = self.registry.discover("撰写新闻播报脚本")
            if skills:
                skill_hint = "可用技能：" + "；".join(f"{s.name}:{s.description}" for s in skills)
        # 把 skill_hint 作为上下文提示给 LLM（LLM 决定是否引用，不自动执行）
        ...
```

- 注入 registry 的 Agent 可发现 Skill；不注入则行为不变（向后兼容）。
- 发现的 Skill 不自动执行，只把能力描述暴露给 LLM——避免误执行。

### 3.4 测试隔离

- discover 测试用 tmp_path 隔离的 ChromaMemoryStore（避免全局残留，第一阶段教训）。
- 注册多个语义相近 Skill（如 oral_rewrite / fact_check / asset_dedup），验证 discover 按任务描述返回相关排序。

---

## 4. 文件结构（本子项目新增/修改）

```
src/make_news/
├── schema.py                    # +FlowStep 模型
├── skills/
│   ├── base.py                  # 改造：SkillRegistry 加 store 参数 + discover；store=None 向后兼容
│   ├── flow.py                  # 新：FlowSkill 基类 + 执行器
│   └── intro_caption.py         # 改造：升级为 FlowSkill（LLM生成字幕 + TTS合成）
└── agents/
    └── scriptwriter.py          # 改造：加可选 registry 注入示例（discover）
tests/
├── test_flow_skill.py           # 新
├── test_skill_discover.py       # 新
└── test_skills.py               # 回归（现有内置 Skill 测试保持通过，intro_caption 可能需调整为 await）
```

---

## 5. 数据流

流程型 Skill 执行：
```
execute(initial_inputs) → ctx={...initial}
  → step1(llm, inputs from ctx) → ctx[output_key1]
  → step2(tool, inputs from ctx) → ctx[output_key2]
  → return ctx
```

动态发现：
```
Agent.run(state)
  → registry.discover("任务描述") → ChromaDB 向量检索 skills namespace
  → 返回 top-K Skill 对象（实例从内存 _skills 取）
  → Agent 把 Skill 能力描述作为上下文提示给 LLM（不自动执行）
```

---

## 6. 测试策略

- **FlowStep/FlowSkill**：步骤序列按序执行；input_map 正确从前步取值；三种 action（llm/tool/skill）分发正确；返回完整 ctx；某步失败抛出（不静默吞）。
- **intro_caption 流程型**：step1 LLM 生成字幕文本、step2 TTS 合成音频，返回含 caption_text + audio_path；用 StubLLM + FakeTTS 验证。
- **discover 语义检索**：注册多个语义相近 Skill，用任务描述检索验证返回排序合理；store=None 退化为关键词匹配；tmp_path 隔离 store。
- **SkillRegistry 向后兼容**：无 store 时 register/search/execute 行为不变（现有 test_skills.py 通过）。
- **Agent discover 示例**：ScriptwriterAgent 注入 registry 后能发现 Skill 并把描述加入上下文（不自动执行）；不注入时行为不变。
- **回归**：第一阶段 + 第二阶段全部测试保持通过。

---

## 7. 向后兼容

- `SkillRegistry.__init__(store=None)`——现有 `SkillRegistry()` 调用行为不变。
- `ScriptwriterAgent.__init__(..., registry=None)`——不注入则行为不变。
- `intro_caption` 升级为 FlowSkill 后 execute 变 async——`test_skills.py::test_intro_caption_generates_text` 需调整为 await（计划阶段明确）。
- 第一阶段 + 第二阶段测试全部保持通过。

---

## 8. 待实现计划细化

- `FlowSkill._resolve_inputs` / `_run_step` 的具体实现（input_map 取值、action 分发）
- `intro_caption` FlowSkill 的 steps 声明与 tools 注入方式
- `ScriptwriterAgent` 注入 registry 后 skill_hint 如何融入上下文（ContextManager 兼容）
- `test_skills.py::test_intro_caption_generates_text` 的 async 化调整
- discover 测试中"语义相近 Skill"的具体构造与断言

这些在 `writing-plans` 阶段的实现计划中细化。
