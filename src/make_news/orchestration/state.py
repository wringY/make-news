"""LangGraph 共享状态定义。"""
from typing import TypedDict
from make_news.schema import (
    NewsItem, ResearchReport, Script, Storyboard, AssetManifest, VideoArtifact, ReviewResult, TaskMeta
)


class ProductionState(TypedDict, total=False):
    news_item: NewsItem
    research: ResearchReport
    script: Script
    storyboard: Storyboard
    assets: AssetManifest
    video: VideoArtifact
    review: dict[str, ReviewResult]
    meta: TaskMeta


def make_initial_state(task_id: str, news_raw: str, url: str = "") -> ProductionState:
    return {
        "news_item": NewsItem(raw=news_raw, url=url).model_dump(),
        "research": ResearchReport().model_dump(),
        "script": Script().model_dump(),
        "storyboard": Storyboard().model_dump(),
        "assets": AssetManifest().model_dump(),
        "video": VideoArtifact().model_dump(),
        "review": {},
        "meta": TaskMeta(task_id=task_id).model_dump(),
    }
