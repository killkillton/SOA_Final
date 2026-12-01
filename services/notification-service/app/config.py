from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    service_name: str = "notification-service"
    database_url: str = "postgresql+psycopg://postgres:postgres@postgres:5432/notification_db"
    rabbitmq_url: str = "amqp://guest:guest@rabbitmq:5672/"
    auth_service_url: str = "http://auth-user-service:8001"
    internal_api_key: str = "dev-internal-key"
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from_email: str = "noreply@hotelbooking.local"
    smtp_plus_alias_email: str = ""
    smtp_alias_domains: str = "hotel.vn,university.edu.vn,local,example.com"
    enable_mq_consumer: bool = True
    max_retries: int = 3

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
