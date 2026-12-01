from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    service_name: str = "reservation-booking-service"
    database_url: str = "postgresql+psycopg://postgres:postgres@postgres:5432/reservation_db"
    redis_url: str = "redis://redis:6379/0"
    rabbitmq_url: str = "amqp://guest:guest@rabbitmq:5672/"
    auth_service_url: str = "http://auth-user-service:8001"
    room_service_url: str = "http://room-inventory-service:8002"
    payment_service_url: str = "http://payment-settlement-service:8004"
    stay_service_url: str = "http://checkin-stay-service:8005"
    internal_api_key: str = "dev-internal-key"
    hold_ttl_minutes: int = 15
    idempotency_ttl_seconds: int = 86400
    otp_ttl_seconds: int = 180
    otp_max_attempts: int = 5
    enable_mq_consumer: bool = True
    enable_no_show_scheduler: bool = True
    no_show_check_interval_seconds: int = 300

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
