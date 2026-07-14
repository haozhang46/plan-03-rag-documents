from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_SKILLS_ROOT = _REPO_ROOT / "skills"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_REPO_ROOT / ".env"), extra="ignore"
    )

    app_name: str = "agent-flow"
    database_url: str = "postgresql://agent:agent@localhost:5432/agentflow"
    # auto = 先试 Postgres，连不上则用 MemorySaver（本地无 Docker 时）
    checkpointer: str = "auto"
    openai_api_key: str | None = None
    anthropic_api_key: str | None = None
    deepseek_api_key: str | None = None
    deepseek_base_url: str = "https://api.deepseek.com/v1"
    default_llm_provider: str = "openai"
    default_model: str = "gpt-4o-mini"
    # DeepSeek V4 thinking / chain-of-thought (ignored by other providers)
    llm_thinking_enabled: bool = True
    llm_reasoning_effort: Literal["high", "max"] = "high"
    skills_root: str = str(_DEFAULT_SKILLS_ROOT)
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str = "https://cloud.langfuse.com"
    langfuse_enabled: bool = False
    supervisor_mode: Literal["off", "llm"] = "off"
    dispatch_mode: Literal["sequential", "parallel"] = "sequential"
    review_mode: Literal["off", "on"] = "off"
    summary_token_threshold: int = 4000
    tenant_mode: bool = False
    jwt_secret: str | None = None

    @property
    def effective_jwt_secret(self) -> str:
        """Return jwt_secret or a dev fallback for local/tenant-disabled mode."""
        if self.jwt_secret:
            return self.jwt_secret
        if self.local_mode or not self.tenant_mode:
            return "dev-fallback-jwt-secret-do-not-use-in-production"
        return ""  # caller will see falsy and raise
    jwt_expires_minutes: int = 60 * 24 * 7
    rate_limit_rpm: int = 60
    rag_backend: Literal["ragflow"] = "ragflow"
    ragflow_base_url: str = "http://localhost"
    langflow_base_url: str = ""
    ragflow_api_key: str | None = None
    ragflow_top_k: int = 5
    # Comma-separated RAGFlow dataset (knowledge base) IDs used when the client omits dataset_ids
    ragflow_default_dataset_ids: str = ""
    admin_api_key: str | None = None
    web_search_enabled: bool = False
    searxng_base_url: str = "http://localhost:8080"
    web_search_top_k: int = 5
    web_search_intent_mode: Literal["llm", "heuristic"] = "llm"
    pfm_base_url: str | None = None
    pfm_service_token: str | None = None
    local_mode: bool = False
    desktop_executor_url: str = "http://127.0.0.1:17351"
    workspace_root: str = "."
    react_max_iterations: int = 25
    react_max_tool_loops: int = 3
    sidecar_port: int = 8765

@lru_cache
def get_settings() -> Settings:
    return Settings()


def get_ragflow_default_dataset_ids() -> list[str]:
    raw = get_settings().ragflow_default_dataset_ids
    if not raw.strip():
        return []
    return [part.strip() for part in raw.split(",") if part.strip()]
