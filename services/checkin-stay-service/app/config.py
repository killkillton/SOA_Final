from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    service_name: str = "checkin-stay-service"
    database_url: str = "postgresql+psycopg://postgres:postgres@postgres:5432/stay_db"
    rabbitmq_url: str = "amqp://guest:guest@rabbitmq:5672/"
    auth_service_url: str = "http://auth-user-service:8001"
    room_service_url: str = "http://room-inventory-service:8002"
    booking_service_url: str = "http://reservation-booking-service:8003"
    payment_service_url: str = "http://payment-settlement-service:8004"
    internal_api_key: str = "dev-internal-key"
    pii_encryption_key: str = "dev-pii-key-32-bytes-minimum-len"
    enable_mq_consumer: bool = True

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
