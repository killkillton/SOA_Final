from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    service_name: str = "auth-user-service"
    database_url: str = "postgresql+psycopg://postgres:postgres@postgres:5432/auth_db"
    firebase_project_id: str | None = None
    firebase_credentials_path: str | None = None
    auth_dev_mode: bool = True
    internal_api_key: str = "dev-internal-key"
    room_service_url: str = "http://room-inventory-service:8002"
    notification_service_url: str = "http://notification-service:8006"
    redis_url: str = "redis://redis:6379/0"
    otp_ttl_seconds: int = 180
    otp_max_attempts: int = 5

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
