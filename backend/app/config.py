from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://orqo:orqo_dev_only@127.0.0.1:55442/orqo"
    redis_url: str | None = None  # optional; in-memory fallback when unset
    jwt_secret: str = "CHANGE_ME_dev_only_secret_at_least_32_bytes_long"
    access_token_minutes: int = 30
    refresh_token_days: int = 7
    cors_origins: str = "http://localhost:5173"
    environment: str = "dev"  # dev | prod

    # storage
    storage_backend: str = "local"  # local | s3
    storage_local_dir: str = "./storage"
    s3_endpoint_url: str | None = None
    s3_bucket: str = "orqo-documents"
    s3_access_key: str | None = None
    s3_secret_key: str | None = None
    max_upload_mb: int = 15

    # AI
    llm_provider: str = "none"  # none | anthropic
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-sonnet-5-5"

    # code execution
    exec_backend: str = "docker"  # docker | judge0
    judge0_url: str | None = None
    judge0_auth_token: str | None = None
    exec_time_limit_s: float = 5.0
    exec_memory_mb: int = 256
    exec_max_queue_per_student: int = 3
    exec_rate_limit_per_min: int = 20
    exec_max_output_bytes: int = 65536

    max_inflight_requests: int = 32       # keep <= DB pool_size + max_overflow per API worker
    admission_wait_seconds: float = 20.0
    login_rate_limit_per_min: int = 20
    exam_autosave_rate_per_min: int = 240

    @property
    def is_prod(self) -> bool:
        return self.environment == "prod"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.is_prod and s.jwt_secret.startswith("CHANGE_ME"):
        raise RuntimeError("JWT_SECRET must be set in production")
    return s
