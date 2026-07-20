from make_news.skills.base import Skill

class FactCheckSkill(Skill):
    name: str = "fact_check"
    description: str = "对脚本中的关键事实声明做核查，标记存疑项"
    tags: list[str] = ["审核", "事实"]

    def execute(self, claims: list[str] | None = None, **kwargs) -> dict:
        # MVP 简化版：标记含数字/日期的声明为"存疑"，需人工核对
        if not claims:
            return {"verified": [], "doubtful": []}
        doubtful = [c for c in claims if any(ch.isdigit() for ch in c)]
        verified = [c for c in claims if c not in doubtful]
        return {"verified": verified, "doubtful": doubtful}
