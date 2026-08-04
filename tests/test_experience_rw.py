import pytest
from make_news.experience.writer import ExperienceWriter
from make_news.experience.reader import ExperienceReader
from make_news.memory.store import ChromaMemoryStore
from make_news.schema import ReviewResult, Issue


def _review(score=8.0, passed=True):
    return ReviewResult(
        score=score, passed=passed, dimensions={"d": score},
        issues=[Issue(location="script", severity="medium", description="x")],
        suggestions="改一下",
    )


@pytest.fixture
def store(tmp_path):
    return ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))


def test_writer_returns_id_and_reader_finds(store):
    w = ExperienceWriter(store)
    rid = w.write("script", _review(), "passed", "t1")
    assert rid
    r = ExperienceReader(store)
    records = r.recent("script", k=10)
    assert len(records) == 1
    assert records[0].stage == "script"
    assert records[0].score == 8.0
    assert records[0].outcome == "passed"
    assert records[0].task_id == "t1"


def test_reader_filters_by_stage(store):
    w = ExperienceWriter(store)
    r = ExperienceReader(store)
    w.write("script", _review(), "passed", "t1")
    w.write("storyboard", _review(7.0), "passed", "t1")
    w.write("script", _review(6.0, False), "retried", "t2")
    script_records = r.recent("script", k=20)
    assert all(rec.stage == "script" for rec in script_records)
    assert len(script_records) == 2


def test_reader_empty_when_no_data(store):
    r = ExperienceReader(store)
    assert r.recent("script") == []


# --- channel 隔离测试 ---
from make_news.schema import ReviewResult  # noqa: E402


def _review_channel(score=8.0):
    return ReviewResult(score=score, passed=True, dimensions={}, issues=[], suggestions="x")


def test_writer_reader_channel_isolation(tmp_path):
    """politics 写 experience，tech 检索不到（隔离）。"""
    store = ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))
    w = ExperienceWriter(store)
    r = ExperienceReader(store)
    w.write("script", _review_channel(), "passed", "t1", channel="politics")
    w.write("script", _review_channel(), "passed", "t2", channel="tech")
    pol = r.recent("script", channel="politics")
    tech = r.recent("script", channel="tech")
    assert len(pol) == 1
    assert len(tech) == 1
    assert pol[0].task_id == "t1"
    assert tech[0].task_id == "t2"


def test_writer_reader_channel_none_global(tmp_path):
    """channel=None 用全局 experience（向后兼容）。"""
    store = ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))
    w = ExperienceWriter(store)
    r = ExperienceReader(store)
    w.write("script", _review_channel(), "passed", "t1", channel=None)
    records = r.recent("script", channel=None)
    assert len(records) == 1
    assert records[0].task_id == "t1"
