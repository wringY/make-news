# src/make_news/orchestration/main_graph.py
"""主图组装：采集→研报→脚本(反思)→分镜→素材→合成→终审→输出。

跨任务契约（Task 12）：ProductionState 是 dict 视图——各字段是 model_dump() 后的 dict。
因此本图中所有节点写回 state 的模型值都必须先 .model_dump()，所有读 state 字段
一律用 dict 下标（而非属性访问）。brief 给出的参考实现违反了该契约，本文件在保持
brief 整体结构的前提下做了最小修正（详见 task-17-report.md 的 concerns 一节）。
"""
import uuid
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver
from make_news.orchestration.state import ProductionState, make_initial_state
from make_news.orchestration.subgraphs import build_reflective_subgraph
from make_news.orchestration.asset_node import generate_assets, compose_video_node
from make_news.providers.llm import get_llm
from make_news.providers.tts import get_tts
from make_news.providers.image import get_image
from make_news.providers.reviewer import get_reviewer
from make_news.agents.researcher import ResearcherAgent
from make_news.agents.scriptwriter import ScriptwriterAgent
from make_news.agents.storyboard import StoryboardAgent
from make_news.agents.reviewer import ReviewerAgent
from make_news.context.manager import ContextManager
from make_news.memory.store import ChromaMemoryStore
from make_news.safety.guard import SafetyGuard
from make_news.config import Config
from make_news.reflection.baseline import BaselineComparator
from make_news.experience.writer import ExperienceWriter
from make_news.experience.reader import ExperienceReader
from make_news.agents.multi_role_reviewer import build_reviewer
from make_news.middleware.base import with_middleware, NodeContext
from make_news.orchestration.middleware_loader import build_middleware_chain
from make_news.observability.langfuse_client import LangfuseClient


async def collect_node(state: ProductionState) -> dict:
    """采集 + 输入安全校验。"""
    guard = SafetyGuard()
    # state["news_item"] 是 dict 视图，用下标取 raw。
    news_item = state["news_item"]
    raw = news_item.get("raw", "")
    r = guard.check_input({"text": raw}, source="rss")
    if not r.passed:
        raise RuntimeError(f"输入校验失败: {r.findings}")
    summary = raw[:100]
    # 修正：news_item 是 dict，不能属性赋值；复制后改 summary。
    new_news = dict(news_item)
    new_news["summary"] = summary
    return {"news_item": new_news}


def make_research_node(channel: str | None = None):
    """研报节点工厂：返回闭包，get_llm 用频道级模型选择。

    channel=None 时 get_llm(channel=None) 退化到 Config.models()（向后兼容）。
    """
    async def research_node(state: ProductionState) -> dict:
        agent = ResearcherAgent(llm=get_llm(channel=channel), ctx_mgr=ContextManager())
        report = await agent.run(state)
        # 修正：写回 state 的模型值必须 model_dump()（brief 直接 return report 违反 dict 视图契约）。
        return {"research": report.model_dump()}
    return research_node


async def script_subgraph_factory(store, channel=None):
    cfg = Config.pipeline(channel)
    reflection = cfg["reflection"]
    threshold = reflection["thresholds"]["script"]
    max_retries = reflection["max_retries"]
    baseline_cfg = reflection.get("baseline", {})
    from make_news.distribution.writer import FeedbackReader
    comparator = BaselineComparator(
        ExperienceReader(store),
        min_samples=baseline_cfg.get("min_samples", 5),
        sigma=baseline_cfg.get("sigma", 1.0),
        channel=channel,
        playback_reader=FeedbackReader(store) if store is not None else None,
    ) if store is not None else None
    writer = ExperienceWriter(store) if store is not None else None
    max_baseline_retries = baseline_cfg.get("max_baseline_retries", 1)

    async def execute(state, suggestions=""):
        agent = ScriptwriterAgent(llm=get_llm(channel=channel), ctx_mgr=ContextManager(), suggestions=suggestions)
        script = await agent.run(state)
        # 修正：写回 state 的 Script 必须 model_dump()（brief 直接 return script 违反契约）。
        return {"script": script.model_dump()}

    async def review(state):
        reviewer = build_reviewer("script", get_llm(channel=channel))
        return await reviewer.run(state)

    return build_reflective_subgraph(
        execute, review, stage="script", threshold=threshold, max_retries=max_retries,
        comparator=comparator, writer=writer, max_baseline_retries=max_baseline_retries,
        channel=channel,
    )


def make_storyboard_node(channel: str | None = None):
    """分镜节点工厂：返回闭包，get_llm 用频道级模型选择。

    channel=None 时 get_llm(channel=None) 退化到 Config.models()（向后兼容）。
    """
    async def storyboard_node(state: ProductionState) -> dict:
        agent = StoryboardAgent(llm=get_llm(channel=channel), ctx_mgr=ContextManager())
        sb = await agent.run(state)
        # 修正：Storyboard 写回 state 必须 model_dump()。
        return {"storyboard": sb.model_dump()}
    return storyboard_node


# 向后兼容：模块级 research_node/storyboard_node（现有测试直接调用，channel=None 默认）。
async def research_node(state: ProductionState) -> dict:
    return await make_research_node(None)(state)


async def storyboard_node(state: ProductionState) -> dict:
    return await make_storyboard_node(None)(state)


def make_assets_node(audio_dir, image_dir, store, channel=None):
    async def assets_node(state: ProductionState) -> dict:
        img_provider = get_image()
        # 让占位图像 provider 把图片写到指定 image_dir。
        if hasattr(img_provider, "out_dir"):
            img_provider.out_dir = image_dir
        # TTS 接入：仍调 get_tts()（保留 mg.get_tts 的 patch 点，测试用 FakeTTS 绕过 edge-tts 503），
        # 同时让频道 voice 生效——从合并配置 Config.pipeline(channel) 读 tts.voice，
        # 覆盖 get_tts() 返回的 EdgeTTSProvider.voice。channel=None 时合并配置无 tts 段，
        # voice 保持 get_tts() 默认值（向后兼容）。
        tts = get_tts()
        ch_cfg = Config.pipeline(channel)
        voice = ch_cfg.get("tts", {}).get("voice")
        if voice is not None and hasattr(tts, "voice"):
            tts.voice = voice
        assets = await generate_assets(state, tts=tts, image_provider=img_provider,
                                       audio_dir=audio_dir, store=store, channel=channel)
        # 修正：generate_assets 返回 AssetManifest 模型，写回 state 必须 model_dump()。
        return {"assets": assets.model_dump()}
    return assets_node


def make_compose_node(out_path, duration_per_image=3.0):
    async def compose_node(state: ProductionState) -> dict:
        video = await compose_video_node(state, out_path=out_path, duration_per_image=duration_per_image)
        # 修正：compose_video_node 返回 VideoArtifact 模型，写回 state 必须 model_dump()。
        return {"video": video.model_dump()}
    return compose_node


def make_review_node(channel=None):
    """终审节点工厂：返回闭包，SafetyGuard 用合并配置敏感词。

    channel=None 时合并配置无 safety.sensitive_words，SafetyGuard 回退到
    Config.safety() 的 sensitive_words（向后兼容）。
    """
    async def review_final_node(state: ProductionState) -> dict:
        """终审：注入第三方审核，await check_content，汇总安全检查。critical 走 human_review。"""
        ch_cfg = Config.pipeline(channel)
        sensitive_words = ch_cfg.get("safety", {}).get("sensitive_words")
        guard = SafetyGuard(sensitive_words=sensitive_words, reviewer=get_reviewer())
        findings_pre = []
        # 修正：state["script"] 是 dict 视图，brief 用属性访问 state["script"].final 会失败；
        # 改为 dict 下标取 "final"。
        script = state.get("script") or {}
        if script:
            final_text = script.get("final", "") if isinstance(script, dict) else getattr(script, "final", "")
            findings_pre.append(await guard.check_content(final_text, stage="script"))
        gate = guard.final_gate({"findings_pre": findings_pre})
        if not gate.passed:
            raise RuntimeError(f"终审未通过: risk={gate.risk_level} action={gate.action}")
        return {}
    return review_final_node


# 向后兼容：模块级 review_final_node（现有测试直接调用，channel=None 默认）。
async def review_final_node(state: ProductionState) -> dict:
    return await make_review_node(None)(state)


def build_main_graph(checkpointer=None, out_path="data/output/news.mp4",
                     audio_dir="data/output/audio", image_dir="data/output/images",
                     store=None, tracing_client=None, interrupt_before=None,
                     channel: str | None = None):
    """组装并编译主图。

    interrupt_before: 节点名列表，在这些节点前中断（测试中途崩溃恢复用）。
    channel: 频道名，None 用全局配置，具名用合并后频道配置。
    """
    graph = StateGraph(ProductionState)
    script_sg = None

    async def script_wrapper(state):
        # 反思子图返回完整 state（非 patch）；LangGraph channel 合并时其 patch 覆盖主图
        # 同名字段。子图内部 review["script"] 存 ReviewResult 实例（Task 15 契约，自洽）。
        nonlocal script_sg
        if script_sg is None:
            script_sg = await script_subgraph_factory(store, channel)
        return await script_sg.ainvoke(state)

    app_config = Config.pipeline(channel)  # 合并后配置
    # tracing_client 未传时从环境变量创建（无凭证降级 Noop）
    if tracing_client is None:
        tracing_client = LangfuseClient.from_env()

    # 全链路共享 trace_id：build_main_graph 生成一次，注入所有节点的 NodeContext。
    # 这样 TracingMiddleware 的 `if not ctx.trace_id` 为 False（已有值），不会为每节点
    # 重新生成 trace_id，从而在 Langfuse 上呈现 1 条贯穿全链路的 trace（而非 7 条独立 trace）。
    # span_id 仍由各节点独立生成（span_id 不需要贯穿，只有 trace_id 贯穿）。
    shared_trace_id = uuid.uuid4().hex

    def _wrap(name, fn):
        # with_middleware 把节点包成洋葱：middlewares[0] 最外层。
        # 注意：中间件洋葱协议（middleware/base.py）的节点签名是 (NodeContext) -> result，
        # 而 LangGraph 主图节点签名是 (state dict) -> state patch dict。brief 给出的
        # `_wrap(name, fn) = with_middleware(fn, chain)` 直接把 LangGraph 节点喂给洋葱，
        # 会导致中间件拿到 state dict 当作 ctx（LoggingMiddleware/TracingMiddleware 访问
        # ctx.node_name 立即 AttributeError）。因此这里加一层适配：构造 NodeContext
        # 喂给洋葱，洋葱内层调用 fn(ctx.state) 获取 LangGraph state patch 并原样返回。
        wrapped = with_middleware(lambda ctx: fn(ctx.state),
                                  build_middleware_chain(name, app_config, tracing_client))

        async def langgraph_node(state):
            ctx = NodeContext(node_name=name, state=state, trace_id=shared_trace_id)
            return await wrapped(ctx)

        return langgraph_node

    graph.add_node("collect", _wrap("collect", collect_node))
    graph.add_node("research", _wrap("research", make_research_node(channel)))
    graph.add_node("script", _wrap("script", script_wrapper))
    graph.add_node("storyboard", _wrap("storyboard", make_storyboard_node(channel)))
    graph.add_node("assets", _wrap("assets", make_assets_node(audio_dir, image_dir, store, channel)))
    graph.add_node("compose", _wrap("compose", make_compose_node(out_path)))
    graph.add_node("review", _wrap("review", make_review_node(channel)))

    graph.set_entry_point("collect")
    graph.add_edge("collect", "research")
    graph.add_edge("research", "script")
    graph.add_edge("script", "storyboard")
    graph.add_edge("storyboard", "assets")
    graph.add_edge("assets", "compose")
    graph.add_edge("compose", "review")
    graph.add_edge("review", END)

    return graph.compile(checkpointer=checkpointer, interrupt_before=interrupt_before or ())


async def run_pipeline(news_raw: str, url: str = "", out_path: str = "data/output/news.mp4",
                       audio_dir: str = "data/output/audio", image_dir: str = "data/output/images",
                       task_id: str = "task1",
                       checkpoint_db: str | None = None,
                       channel: str | None = None) -> ProductionState:
    """端到端入口：组装主图并执行，返回最终 state（dict 视图）。

    checkpoint_db=None 时用 MemorySaver（向后兼容第一阶段）；
    checkpoint_db 给定路径时用 AsyncSqliteSaver 持久化断点恢复。
    """
    import os
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    os.makedirs(audio_dir, exist_ok=True)
    from make_news.execution.channel_manager import ChannelManager
    cm = ChannelManager()
    paths = cm.memory_paths(channel)
    store = ChromaMemoryStore(persist_dir=paths["chroma"], meta_db=paths["meta_db"])
    state = make_initial_state(task_id=task_id, news_raw=news_raw, url=url)
    config = {"configurable": {"thread_id": task_id}}

    if checkpoint_db is not None:
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
        os.makedirs(os.path.dirname(checkpoint_db) or ".", exist_ok=True)
        async with AsyncSqliteSaver.from_conn_string(checkpoint_db) as checkpointer:
            await checkpointer.setup()
            app = build_main_graph(checkpointer=checkpointer, out_path=out_path,
                                   audio_dir=audio_dir, image_dir=image_dir, store=store,
                                   channel=channel)
            # 断点恢复：检查该 thread_id 是否已有 checkpoint。
            # 有（含终态或中途）→ ainvoke(None) 从 checkpoint 续跑，skip 已完成节点；
            # 无（首次）→ ainvoke(state) 起新跑。
            existing = await app.aget_state(config)
            if existing is not None and (existing.next or existing.values):
                result = await app.ainvoke(None, config=config)
            else:
                result = await app.ainvoke(state, config=config)
        return result
    else:
        checkpointer = MemorySaver()
        app = build_main_graph(checkpointer=checkpointer, out_path=out_path,
                               audio_dir=audio_dir, image_dir=image_dir, store=store,
                               channel=channel)
        result = await app.ainvoke(state, config=config)
        return result
