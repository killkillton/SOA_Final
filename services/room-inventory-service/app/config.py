from decimal import Decimal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    service_name: str = "room-inventory-service"
    database_url: str = "postgresql+psycopg://postgres:postgres@postgres:5432/room_inventory_db"
    redis_url: str = "redis://redis:6379/0"
    auth_service_url: str = "http://auth-user-service:8001"
    internal_api_key: str = "dev-internal-key"
    vat_rate: Decimal = Decimal("0.10")
    service_charge_rate: Decimal = Decimal("0.05")
    hold_ttl_minutes: int = 15
    hotel_cache_ttl_seconds: int = 900
    room_lock_ttl_ms: int = 5000
    media_root: str = "/app/media"
    max_image_size_bytes: int = 5 * 1024 * 1024

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
