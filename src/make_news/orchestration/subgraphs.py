"""三段式反思子图：执行 → 评审 → 决策（+ 计数递增）。"""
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

    async def increment_node(state: ProductionState) -> dict:
        """决定 retry 后递增 retry_counts。仅更新 meta，不写任何路由信号。"""
        meta = state.get("meta", {})
        rc = dict(meta.get("retry_counts", {}))
        rc[stage] = rc.get(stage, 0) + 1
        new_meta = dict(meta)
        new_meta["retry_counts"] = rc
        return {"meta": new_meta}

    def route_after_review(state: ProductionState) -> str:
        """基于当前 review 与 retry_counts（尚未递增）重新计算路由。

        - retry：进入 increment_node 递增计数后回到 execute
        - 否则（pass/human）：直接结束
        """
        meta = state.get("meta", {})
        retry_count = meta.get("retry_counts", {}).get(stage, 0)
        result = state["review"][stage]
        action = decide(result, retry_count, max_retries, threshold)
        return "increment" if action == "retry" else END

    sub.add_node("execute", execute_node)
    sub.add_node("review", review_node)
    sub.add_node("increment", increment_node)
    sub.set_entry_point("execute")
    sub.add_edge("execute", "review")
    sub.add_conditional_edges("review", route_after_review, {"increment": "increment", END: END})
    sub.add_edge("increment", "execute")
    return sub.compile()
