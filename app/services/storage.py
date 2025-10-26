import os, re, aiohttp, asyncio, hashlib
from typing import Tuple

# Where to store files (change to your path)
UPLOAD_ROOT = os.getenv("UPLOAD_ROOT", "/var/app/uploads")

SAFE_RE = re.compile(r"[^A-Za-z0-9._-]+")

def safe_filename(name: str) -> str:
    base = os.path.basename(name)
    return SAFE_RE.sub("_", base)

async def download_bytes(url: str) -> bytes:
    timeout = aiohttp.ClientTimeout(total=30)
    async with aiohttp.ClientSession(timeout=timeout) as sess:
        async with sess.get(url) as resp:
            resp.raise_for_status()
            return await resp.read()

def ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)

def sha256_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

async def store_external_file(case_id: str, filename: str, url: str) -> Tuple[str, str, int]:
    """
    Downloads a remote file and writes it under:
      {UPLOAD_ROOT}/{case_id}/{YYYY}/{MM}/{safe_filename}
    Returns (stored_path, sha256, size)
    """
    data = await download_bytes(url)
    checksum = sha256_of(data)
    from datetime import datetime
    now = datetime.utcnow()
    subdir = os.path.join(UPLOAD_ROOT, case_id, f"{now.year}", f"{now.month:02d}")
    ensure_dir(subdir)
    safe = safe_filename(filename)
    stored_path = os.path.join(subdir, safe)
    # Avoid overwrite collisions
    if os.path.exists(stored_path):
        name, ext = os.path.splitext(safe)
        stored_path = os.path.join(subdir, f"{name}_{checksum[:8]}{ext}")
    with open(stored_path, "wb") as f:
        f.write(data)
    # Set strict perms
    os.chmod(stored_path, 0o640)
    return stored_path, checksum, len(data)
