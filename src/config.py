"""
Application configuration using pydantic-settings.
Supports local .env files and Azure Key Vault secret injection.
"""
from functools import lru_cache
from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_env: str = Field(default="development")
    app_secret_key: str = Field(default="change-me-in-production")
    log_level: str = Field(default="INFO")

    # Azure OpenAI
    azure_openai_endpoint: Optional[str] = None
    azure_openai_api_key: Optional[str] = None
    azure_openai_deployment: str = Field(default="gpt-4o")
    azure_openai_api_version: str = Field(default="2024-02-01")

    # Azure Document Intelligence
    azure_document_intelligence_endpoint: Optional[str] = None
    azure_document_intelligence_key: Optional[str] = None

    # Azure Key Vault
    azure_key_vault_url: Optional[str] = None
    use_key_vault: bool = Field(default=False)

    # Database
    database_url: str = Field(
        default="sqlite+aiosqlite:///./graph_kyc_mix.db"
    )

    # AI Governance thresholds
    confidence_threshold: float = Field(default=0.90)
    risk_score_high_threshold: int = Field(default=50)
    risk_score_medium_threshold: int = Field(default=25)
    risk_score_very_high_threshold: int = Field(default=75)

    # Demo / offline mode
    offline_demo_mode: bool = Field(default=True)

    # Public regulatory datasets
    fatf_public_lists_enabled: bool = Field(default=True)
    pep_data_url: Optional[str] = None

    # Notifications
    teams_webhook_url: Optional[str] = None
    slack_webhook_url: Optional[str] = None

    # Redis
    redis_url: str = Field(default="redis://localhost:6379/0")

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def llm_available(self) -> bool:
        return bool(self.azure_openai_endpoint and self.azure_openai_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
