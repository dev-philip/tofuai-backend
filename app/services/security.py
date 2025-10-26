import hmac, hashlib

def verify_hmac(signature_header: str | None, raw_body: bytes, secret: str) -> bool:
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    sent = signature_header.split("=", 1)[1]
    digest = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(sent, digest)
