import pytest
from make_news.skills.base import SkillRegistry, Skill
from make_news.memory.store import ChromaMemoryStore


class _Base(Skill):
    def execute(self, **kw):
        return None


class OralRewrite(_Base):
    name: str = "oral_rewrite"
    description: str = "把书面文本改写为播报口语"
    tags: list[str] = ["脚本", "改写"]


class FactCheck(_Base):
    name: str = "fact_check"
    description: str = "对脚本中的事实声明做核查"
    tags: list[str] = ["审核", "事实"]


class AssetDedup(_Base):
    name: str = "asset_dedup"
    description: str = "检索记忆库中可复用的素材"
    tags: list[str] = ["素材", "检索"]


@pytest.fixture
def store(tmp_path):
    return ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))


def test_discover_semantic_returns_relevant(store):
    reg = SkillRegistry(store=store)
    reg.register(OralRewrite())
    reg.register(FactCheck())
    reg.register(AssetDedup())
    # 任务：改写脚本为口语 → oral_rewrite 应在 top
    results = reg.discover("把脚本改成口语化播报", k=3)
    names = [s.name for s in results]
    assert "oral_rewrite" in names
    assert names[0] == "oral_rewrite"


def test_discover_without_store_degrades_to_keyword():
    reg = SkillRegistry()  # store=None
    reg.register(OralRewrite())
    reg.register(FactCheck())
    results = reg.discover("事实核查")
    names = [s.name for s in results]
    assert "fact_check" in names  # 关键词匹配 description 含"事实"


def test_register_without_store_does_not_index():
    # store=None 时 register 不应报错，仍可 get
    reg = SkillRegistry()
    reg.register(OralRewrite())
    assert reg.get("oral_rewrite") is not None


def test_discover_empty_registry(store):
    reg = SkillRegistry(store=store)
    assert reg.discover("anything") == []


def test_backward_compat_search_still_works():
    reg = SkillRegistry()
    reg.register(OralRewrite())
    reg.register(FactCheck())
    # 现有 search 方法仍工作
    results = reg.search("改写", tags=None)
    assert any(s.name == "oral_rewrite" for s in results)
