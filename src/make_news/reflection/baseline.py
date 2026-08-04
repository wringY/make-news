"""基准对比：当前分数 vs 同环节历史分布。"""
from make_news.experience.reader import ExperienceReader
from make_news.schema import BaselineReport


class BaselineComparator:
    def __init__(self, reader: ExperienceReader, min_samples: int = 5, sigma: float = 1.0, channel: str | None = None):
        self.reader = reader
        self.min_samples = min_samples
        self.sigma = sigma
        self._channel = channel

    def compare(self, stage: str, score: float) -> BaselineReport:
        records = self.reader.recent(stage, channel=self._channel, k=100)
        n = len(records)
        if n < self.min_samples:
            return BaselineReport(sample_size=n, note=f"冷启动：样本 {n} < {self.min_samples}，无历史基准")
        scores = sorted(r.score for r in records)
        mean = sum(scores) / n
        var = sum((s - mean) ** 2 for s in scores) / n
        std = var ** 0.5
        # 分位：当前分数在排序历史中的百分位
        below = sum(1 for s in scores if s < score)
        percentile = (below / n) * 100.0
        threshold = mean - self.sigma * std
        below_baseline = score < threshold
        note = (f"历史均值 {mean:.2f}，标准差 {std:.2f}，当前 {score} "
                f"({'低于基准' if below_baseline else '达标'})")
        return BaselineReport(
            sample_size=n, percentile=percentile, mean=mean, std=std,
            below_baseline=below_baseline, note=note,
        )
