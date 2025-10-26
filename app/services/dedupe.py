import hashlib

def content_hash(case_id: str, message_id: str, text: str) -> str:
    h = hashlib.sha256()
    h.update(case_id.encode())
    h.update(message_id.encode())
    h.update((text[:2048]).encode())
    return h.hexdigest()
