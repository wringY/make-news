"""记忆 namespace 按频道隔离：频道相关 namespace 加前缀，全局 namespace 不变。"""


def _namespace(namespace: str, channel: str | None) -> str:
    """频道相关 namespace 加频道前缀，全局 namespace 不变。

    experience/materials/playback 按频道隔离；skills 等全局共享。
    channel=None 时无前缀（向后兼容）。
    """
    if namespace in ("experience", "materials", "playback"):
        return f"{namespace}:{channel}" if channel else namespace
    return namespace
