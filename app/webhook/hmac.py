import hashlib
import hmac

from fastapi import Request

from app.common.exceptions import UnauthorizedException


def compute_hmac(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


async def verify_webhook_signature(request: Request, webhook_secret: str) -> bytes:
    signature = request.headers.get("X-Webhook-Signature")
    if not signature:
        raise UnauthorizedException("Missing X-Webhook-Signature header")

    body = await request.body()
    expected = compute_hmac(body, webhook_secret)

    if not hmac.compare_digest(expected, signature):
        raise UnauthorizedException("Invalid webhook signature")

    return body
