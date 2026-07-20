import pytest
from make_news.memory.store import ChromaMemoryStore
from make_news.schema import MemoryItem

@pytest.fixture
def store(tmp_path):
    return ChromaMemoryStore(persist_dir=str(tmp_path / "chroma"), meta_db=str(tmp_path / "meta.db"))

def test_add_and_get(store):
    m = MemoryItem(id="m1", namespace="materials", content="一张红色背景图", metadata={"tag":"red"})
    store.add(m)
    got = store.get("materials", "m1")
    assert got.content == "一张红色背景图"

def test_search_returns_relevant(store):
    store.add(MemoryItem(id="m1", namespace="materials", content="红色背景图片", metadata={}))
    store.add(MemoryItem(id="m2", namespace="materials", content="蓝色背景图片", metadata={}))
    results = store.search("materials", "红色的图", k=2)
    ids = [r.id for r in results]
    assert "m1" in ids

def test_search_empty_namespace(store):
    assert store.search("nonexistent", "x", k=5) == []

def test_get_missing_returns_none(store):
    assert store.get("materials", "nope") is None
