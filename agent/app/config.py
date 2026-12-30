from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Provider keys default to empty: a missing one affects only its own path."""

    model_config = SettingsConfigDict(env_file=("../.env", ".env"), env_ignore_empty=True, extra="ignore")

    internal_token: str = Field(min_length=1)
    service_auth: Literal["off", "google"] = "off"
    auth_service_url: str = Field(pattern=r"^https?://")
    chat_service_url: str = Field(pattern=r"^https?://")
    redis_url: str = Field(min_length=1)

    groq_api_key: str = ""
    google_api_key: str = ""
    openrouter_api_key: str = ""
    tavily_api_key: str = ""

    chat_model: str = "groq:openai/gpt-oss-120b"
    coding_model: str = "groq:openai/gpt-oss-120b"
    documents_model: str = "groq:openai/gpt-oss-120b"
    router_model: str = "groq:openai/gpt-oss-20b"
    fallback_model: str = "groq:openai/gpt-oss-20b"
    vision_model: str = "google:gemini-3.5-flash-lite"
    llm_timeout_seconds: float = Field(default=90, gt=0)

    daily_request_cap: int = Field(default=1500, ge=1)
    max_upload_mb: int = Field(default=20, ge=1)
    max_prompt_chars: int = Field(default=8000, ge=1)

    embedding_model: str = "gemini-embedding-001"
    embedding_dim: int = Field(default=768, ge=1)
    # When set, document vectors go to PostgreSQL (pgvector) and Qdrant is not used.
    agent_database_url: str = Field(default="", pattern=r"^(postgresql(\+psycopg)?://.+)?$")
    qdrant_url: str = "http://qdrant:6333"
    qdrant_api_key: str = ""
    qdrant_collection: str = "documents"

    image_api_url: str = (
        "https://image.pollinations.ai/prompt/{prompt}?width=1024&height=1024&nologo=true&model=flux"
    )

    storage_backend: Literal["local", "s3", "gcs"] = "local"
    storage_dir: Path = Path("/data/files")
    gcs_bucket: str = ""
    s3_bucket: str = ""
    s3_endpoint_url: str = ""
    s3_region: str = "auto"
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""

    @model_validator(mode="after")
    def _consistent(self):
        self.auth_service_url = self.auth_service_url.rstrip("/")
        self.chat_service_url = self.chat_service_url.rstrip("/")
        if self.storage_backend == "s3" and not self.s3_bucket:
            raise ValueError("S3_BUCKET is required when STORAGE_BACKEND=s3")
        if self.storage_backend == "gcs" and not (self.gcs_bucket and self.service_auth == "google"):
            raise ValueError("STORAGE_BACKEND=gcs needs GCS_BUCKET and SERVICE_AUTH=google")
        if "{prompt}" not in self.image_api_url:
            raise ValueError("IMAGE_API_URL must contain {prompt}")
        return self

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024
