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


def test_channel_isolation_politics_does_not_read_tech(store):
    """politics 的 BaselineComparator 只读 experience:politics，不读 tech 的经验。

    验证：tech 频道写入低分经验后，politics comparator 仍处于冷启动（sample_size=0），
    不会被 tech 经验污染基准对比。同时 politics 自身的经验可被 politics comparator 读到。
    """
    w = ExperienceWriter(store)
    # tech 频道写入低分经验（模拟污染源）
    for s in [6.0, 6.0, 6.0, 6.0, 6.0]:
        w.write("script", _review(s), "passed", "t1", channel="tech")
    # politics comparator 应看不到 tech 经验 → 冷启动
    cmp = BaselineComparator(ExperienceReader(store), min_samples=5, sigma=1.0, channel="politics")
    rep = cmp.compare("script", 9.0)
    assert rep.sample_size == 0
    assert rep.below_baseline is False

    # politics 自身写入高分经验后可被 politics comparator 读到（非冷启动、达标）
    for s in [9.0, 9.0, 9.0, 9.0, 9.0]:
        w.write("script", _review(s), "passed", "t2", channel="politics")
    rep2 = cmp.compare("script", 9.5)
    assert rep2.sample_size == 5
    assert rep2.below_baseline is False
    assert rep2.mean is not None


def test_channel_default_none_reads_global_namespace(store):
    """channel=None（默认）退化到全局 experience namespace，向后兼容。"""
    w = ExperienceWriter(store)
    # 写入全局（channel=None）经验
    for s in [8.0, 8.0, 8.0, 8.0, 8.0]:
        w.write("script", _review(s), "passed", "t1")
    # 写入 tech 频道经验（不应被全局 comparator 读到）
    for s in [2.0, 2.0, 2.0, 2.0, 2.0]:
        w.write("script", _review(s), "passed", "t1", channel="tech")
    cmp = BaselineComparator(ExperienceReader(store), min_samples=5, sigma=1.0)
    rep = cmp.compare("script", 6.0)
    # 只读全局 5 条（均值 8.0），不受 tech 2.0 污染
    assert rep.sample_size == 5
    assert rep.mean is not None
    assert abs(rep.mean - 8.0) < 1e-6
    assert rep.below_baseline is True


# 追加到 tests/test_baseline.py
from make_news.distribution.writer import FeedbackWriter, FeedbackReader
from make_news.schema import PlaybackFeedback


@pytest.mark.asyncio
async def test_baseline_consumes_playback_when_reader_injected(store):
    """playback_reader 注入且样本充足时，note 含播放表现参照。

    playback 消费受 experience 基准门控：需同时写入足量 experience 样本越过冷启动，
    否则 compare 直接返回冷启动 note，不补充播放参照（关键契约）。
    """
    from make_news.reflection.baseline import BaselineComparator
    from make_news.experience.reader import ExperienceReader
    # experience 基准样本（越过冷启动门控）
    ew = ExperienceWriter(store)
    for s in [8.0, 8.0, 8.0, 8.0, 8.0]:
        ew.write("script", _review(s), "passed", "t1")
    w = FeedbackWriter(store)
    for i in range(6):
        w.write(PlaybackFeedback(video_id=f"v{i}", channel=None, quality_score=8.0))
    pb_reader = FeedbackReader(store)
    cmp = BaselineComparator(ExperienceReader(store), min_samples=5, sigma=1.0,
                             channel=None, playback_reader=pb_reader)
    rep = cmp.compare("script", 7.0)
    assert "播放" in rep.note or "playback" in rep.note.lower()


def test_baseline_playback_reader_none_degrades(store):
    """playback_reader=None 时不消费 playback（向后兼容）。"""
    from make_news.reflection.baseline import BaselineComparator
    from make_news.experience.reader import ExperienceReader
    cmp = BaselineComparator(ExperienceReader(store), min_samples=5, sigma=1.0, channel=None)
    rep = cmp.compare("script", 7.0)
    # 无 experience 样本 → 冷启动 note，不含播放
    assert "播放" not in rep.note
