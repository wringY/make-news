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


import uuid as _uuid


class ExperienceRecord(BaseModel):
    id: str = Field(default_factory=lambda: _uuid.uuid4().hex)
    stage: str
    task_id: str
    score: float
    dimensions: dict[str, float] = Field(default_factory=dict)
    issues: list[Issue] = Field(default_factory=list)
    suggestions: str = ""
    passed: bool
    outcome: Literal["passed", "retried", "human"]

    def __init__(self, *, stage: str, task_id: str, review: ReviewResult, outcome: str, **kwargs):
        super().__init__(
            stage=stage, task_id=task_id,
            score=review.score, dimensions=review.dimensions,
            issues=review.issues, suggestions=review.suggestions,
            passed=review.passed, outcome=outcome, **kwargs,
        )

    def to_memory_item(self, namespace: str = "experience") -> "MemoryItem":
        issues_text = "; ".join(i.description for i in self.issues)
        content = f"[{self.stage}] {self.suggestions} {issues_text}".strip()
        # 结构化字段平铺到 metadata（ChromaDB where filter 需扁平）
        metadata = {
            "stage": self.stage,
            "task_id": self.task_id,
            "score": self.score,
            "outcome": self.outcome,
            "passed": self.passed,
            "dimensions_json": __import__("json").dumps(self.dimensions, ensure_ascii=False),
            "issues_json": __import__("json").dumps([i.model_dump() for i in self.issues], ensure_ascii=False),
            "suggestions": self.suggestions,
        }
        return MemoryItem(id=self.id, namespace=namespace, content=content, metadata=metadata)

    @classmethod
    def from_memory_item(cls, m: "MemoryItem") -> "ExperienceRecord":
        import json
        md = m.metadata
        dimensions = json.loads(md.get("dimensions_json", "{}"))
        issues = [Issue(**i) for i in json.loads(md.get("issues_json", "[]"))]
        # 绕过自定义 __init__（它要求 review 参数），直接构造
        obj = cls.__new__(cls)
        BaseModel.__init__(obj,
            id=m.id, stage=md["stage"], task_id=md.get("task_id", ""),
            score=md.get("score", 0.0), dimensions=dimensions,
            issues=issues, suggestions=md.get("suggestions", ""),
            passed=md.get("passed", False), outcome=md.get("outcome", "passed"),
        )
        return obj


class BaselineReport(BaseModel):
    sample_size: int
    percentile: float | None = None
    mean: float | None = None
    std: float | None = None
    below_baseline: bool = False
    note: str = ""


class RoleSpec(BaseModel):
    name: str
    dimension: str
    focus: str


class FlowStep(BaseModel):
    name: str
    action: Literal["llm", "tool", "skill"]
    params: dict = Field(default_factory=dict)
    input_map: dict = Field(default_factory=dict)
    output_key: str

    model_config = {"arbitrary_types_allowed": True}


class ReviewVerdict(BaseModel):
    flagged: bool
    risk_level: Literal["none", "low", "medium", "high", "critical"] = "none"
    categories: list[str] = Field(default_factory=list)
    detail: str = ""


class TaskStatus(BaseModel):
    task_id: str
    status: Literal["pending", "running", "success", "failed"] = "pending"
    result: dict | None = None
    error: str | None = None
    progress: str = ""


class BatchItemStatus(BaseModel):
    index: int
    task_id: str
    status: Literal["pending", "running", "success", "failed"] = "pending"
    channel: str | None = None
    error: str | None = None
    video_path: str | None = None


class BatchStatus(BaseModel):
    batch_id: str
    name: str = ""
    total: int
    items: list[BatchItemStatus] = Field(default_factory=list)
    succeeded: int = 0
    failed: int = 0
    running: int = 0
    pending: int = 0
    progress: float = 0.0


class PublishResult(BaseModel):
    video_id: str
    platform: str
    url: str = ""
    published_at: str = ""
    metadata: dict = Field(default_factory=dict)


class PlaybackFeedback(BaseModel):
    video_id: str
    channel: str | None = None
    views: int = 0
    completion_rate: float = 0.0
    likes: int = 0
    coins: int = 0
    avg_watch_duration: float = 0.0
    collected_at: str = ""
    quality_score: float = 0.0

    def to_memory_item(self, namespace: str = "playback") -> "MemoryItem":
        content = f"[{self.video_id}] views={self.views} completion={self.completion_rate} quality={self.quality_score}"
        metadata = {
            "video_id": self.video_id,
            "channel": self.channel or "",
            "views": self.views,
            "completion_rate": self.completion_rate,
            "likes": self.likes,
            "coins": self.coins,
            "avg_watch_duration": self.avg_watch_duration,
            "quality_score": self.quality_score,
            "collected_at": self.collected_at,
        }
        return MemoryItem(id=self.video_id, namespace=namespace, content=content, metadata=metadata)

    @classmethod
    def from_memory_item(cls, m: "MemoryItem") -> "PlaybackFeedback":
        md = m.metadata
        return cls(
            video_id=md.get("video_id", m.id),
            channel=md.get("channel") or None,
            views=md.get("views", 0),
            completion_rate=md.get("completion_rate", 0.0),
            likes=md.get("likes", 0),
            coins=md.get("coins", 0),
            avg_watch_duration=md.get("avg_watch_duration", 0.0),
            collected_at=md.get("collected_at", ""),
            quality_score=md.get("quality_score", 0.0),
        )
