"""共享 pytest 配置。"""
import os

# 禁用 ChromaDB telemetry，避免测试中的网络调用与噪音。
os.environ.setdefault("CHROMA_TELEMETRY_DISABLED", "1")
