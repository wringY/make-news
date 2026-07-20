import pytest
from make_news.skills.base import Skill, SkillRegistry
from make_news.skills.sensitive_scan import SensitiveScanSkill
from make_news.skills.fact_check import FactCheckSkill
from make_news.skills.asset_dedup import AssetDedupSkill
from make_news.skills.oral_rewrite import OralRewriteSkill
from make_news.skills.intro_caption import IntroCaptionSkill
from make_news.memory.store import ChromaMemoryStore
from make_news.providers.llm import StubLLM

def test_sensitive_scan_detects():
    skill = SensitiveScanSkill(words=["敏感词1"])
    result = skill.execute(text="这是敏感词1的句子")
    assert result["hit"] is True
    assert "敏感词1" in result["matches"]

def test_sensitive_scan_clean():
    skill = SensitiveScanSkill(words=["敏感词1"])
    assert skill.execute(text="正常文本")["hit"] is False

@pytest.mark.asyncio
async def test_asset_dedup_finds_existing(tmp_path):
    store = ChromaMemoryStore(persist_dir=str(tmp_path/"c"), meta_db=str(tmp_path/"m.db"))
    from make_news.schema import MemoryItem
    store.add(MemoryItem(id="a1", namespace="materials", content="红色背景图", metadata={"path":"/x.png"}))
    skill = AssetDedupSkill(store=store)
    result = await skill.execute(query="红色的图")
    assert result["hit"] is True
    assert result["path"] == "/x.png"

@pytest.mark.asyncio
async def test_oral_rewrite_uses_llm():
    llm = StubLLM()
    skill = OralRewriteSkill(llm=llm)
    out = await skill.execute(text="据新华社报道")
    assert isinstance(out, str)

def test_registry_register_and_get():
    reg = SkillRegistry()
    reg.register(SensitiveScanSkill(words=["x"]))
    assert reg.get("sensitive_scan") is not None

def test_registry_search_by_tag():
    reg = SkillRegistry()
    reg.register(SensitiveScanSkill(words=["x"]))
    results = reg.search("扫描", tags=None)
    assert any(s.name == "sensitive_scan" for s in results)

def test_intro_caption_generates_text():
    skill = IntroCaptionSkill(channel_name="测试频道")
    out = skill.execute(topic="今日要闻")
    assert "测试频道" in out
