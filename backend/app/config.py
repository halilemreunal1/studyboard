from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "StudyBoard API"
    aws_region: str = "eu-north-1"
    s3_bucket_name: str = ""
    dynamodb_table_name: str = "studyboard-items"
    presigned_url_ttl: int = 300

    entra_tenant_id: str = "common"
    entra_client_id: str = ""
    allowed_origins: str = "http://localhost:5173"

    auth_disabled_for_tests: bool = False

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
