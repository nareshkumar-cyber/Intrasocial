from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class AISettings(BaseSettings):
    """Configuration for the IntraSocial AI & RAG Engine."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    service_name: str = "intrasocial-ai-engine"
    database_sync_url: str = ""
    internal_service_secret: str = ""
    embedding_model_name: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dimension: int = 384
    reranker_model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    hf_hub_offline: bool = False

    llm_provider: str = "unconfigured"
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model_name: str = ""

    @property
    def is_llm_configured(self) -> bool:
        if self.llm_provider == "unconfigured" or not self.llm_model_name:
            return False
        if self.llm_provider == "openai_compatible":
            return bool(self.llm_base_url and self.llm_api_key)
        if self.llm_provider == "ollama":
            return bool(self.llm_base_url)
        return self.llm_provider == "huggingface_local"

    @property
    def is_database_configured(self) -> bool:
        return bool(self.database_sync_url) and "CHANGE_ME" not in self.database_sync_url


@lru_cache
def get_ai_settings() -> AISettings:
    return AISettings()
