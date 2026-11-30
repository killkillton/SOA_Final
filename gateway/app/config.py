from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_name: str = "api-gateway"
    redis_url: str = "redis://redis:6379/0"
    rate_limit_requests: int = 120
    rate_limit_window_seconds: int = 60
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    auth_service_url: str = "http://auth-user-service:8001"
    room_service_url: str = "http://room-inventory-service:8002"
    reservation_service_url: str = "http://reservation-booking-service:8003"
    payment_service_url: str = "http://payment-settlement-service:8004"
    stay_service_url: str = "http://checkin-stay-service:8005"
    notification_service_url: str = "http://notification-service:8006"

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
