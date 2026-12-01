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
    require_payment_otp: bool = False
    gateway_mode: str = "mock"
    vnp_tmn_code: str = ""
    vnp_hash_secret: str = ""
    vnp_url: str = "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html"
    vnp_return_url: str = "http://localhost:3000/payment/vnpay-return"
    vnpay_tmn_code: str = ""
    vnpay_hash_secret: str = ""
    vnpay_payment_url: str = "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html"
    vnpay_refund_url: str = "https://sandbox.vnpayment.vn/merchant_webapi/api/transaction"
    momo_partner_code: str = ""
    momo_access_key: str = ""
    momo_secret_key: str = ""
    momo_endpoint: str = "https://test-payment.momo.vn/v2/gateway/api/create"
    momo_refund_endpoint: str = "https://test-payment.momo.vn/v2/gateway/api/refund"
    refund_max_retries: int = 3

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def effective_vnp_tmn_code(self) -> str:
        return (self.vnp_tmn_code or self.vnpay_tmn_code).strip()

    @property
    def effective_vnp_hash_secret(self) -> str:
        return (self.vnp_hash_secret or self.vnpay_hash_secret).strip()

    @property
    def effective_vnp_url(self) -> str:
        return (self.vnp_url or self.vnpay_payment_url).strip()

    @property
    def effective_vnp_return_url(self) -> str:
        return self.vnp_return_url.strip()


settings = Settings()
