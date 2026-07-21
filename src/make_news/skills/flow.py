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
