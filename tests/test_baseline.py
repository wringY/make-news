import pytest
from make_news.reflection.baseline import BaselineComparator
from make_news.experience.writer import ExperienceWriter
from make_news.experience.reader import ExperienceReader
from make_news.memory.store import ChromaMemoryStore
from make_news.schema import ReviewResult


def _review(score):
    return ReviewResult(score=score, passed=True, dimensions={}, issues=[], suggestions="x")


@pytest.fixture
def store(tmp_path):
    return ChromaMemoryStore(persist_dir=str(tmp_path / "c"), meta_db=str(tmp_path / "m.db"))


def test_cold_start_when_samples_below_min(store):
    w = ExperienceWriter(store)
    for s in [8.0, 7.5, 9.0]:  # 3 条 < min_samples 5
        w.write("script", _review(s), "passed", "t1")
    cmp = BaselineComparator(ExperienceReader(store), min_samples=5, sigma=1.0)
    rep = cmp.compare("script", 6.0)
    assert rep.sample_size == 3
    assert rep.percentile is None
    assert rep.mean is None
    assert rep.below_baseline is False
    assert "冷启动" in rep.note or "cold" in rep.note.lower() or rep.note != ""


def test_below_baseline_when_low_score(store):
    w = ExperienceWriter(store)
    # 历史均值约 8.0，标准差约 0.5；当前 6.0 < 8.0-1.0*0.5=7.5
    for s in [8.0, 8.0, 8.0, 8.0, 8.0]:
        w.write("script", _review(s), "passed", "t1")
    cmp = BaselineComparator(ExperienceReader(store), min_samples=5, sigma=1.0)
    rep = cmp.compare("script", 6.0)
    assert rep.sample_size == 5
    assert rep.mean is not None
    assert rep.below_baseline is True


def test_not_below_baseline_when_high_score(store):
    w = ExperienceWriter(store)
    for s in [8.0, 8.0, 8.0, 8.0, 8.0]:
        w.write("script", _review(s), "passed", "t1")
    cmp = BaselineComparator(ExperienceReader(store), min_samples=5, sigma=1.0)
    rep = cmp.compare("script", 9.0)
    assert rep.below_baseline is False
    assert rep.percentile is not None
    assert rep.percentile >= 90.0


def test_empty_experience(store):
    cmp = BaselineComparator(ExperienceReader(store), min_samples=5, sigma=1.0)
    rep = cmp.compare("script", 7.0)
    assert rep.sample_size == 0
    assert rep.below_baseline is False
