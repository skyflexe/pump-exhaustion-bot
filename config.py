from pydantic_settings import BaseSettings
from pydantic import Field
from typing import List


class Settings(BaseSettings):
    telegram_bot_token: str = Field(default="", env="TELEGRAM_BOT_TOKEN")
    telegram_chat_id: str = Field(default="", env="TELEGRAM_CHAT_ID")
    allowed_user_ids: str = Field(default="", env="ALLOWED_USER_IDS")

    scan_interval_minutes: int = Field(default=10, env="SCAN_INTERVAL_MINUTES")
    monitor_interval_seconds: int = Field(default=60, env="MONITOR_INTERVAL_SECONDS")
    pump_threshold_24h: float = Field(default=80.0, env="PUMP_THRESHOLD_24H")
    oi_drop_threshold_pct: float = Field(default=8.0, env="OI_DROP_THRESHOLD_PCT")
    min_volume_usdt: float = Field(default=5_000_000, env="MIN_VOLUME_USDT")

    watchlist_file: str = "data/watchlist.json"
    state_file: str = "data/state.json"

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"

    @property
    def allowed_ids(self) -> List[int]:
        if not self.allowed_user_ids.strip():
            return []
        return [int(x.strip()) for x in self.allowed_user_ids.split(",") if x.strip()]


settings = Settings()
