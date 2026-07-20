# src/make_news/safety/guard.py
"""统一安全防护拦截层。"""
from typing import Literal
from pydantic import BaseModel, Field
from make_news.config import Config


class Finding(BaseModel):
    kind: str
    location: str = ""
    severity: Literal["low", "medium", "high", "critical"]
    description: str
    action: Literal["pass", "warn", "block", "human_review"] = "warn"


class SafetyResult(BaseModel):
    passed: bool
    risk_level: Literal["none", "low", "medium", "high", "critical"] = "none"
    findings: list[Finding] = Field(default_factory=list)
    action: Literal["pass", "warn", "block", "human_review"] = "pass"


_SEVERITY_RANK = {"none": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}
_ACTION_FROM_SEVERITY = {
    "low": "warn", "medium": "warn", "high": "block", "critical": "block"
}


class SafetyGuard:
    def __init__(self, sensitive_words: list[str] | None = None, max_length: int | None = None):
        cfg = Config.safety()
        self.enabled = cfg.get("enabled", True)
        self.sensitive_words = sensitive_words if sensitive_words is not None else cfg.get("sensitive_words", [])
        self.max_length = max_length if max_length is not None else cfg.get("input_validation", {}).get("max_length", 50000)

    def check_input(self, payload: dict, source: str = "rss") -> SafetyResult:
        if not self.enabled:
            return SafetyResult(passed=True)
        text = str(payload.get("text", ""))
        findings = []
        if len(text) > self.max_length:
            findings.append(Finding(kind="input_length", severity="high",
                                    description=f"输入超长 {len(text)} > {self.max_length}", action="block"))
        return self._build(findings)

    def check_content(self, content: str, stage: str = "") -> SafetyResult:
        if not self.enabled:
            return SafetyResult(passed=True)
        findings = []
        for w in self.sensitive_words:
            if w and w in content:
                findings.append(Finding(kind="sensitive_word", location=stage,
                                        severity="high", description=f"命中敏感词: {w}", action="block"))
        return self._build(findings)

    def final_gate(self, context: dict) -> SafetyResult:
        """终审：汇总前面各环节的检查结果。"""
        pre = context.get("findings_pre", [])
        worst = "none"
        for r in pre:
            if isinstance(r, SafetyResult) and r.risk_level != "none":
                if _SEVERITY_RANK[r.risk_level] > _SEVERITY_RANK[worst]:
                    worst = r.risk_level
        passed = worst in ("none", "low")
        action = _ACTION_FROM_SEVERITY.get(worst, "pass") if worst != "none" else "pass"
        if worst == "critical":
            action = "human_review"
        return SafetyResult(passed=passed, risk_level=worst, action=action)

    def _build(self, findings: list[Finding]) -> SafetyResult:
        if not findings:
            return SafetyResult(passed=True, risk_level="none", action="pass")
        worst = max(findings, key=lambda f: _SEVERITY_RANK[f.severity])
        return SafetyResult(
            passed=worst.action not in ("block", "human_review"),
            risk_level=worst.severity,
            findings=findings,
            action=worst.action,
        )
