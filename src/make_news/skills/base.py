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
    def __init__(self):
        self._skills: dict[str, Skill] = {}

    def register(self, skill: Skill) -> None:
        self._skills[skill.name] = skill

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

    def execute(self, name: str, **kwargs) -> Any:
        skill = self.get(name)
        if not skill:
            raise KeyError(f"Skill 不存在: {name}")
        return skill.execute(**kwargs)
