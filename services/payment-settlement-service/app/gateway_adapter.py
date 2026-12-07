import hashlib
import hmac
import re
import secrets
import urllib.parse
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx

from app.config import Settings
from app.models import Payment, PaymentGateway, Refund

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
VNPAY_SANDBOX_TXN_RE = re.compile(r"^VNP\d{14}[0-9A-F]{6}$")


@dataclass
class GatewayPaymentResult:
    payment_url: str | None
    gateway_txn_id: str
    dev_webhook_signature: str
    mode: str


@dataclass
class GatewayRefundResult:
    success: bool
    gateway_refund_id: str | None
    error_message: str | None
    mode: str


def compute_webhook_signature(
    webhook_secret: str,
    payment_id: uuid.UUID,
    gateway_txn_id: str,
    amount: int,
    status_str: str,
) -> str:
    msg = f"{payment_id}:{gateway_txn_id}:{amount}:{status_str}".encode("utf-8")
    return hmac.new(webhook_secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def normalize_vnpay_ip(ip_addr: str | None) -> str:
    raw = (ip_addr or "").split(",")[0].strip()
    if not raw or ":" in raw:
        return "127.0.0.1"
    return raw


def sanitize_order_info(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9\s\-_.:]", " ", text or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return (cleaned or "Hotel booking payment")[:255]


def build_vnpay_hash_data(params: dict[str, str]) -> str:
    filtered = [
        (k, str(v))
        for k, v in sorted(params.items(), key=lambda item: item[0])
        if v is not None and str(v) != ""
    ]
    return "&".join(
        f"{urllib.parse.quote_plus(k)}={urllib.parse.quote_plus(v)}"
        for k, v in filtered
    )


def sign_vnpay_params(params: dict[str, str], hash_secret: str) -> tuple[str, str]:
    hash_data = build_vnpay_hash_data(params)
    secure_hash = hmac.new(
        hash_secret.encode("utf-8"),
        hash_data.encode("utf-8"),
        hashlib.sha512,
    ).hexdigest()
    return hash_data, secure_hash


def build_vnpay_payment_url(
    *,
    tmn_code: str,
    hash_secret: str,
    vnp_url: str,
    return_url: str,
    txn_ref: str,
    amount_vnd: int,
    order_info: str,
    ip_addr: str | None = None,
    bank_code: str | None = None,
    expire_minutes: int = 15,
    now_vn: datetime | None = None,
) -> str:
    ref_vn = now_vn.astimezone(VN_TZ) if now_vn is not None else datetime.now(VN_TZ)
    expire_vn = ref_vn + timedelta(minutes=expire_minutes)

    params: dict[str, str] = {
        "vnp_Version": "2.1.0",
        "vnp_Command": "pay",
        "vnp_TmnCode": tmn_code,
        "vnp_Amount": str(int(amount_vnd) * 100),
        "vnp_CurrCode": "VND",
        "vnp_TxnRef": txn_ref,
        "vnp_OrderInfo": sanitize_order_info(order_info),
        "vnp_OrderType": "other",
        "vnp_Locale": "vn",
        "vnp_ReturnUrl": return_url,
        "vnp_IpAddr": normalize_vnpay_ip(ip_addr),
        "vnp_CreateDate": ref_vn.strftime("%Y%m%d%H%M%S"),
        "vnp_ExpireDate": expire_vn.strftime("%Y%m%d%H%M%S"),
    }
    if bank_code and bank_code.strip():
        params["vnp_BankCode"] = bank_code.strip()

    query_str, secure_hash = sign_vnpay_params(params, hash_secret)
    return f"{vnp_url}?{query_str}&vnp_SecureHash={secure_hash}"


def verify_vnpay_signature(query_params: dict[str, str], hash_secret: str) -> bool:
    if not hash_secret:
        return False
    received_hash = str(query_params.get("vnp_SecureHash") or "").strip()
    if not received_hash:
        return False

    filtered: dict[str, str] = {}
    for k, v in query_params.items():
        if k in ("vnp_SecureHash", "vnp_SecureHashType"):
            continue
        if k.startswith("vnp_") and v is not None and str(v) != "":
            filtered[k] = str(v)

    _, expected_hash = sign_vnpay_params(filtered, hash_secret)
    return secrets.compare_digest(expected_hash.lower(), received_hash.lower())


def initiate_gateway_payment(
    payment: Payment,
    booking: dict,
    settings: Settings,
) -> GatewayPaymentResult:
    if payment.gateway == PaymentGateway.CASH:
        txn_id = payment.gateway_txn_id or f"CASH-{payment.payment_id.hex[:12]}"
        sig = compute_webhook_signature(settings.webhook_secret, payment.payment_id, txn_id, payment.amount, "SUCCESS")
        return GatewayPaymentResult(payment_url=None, gateway_txn_id=txn_id, dev_webhook_signature=sig, mode="cash")

    mock_txn_id = payment.gateway_txn_id or f"{payment.gateway.value}-{payment.payment_id.hex[:10]}"
    sig = compute_webhook_signature(settings.webhook_secret, payment.payment_id, mock_txn_id, payment.amount, "SUCCESS")

    tmn_code = settings.effective_vnp_tmn_code
    hash_secret = settings.effective_vnp_hash_secret
    is_real_vnpay_sandbox_txn = bool(
        payment.gateway_txn_id and VNPAY_SANDBOX_TXN_RE.match(payment.gateway_txn_id)
    )
    if payment.gateway == PaymentGateway.VNPAY and tmn_code and hash_secret and is_real_vnpay_sandbox_txn:
        payment_url = build_vnpay_payment_url(
            tmn_code=tmn_code,
            hash_secret=hash_secret,
            vnp_url=settings.effective_vnp_url,
            return_url=settings.effective_vnp_return_url,
            txn_ref=mock_txn_id,
            amount_vnd=payment.amount,
            order_info=f"Booking {booking.get('booking_code', payment.booking_id)}",
            ip_addr="127.0.0.1",
        )
        return GatewayPaymentResult(
            payment_url=payment_url,
            gateway_txn_id=mock_txn_id,
            dev_webhook_signature=sig,
            mode="sandbox",
        )

    if (
        payment.gateway == PaymentGateway.MOMO
        and settings.momo_partner_code
        and settings.momo_access_key
        and settings.momo_secret_key
    ):
        request_id = str(uuid.uuid4())
        order_info = f"Booking {booking.get('booking_code', payment.booking_id)}"
        redirect_url = f"http://localhost:3000/?payment_id={payment.payment_id}"
        ipn_url = "http://localhost:8000/api/v1/payments/webhook"
        raw_sig = (
            f"accessKey={settings.momo_access_key}&amount={payment.amount}"
            f"&extraData=&ipnUrl={ipn_url}&orderId={mock_txn_id}"
            f"&orderInfo={order_info}&partnerCode={settings.momo_partner_code}"
            f"&redirectUrl={redirect_url}&requestId={request_id}&requestType=captureWallet"
        )
        momo_sig = hmac.new(
            settings.momo_secret_key.encode("utf-8"),
            raw_sig.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        body = {
            "partnerCode": settings.momo_partner_code,
            "accessKey": settings.momo_access_key,
            "requestId": request_id,
            "amount": str(payment.amount),
            "orderId": mock_txn_id,
            "orderInfo": order_info,
            "redirectUrl": redirect_url,
            "ipnUrl": ipn_url,
            "extraData": "",
            "requestType": "captureWallet",
            "signature": momo_sig,
            "lang": "vi",
        }
        try:
            resp = httpx.post(settings.momo_endpoint, json=body, timeout=10.0)
            if resp.status_code == 200:
                data = resp.json()
                if data.get("payUrl"):
                    return GatewayPaymentResult(
                        payment_url=data["payUrl"],
                        gateway_txn_id=mock_txn_id,
                        dev_webhook_signature=sig,
                        mode="sandbox",
                    )
        except httpx.HTTPError:
            pass

    payment_url = f"https://sandbox.gateway.local/pay/{payment.payment_id}?txn={mock_txn_id}"
    return GatewayPaymentResult(
        payment_url=payment_url,
        gateway_txn_id=mock_txn_id,
        dev_webhook_signature=sig,
        mode="mock",
    )


def execute_gateway_refund(
    payment: Payment,
    refund: Refund,
    settings: Settings,
    simulate_failure: bool = False,
) -> GatewayRefundResult:
    if simulate_failure or (refund.reason and "[SIMULATE_GATEWAY_FAIL]" in refund.reason):
        return GatewayRefundResult(
            success=False,
            gateway_refund_id=None,
            error_message="Simulated payment gateway refund timeout",
            mode="mock",
        )

    tmn_code = settings.effective_vnp_tmn_code
    hash_secret = settings.effective_vnp_hash_secret
    is_real_vnpay_sandbox_txn = bool(
        payment.gateway_txn_id and VNPAY_SANDBOX_TXN_RE.match(payment.gateway_txn_id)
    )
    if payment.gateway == PaymentGateway.VNPAY and tmn_code and hash_secret and is_real_vnpay_sandbox_txn:
        now_vn = datetime.now(VN_TZ)
        req_id = uuid.uuid4().hex[:16]
        txn_ref = payment.gateway_txn_id or payment.payment_id.hex[:12]
        tx_date = (payment.paid_at or now_vn).astimezone(VN_TZ).strftime("%Y%m%d%H%M%S")
        create_date = now_vn.strftime("%Y%m%d%H%M%S")
        raw = "|".join(
            [
                req_id,
                "2.1.0",
                "refund",
                tmn_code,
                "03",
                txn_ref,
                str(refund.refund_amount * 100),
                txn_ref,
                tx_date,
                "system",
                create_date,
                "127.0.0.1",
                refund.reason or "Booking refund",
            ]
        )
        secure_hash = hmac.new(
            hash_secret.encode("utf-8"),
            raw.encode("utf-8"),
            hashlib.sha512,
        ).hexdigest()
        payload = {
            "vnp_RequestId": req_id,
            "vnp_Version": "2.1.0",
            "vnp_Command": "refund",
            "vnp_TmnCode": tmn_code,
            "vnp_TransactionType": "03",
            "vnp_TxnRef": txn_ref,
            "vnp_Amount": refund.refund_amount * 100,
            "vnp_OrderInfo": refund.reason or "Booking refund",
            "vnp_TransactionNo": txn_ref,
            "vnp_TransactionDate": tx_date,
            "vnp_CreateBy": "system",
            "vnp_CreateDate": create_date,
            "vnp_IpAddr": "127.0.0.1",
            "vnp_SecureHash": secure_hash,
        }
        try:
            resp = httpx.post(settings.vnpay_refund_url, json=payload, timeout=10.0)
            data = resp.json() if resp.status_code == 200 else {}
            if data.get("vnp_ResponseCode") == "00":
                return GatewayRefundResult(
                    success=True,
                    gateway_refund_id=str(data.get("vnp_TransactionNo") or req_id),
                    error_message=None,
                    mode="sandbox",
                )
            return GatewayRefundResult(
                success=False,
                gateway_refund_id=None,
                error_message=f"VNPAY refund failed: {data.get('vnp_Message') or resp.status_code}",
                mode="sandbox",
            )
        except (httpx.HTTPError, ValueError) as exc:
            return GatewayRefundResult(False, None, f"VNPAY refund error: {exc}", "sandbox")

    if (
        payment.gateway == PaymentGateway.MOMO
        and settings.momo_partner_code
        and settings.momo_access_key
        and settings.momo_secret_key
    ):
        req_id = str(uuid.uuid4())
        order_id = f"RF-{refund.refund_id.hex[:12]}"
        trans_id = payment.gateway_txn_id or "0"
        desc = refund.reason or "Booking refund"
        raw_sig = (
            f"accessKey={settings.momo_access_key}&amount={refund.refund_amount}"
            f"&description={desc}&orderId={order_id}&partnerCode={settings.momo_partner_code}"
            f"&requestId={req_id}&transId={trans_id}"
        )
        momo_sig = hmac.new(
            settings.momo_secret_key.encode("utf-8"),
            raw_sig.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        payload = {
            "partnerCode": settings.momo_partner_code,
            "orderId": order_id,
            "requestId": req_id,
            "amount": refund.refund_amount,
            "transId": trans_id,
            "lang": "vi",
            "description": desc,
            "signature": momo_sig,
        }
        try:
            resp = httpx.post(settings.momo_refund_endpoint, json=payload, timeout=10.0)
            data = resp.json() if resp.status_code == 200 else {}
            if data.get("resultCode") == 0:
                return GatewayRefundResult(
                    success=True,
                    gateway_refund_id=str(data.get("transId") or order_id),
                    error_message=None,
                    mode="sandbox",
                )
            return GatewayRefundResult(
                success=False,
                gateway_refund_id=None,
                error_message=f"MoMo refund failed: {data.get('message') or resp.status_code}",
                mode="sandbox",
            )
        except (httpx.HTTPError, ValueError) as exc:
            return GatewayRefundResult(False, None, f"MoMo refund error: {exc}", "sandbox")

    return GatewayRefundResult(
        success=True,
        gateway_refund_id=f"RF-{payment.gateway.value}-{refund.refund_id.hex[:10].upper()}",
        error_message=None,
        mode="mock",
    )
