from decimal import Decimal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    service_name: str = "payment-settlement-service"
    database_url: str = "postgresql+psycopg://postgres:postgres@postgres:5432/payment_db"
    redis_url: str = "redis://redis:6379/0"
    rabbitmq_url: str = "amqp://guest:guest@rabbitmq:5672/"
    auth_service_url: str = "http://auth-user-service:8001"
    room_service_url: str = "http://room-inventory-service:8002"
    booking_service_url: str = "http://reservation-booking-service:8003"
    internal_api_key: str = "dev-internal-key"
    webhook_secret: str = "dev-webhook-secret"
    vat_rate: Decimal = Decimal("0.10")
    otp_ttl_seconds: int = 180
    otp_max_attempts: int = 5

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
