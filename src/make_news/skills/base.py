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

    def _keyword_match(self, query: str) -> list[Skill]:
        """退化关键词匹配：query 子串命中 description/name，或与任一 tag 重叠。"""
        results = []
        for s in self._skills.values():
            if query in s.description or query in s.name:
                results.append(s)
                continue
            if any(t and (t in query or query in t) for t in s.tags):
                results.append(s)
        return results

    def discover(self, task_description: str, k: int = 3) -> list[Skill]:
        """按任务描述语义检索相关 Skill，返回 top-K Skill 对象。"""
        if self._store is None:
            return self._keyword_match(task_description)[:k]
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
