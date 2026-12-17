import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

MODEL = "反詐中心模型"
ENV = Path(__file__).resolve().parents[1] / ".env"


@dataclass(frozen=True)
class Settings:
    key: str = field(repr=False)
    access: str = field(repr=False)
    refresh: str = field(default="", repr=False)
    host: str = "127.0.0.1"
    port: int = 8088
    concurrency: int = 4
    timeout: int = 60

    def __post_init__(self):
        if not self.key or not self.access or self.key in (self.access, self.refresh):
            raise ValueError("請設定獨立的 PROXY_API_KEY 和 FANZHA_ACCESS_TOKEN")
        for token in (self.key, self.access, self.refresh):
            if token and (not token.isascii() or not token.isprintable() or " " in token):
                raise ValueError("憑證必須為無空白的可列印 ASCII")
        if not (1 <= self.concurrency <= 64 and 1 <= self.timeout <= 600
                and 1 <= self.port <= 65535):
            raise ValueError("連線設定超出範圍")

    @classmethod
    def load(cls, path=ENV):
        env = {**dotenv_values(path, encoding="utf-8-sig", interpolate=False), **os.environ}
        try:
            port = int(env.get("PORT", 8088))
            concurrency = int(env.get("MAX_CONCURRENCY", 4))
            timeout = int(env.get("TIMEOUT_SECONDS", 60))
        except (ValueError, TypeError):
            raise ValueError("請檢查 PORT、MAX_CONCURRENCY、TIMEOUT_SECONDS") from None
        return cls(env.get("PROXY_API_KEY"), env.get("FANZHA_ACCESS_TOKEN"),
                   env.get("FANZHA_REFRESH_TOKEN") or "", env.get("HOST", "127.0.0.1"),
                   port, concurrency, timeout)
