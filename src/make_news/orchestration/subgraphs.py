"""三段式反思子图：执行 → 评审 → 决策。"""
from langgraph.graph import StateGraph, END
from make_news.orchestration.state import ProductionState
from make_news.reflection.decision import decide
from make_news.schema import ReviewResult


def build_reflective_subgraph(execute_fn, review_fn, stage: str, threshold: float, max_retries: int):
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
        return {"review": review_dict}

    async def decision_node(state: ProductionState) -> dict:
        result = state["review"][stage]
        # meta 在 ProductionState 中是 model_dump() 后的 dict 视图，
        # 用下标访问 retry_counts（而非属性访问）。
        meta = state.get("meta", {})
        retry_count = meta.get("retry_counts", {}).get(stage, 0)
        action = decide(result, retry_count, max_retries, threshold)
        new_meta = dict(meta)
        if action == "retry":
            rc = dict(meta.get("retry_counts", {}))
            rc[stage] = rc.get(stage, 0) + 1
            new_meta["retry_counts"] = rc
        # 将决策结果暂存到 meta，供条件边读取（避免在计数已递增后重算）。
        new_meta["_pending_action"] = action
        return {"meta": new_meta}

    def route_after_decision(state: ProductionState) -> str:
        meta = state.get("meta", {})
        action = meta.get("_pending_action", "human")
        return "execute" if action == "retry" else END

    sub.add_node("execute", execute_node)
    sub.add_node("review", review_node)
    sub.add_node("decision", decision_node)
    sub.set_entry_point("execute")
    sub.add_edge("execute", "review")
    sub.add_edge("review", "decision")
    sub.add_conditional_edges("decision", route_after_decision, {"execute": "execute", END: END})
    return sub.compile()
