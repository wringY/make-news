"""三段式反思子图：执行 → 评审 → 基准对比 → 决策（+ 计数递增）+ 经验归档。"""
from langgraph.graph import StateGraph, END
from make_news.orchestration.state import ProductionState
from make_news.reflection.decision import decide
from make_news.reflection.baseline import BaselineComparator
from make_news.experience.writer import ExperienceWriter
from make_news.schema import ReviewResult


def build_reflective_subgraph(
    execute_fn,
    review_fn,
    stage: str,
    threshold: float,
    max_retries: int,
    comparator: BaselineComparator | None = None,
    writer: ExperienceWriter | None = None,
    max_baseline_retries: int = 1,
    channel: str | None = None,
):
    sub = StateGraph(ProductionState)

    async def execute_node(state: ProductionState) -> dict:
        suggestions = ""
        prev = state.get("review", {}).get(stage)
        if prev is not None:
            suggestions = prev.suggestions
        new_state = await execute_fn(state, suggestions=suggestions)
        return {"script": new_state.get("script"), "storyboard": new_state.get("storyboard"),
                "assets": new_state.get("assets"), "research": new_state.get("research")}

    async def review_node(state: ProductionState) -> dict:
        result: ReviewResult = await review_fn(state)
        review_dict = dict(state.get("review", {}))
        review_dict[stage] = result
        # 基准对比：若启用，计算 BaselineReport 并存入 review 结果的扩展（state meta）
        meta = state.get("meta", {})
        if comparator is not None:
            report = comparator.compare(stage, result.score)
            new_meta = dict(meta)
            new_meta["baseline"] = report
            return {"review": review_dict, "meta": new_meta}
        return {"review": review_dict}

    async def increment_node(state: ProductionState) -> dict:
        meta = state.get("meta", {})
        result = state["review"][stage]
        retry_count = meta.get("retry_counts", {}).get(stage, 0)
        baseline = meta.get("baseline")
        baseline_retry_count = meta.get("baseline_retries", {}).get(stage, 0)
        action = decide(result, retry_count, max_retries, threshold,
                        baseline=baseline, baseline_retry_count=baseline_retry_count,
                        max_baseline_retries=max_baseline_retries)
        new_meta = dict(meta)
        rc = dict(meta.get("retry_counts", {}))
        br = dict(meta.get("baseline_retries", {}))
        # 只有 retry 时才递增；区分来源（常规 vs 基准）避免互相消耗配额
        if action == "retry":
            if result.score < threshold:
                rc[stage] = rc.get(stage, 0) + 1
            else:
                # score>=threshold 的 retry 必然是基准触发
                br[stage] = br.get(stage, 0) + 1
        new_meta["retry_counts"] = rc
        new_meta["baseline_retries"] = br
        return {"meta": new_meta}

    def route_after_review(state: ProductionState) -> str:
        meta = state.get("meta", {})
        retry_count = meta.get("retry_counts", {}).get(stage, 0)
        result = state["review"][stage]
        baseline = meta.get("baseline")
        baseline_retry_count = meta.get("baseline_retries", {}).get(stage, 0)
        action = decide(result, retry_count, max_retries, threshold,
                        baseline=baseline, baseline_retry_count=baseline_retry_count,
                        max_baseline_retries=max_baseline_retries)
        return "increment" if action == "retry" else END

    async def archive_node(state: ProductionState) -> dict:
        """路由决定后归档经验。pass/human 时写入。"""
        if writer is None:
            return {}
        meta = state.get("meta", {})
        retry_count = meta.get("retry_counts", {}).get(stage, 0)
        result = state["review"][stage]
        baseline = meta.get("baseline")
        baseline_retry_count = meta.get("baseline_retries", {}).get(stage, 0)
        action = decide(result, retry_count, max_retries, threshold,
                        baseline=baseline, baseline_retry_count=baseline_retry_count,
                        max_baseline_retries=max_baseline_retries)
        outcome = "passed" if action == "pass" else ("retried" if action == "retry" else "human")
        task_id = meta.get("task_id", "unknown")
        writer.write(stage, result, outcome, task_id, channel=channel)
        return {}

    sub.add_node("execute", execute_node)
    sub.add_node("review", review_node)
    sub.add_node("increment", increment_node)
    sub.add_node("archive", archive_node)
    sub.set_entry_point("execute")
    sub.add_edge("execute", "review")
    sub.add_conditional_edges("review", route_after_review, {"increment": "increment", END: "archive"})
    sub.add_edge("increment", "execute")
    sub.add_edge("archive", END)
    return sub.compile()
