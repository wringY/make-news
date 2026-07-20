"""上下文管理：裁剪 + 预算控制 + 简单压缩。"""
import re


class ContextManager:
    def __init__(self, token_budget: int = 8000, reserve_output: int = 1024):
        self.token_budget = token_budget
        self.reserve_output = reserve_output

    def estimate_tokens(self, text: str) -> int:
        # 粗略估算：中文字符按 1 token，英文按 0.75 token/word
        if not text:
            return 0
        cjk = len(re.findall(r"[一-鿿]", text))
        ascii_words = len(re.findall(r"[a-zA-Z]+", text))
        return cjk + int(ascii_words * 0.75) + 1

    def _get_field(self, state: dict, path: str):
        cur = state
        for part in path.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                return None
        return cur

    def build(self, state: dict, required: list[str], optional: list[str] | None = None,
              system_prompt: str = "", suggestions: str = "") -> dict:
        """组装调用上下文，按优先级填充预算。"""
        optional = optional or []
        budget = self.token_budget - self.reserve_output - self.estimate_tokens(system_prompt) - self.estimate_tokens(suggestions)
        included = []
        messages_parts = []
        if system_prompt:
            messages_parts.append(system_prompt)
        if suggestions:
            messages_parts.append(f"[反思建议] {suggestions}")

        # 必需字段（始终纳入，预算不足也保留）
        for path in required:
            val = self._get_field(state, path)
            if val is None:
                continue
            text = str(val)
            t = self.estimate_tokens(text)
            messages_parts.append(f"[{path}] {text}")
            included.append(path)
            budget -= t

        # 可选字段按预算纳入
        for path in optional:
            if budget <= 0:
                break
            val = self._get_field(state, path)
            if val is None:
                continue
            text = str(val)
            t = self.estimate_tokens(text)
            if t <= budget:
                messages_parts.append(f"[{path}] {text}")
                included.append(path)
                budget -= t
            else:
                # 尝试压缩：截断
                keep = max(0, int(len(text) * (budget / max(t, 1))))
                if keep > 20:
                    messages_parts.append(f"[{path}](截断) {text[:keep]}...")
                    included.append(path)
                    budget = 0

        return {
            "messages": "\n\n".join(messages_parts),
            "included": included,
            "remaining_budget": budget,
        }
