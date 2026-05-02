from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    api_key: str

    runpod_api_key: str = ""
    runpod_endpoint_id: str = ""
    runpod_base_url: str = "https://api.runpod.ai/v2"

    database_url: str

    s3_endpoint_url: str | None = None
    # Optional: endpoint used only for generating signed URLs that need to work
    # outside the docker network (e.g. browser on the host hitting MinIO).
    # Defaults to s3_endpoint_url when unset.
    s3_public_endpoint_url: str | None = None
    s3_region: str = "us-east-1"
    s3_access_key_id: str
    s3_secret_access_key: str
    s3_bucket: str
    s3_force_path_style: bool = True
    s3_signed_url_ttl_seconds: int = 900
    # When false, do NOT pass S3 creds to the RunPod worker — it returns images
    # as base64 and our service uploads them. Useful for local dev where the
    # GPU worker cannot reach the developer's S3 (MinIO) instance.
    s3_use_direct_upload: bool = False

    webhook_secret: str = ""
    webhook_max_attempts: int = 6

    reconcile_interval_seconds: int = 10
    reconcile_lookback_hours: int = 24

    log_level: str = "INFO"
    workflows_dir: str = "workflows"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
