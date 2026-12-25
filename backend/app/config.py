"""Application settings loaded from environment variables and .env."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for the bot, API, LLM and voice services."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    bot_token: str = ""
    webhook_secret: str = ""
    dashscope_api_key: str = ""
    llm_base_url: str = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
    narrator_model: str = "qwen3.8-flash"
    economy_model: str = "qwen-flash"
    quality_model: str = "qwen3.7-plus"
    tts_model: str = "qwen3-tts-flash"
    asr_model: str = "qwen3-asr-flash"
    domain: str = "localhost"
    data_dir: str = "data"
    static_dir: str = "frontend/dist"
    tts_monthly_char_cap: int = 300_000
    donate_card: str = ""
    donate_sbp_phone: str = ""
    donate_crypto_wallet: str = ""


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings instance."""
    return Settings()
