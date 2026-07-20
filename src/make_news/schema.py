"""核心数据模型。所有模块共享。"""
from typing import Literal
from pydantic import BaseModel, Field


class NewsItem(BaseModel):
    raw: str
    summary: str = ""
    entities: list[str] = Field(default_factory=list)
    source: str = "rss"
    url: str = ""


class ResearchReport(BaseModel):
    full: str = ""
    summary: str = ""
    key_points: list[str] = Field(default_factory=list)


class Script(BaseModel):
    draft: str = ""
    final: str = ""
    versions: list[str] = Field(default_factory=list)


class Shot(BaseModel):
    index: int
    narration: str
    image_prompt: str
    duration: float = 3.0


class Storyboard(BaseModel):
    shots: list[Shot] = Field(default_factory=list)
    pace_score: float = 0.0


class Asset(BaseModel):
    kind: Literal["image", "audio", "video"]
    path: str
    source: Literal["generated", "reused", "external"] = "generated"
    ref_id: str | None = None


class AssetManifest(BaseModel):
    images: list[Asset] = Field(default_factory=list)
    audios: list[Asset] = Field(default_factory=list)
    refs: list[str] = Field(default_factory=list)


class VideoArtifact(BaseModel):
    path: str = ""
    duration: float = 0.0
    quality: float = 0.0


class Issue(BaseModel):
    location: str
    severity: Literal["low", "medium", "high", "critical"]
    description: str
    suggestion: str = ""


class ReviewResult(BaseModel):
    score: float
    passed: bool
    dimensions: dict[str, float] = Field(default_factory=dict)
    issues: list[Issue] = Field(default_factory=list)
    suggestions: str = ""


class MemoryItem(BaseModel):
    id: str
    namespace: str
    content: str
    metadata: dict = Field(default_factory=dict)


class TaskMeta(BaseModel):
    task_id: str
    retry_counts: dict[str, int] = Field(default_factory=dict)
    budget: int = 0
