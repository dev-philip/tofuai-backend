# app/orchestrator/executors.py
from __future__ import annotations

import re
import os
import shutil
import hashlib
import mimetypes
from pathlib import Path
from typing import Dict, Any, Optional, List
from datetime import datetime
from urllib.parse import urlparse

from app.config import settings

# =========================
# Email (Client Comm) via SendGrid
# =========================

# SendGrid SDK
try:
    from sendgrid import SendGridAPIClient
    from sendgrid.helpers.mail import Mail, Email, To, Content
except Exception:  # pragma: no cover
    SendGridAPIClient = None
    Mail = Email = To = Content = None

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")

def _normalize_email(addr: Optional[str]) -> Optional[str]:
    if not addr:
        return None
    addr = addr.strip()
    return addr if EMAIL_RE.match(addr) else None

def _send_email_via_sendgrid(
    to_email: str,
    subject: str,
    body: str,
    *,
    from_email: Optional[str] = None,
    reply_to: Optional[str] = None,
    categories: Optional[list[str]] = None,
    custom_args: Optional[dict[str, str]] = None,
) -> Dict[str, Any]:
    """
    Returns {"ok": True/False, "status": int, "message_id": str|None, "error": str|None}
    """
    if SendGridAPIClient is None:
        return {"ok": False, "status": 0, "message_id": None, "error": "sendgrid-sdk-missing"}

    api_key = settings.SENDGRID_API_KEY
    if not api_key:
        return {"ok": False, "status": 0, "message_id": None, "error": "SENDGRID_API_KEY not set"}

    from_email = from_email or settings.ALERTS_FROM_EMAIL
    if not from_email:
        return {"ok": False, "status": 0, "message_id": None, "error": "ALERTS_FROM_EMAIL not set"}

    # ---- build mail
    m = Mail(
        from_email=Email(from_email),
        to_emails=[To(to_email)],
        subject=subject or "Update",
        plain_text_content=Content("text/plain", body or ""),
    )

    # reply-to
    if reply_to:
        m.reply_to = Email(reply_to)

    # categories & custom args must use helper methods
    try:
        # imports are available if sendgrid installed
        from sendgrid.helpers.mail import Category, CustomArg
        if categories:
            for c in categories:
                if c:
                    m.add_category(Category(str(c)))
        if custom_args:
            for k, v in custom_args.items():
                m.add_custom_arg(CustomArg(str(k), str(v)))
    except Exception:
        # if helpers change, just ignore extras; send the message
        pass

    try:
        sg = SendGridAPIClient(api_key)
        resp = sg.send(m)

        headers = {k.lower(): v for k, v in (resp.headers or {}).items()}
        message_id = headers.get("x-message-id")

        return {
            "ok": 200 <= resp.status_code < 300,
            "status": resp.status_code,
            "message_id": message_id,
            "error": None if 200 <= resp.status_code < 300 else f"sendgrid status {resp.status_code}",
        }
    except Exception as e:  # pragma: no cover
        return {"ok": False, "status": 0, "message_id": None, "error": str(e)}


def exec_client_comm(payload: Dict[str, Any], meta: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """
    Execute a Client Communication action.

    Expected payload:
      {
        "channel": "email" | "sms" | "portal",   # default is "email"
        "subject": "string or None",
        "body": "string",
        "to": "client@example.com"
      }

    Fallback recipient resolution:
      - payload["to"] (preferred)
      - meta["client_email"]
    """
    print("Executing client communication with payload:", payload)
    meta = meta or {}
    channel = (payload.get("channel") or "email").lower()

    if channel != "email":
        return {"ok": False, "error": f"unsupported channel '{channel}' for exec_client_comm", "status": 0}

    to_email = _normalize_email(payload.get("to") or meta.get("client_email"))
    if not to_email:
        return {"ok": False, "error": "recipient email missing (payload.to or meta.client_email)", "status": 0}

    subject = (payload.get("subject") or "Quick update").strip()
    body = (payload.get("body") or "").strip()
    if not body:
        return {"ok": False, "error": "empty body", "status": 0}

    reply_to = _normalize_email(payload.get("reply_to") or meta.get("reply_to"))
    categories = ["client_comm"]
    custom_args = {}
    if "case_id" in meta:
        custom_args["case_id"] = str(meta["case_id"])
    if "task_id" in meta:
        custom_args["task_id"] = str(meta["task_id"])

    print("Sending client communication email to", to_email)
    result = _send_email_via_sendgrid(
        to_email=to_email,
        subject=subject,
        body=body,
        from_email=settings.ALERTS_FROM_EMAIL,
        reply_to=reply_to,
        categories=categories,
        custom_args=custom_args or None,
    )

    return {
        "ok": result["ok"],
        "status": result.get("status", 0),
        "channel": "email",
        "to": to_email,
        "subject": subject,
        "message_id": result.get("message_id"),
        "error": result.get("error"),
    }

# =========================
# Evidence Sorter
# =========================

# Toggle: if True, download http(s) URLs that don't exist locally.
ENABLE_URL_DOWNLOAD = False

# Simple provider/name/date heuristics
DATE_PATTERNS = [
    re.compile(r"(20\d{2})[-_/\.]?(0[1-9]|1[0-2])[-_/\.]?(0[1-9]|[12]\d|3[01])"),  # YYYYMMDD / YYYY-MM-DD / YYYY_MM_DD
    re.compile(r"(0[1-9]|1[0-2])[-_/\.](0[1-9]|[12]\d|3[01])[-_/\.](20\d{2})"),    # MM-DD-YYYY
]
PROVIDER_HINTS = {
    "adventhealth": "AdventHealth",
    "mayo": "Mayo Clinic",
    "hca": "HCA Healthcare",
    "baycare": "BayCare",
    "kaiser": "Kaiser Permanente",
    "radiology": "Radiology Center",
}

def _ensure_dir(p: Path) -> None:
    p.mkdir(parents=True, exist_ok=True)

def _sha256_of_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()

def _guess_date(s: str) -> str | None:
    s = s.lower()
    for pat in DATE_PATTERNS:
        m = pat.search(s)
        if not m:
            continue
        g = m.groups()
        if len(g[0]) == 4:  # YYYY MM DD
            y, mo, d = g
        else:               # MM DD YYYY
            mo, d, y = g
        try:
            return datetime(int(y), int(mo), int(d)).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None

def _guess_provider(s: str) -> str | None:
    s = s.lower()
    for k, v in PROVIDER_HINTS.items():
        if k in s:
            return v
    return None

def _label_type(mime: str, name: str) -> str:
    n = name.lower()
    if mime.startswith("image/"): return "image"
    if mime == "application/pdf": 
        if "bill" in n or "invoice" in n or "statement" in n:
            return "bill"
        if "record" in n or "report" in n or "radiology" in n:
            return "medical_record"
        return "pdf"
    if "payment" in n or "receipt" in n: return "receipt"
    return "file"

def _maybe_download_url(url: str, dest_dir: Path) -> Path | None:
    """
    Optional simple downloader for http(s) URLs.
    Disabled by default (ENABLE_URL_DOWNLOAD=False).
    """
    if not ENABLE_URL_DOWNLOAD:
        return None
    try:
        import httpx
        _ensure_dir(dest_dir)
        name = Path(urlparse(url).path).name or "file"
        tmp = dest_dir / f"dl_{int(datetime.utcnow().timestamp())}_{name}"
        with httpx.stream("GET", url, timeout=20.0) as r:
            r.raise_for_status()
            with tmp.open("wb") as f:
                for chunk in r.iter_bytes():
                    f.write(chunk)
        return tmp
    except Exception:
        return None

def exec_evidence_sorter(payload: Dict[str, Any], *, case_id: str, task_id: str) -> Dict[str, Any]:
    """
    Normalize and label evidence files.
    payload = {"files": [{"src": "<path-or-url>"}]}
    Returns:
      {
        "ok": bool,
        "items": [
           {"src_path","stored_path","mime","bytes","sha256",
            "label_type","date_of_service","provider","extra":{...}} or {"src_path","error": "..."}
        ]
      }
    """
    files = payload.get("files") or []
    if not files:
        return {"ok": False, "error": "no files provided"}

    results: List[Dict[str, Any]] = []

    # Destination root: <UPLOAD_ROOT>/<case_id>/evidence/<YYYY>/<MM>/
    root = Path(settings.UPLOAD_ROOT).expanduser().expandvars()
    now = datetime.utcnow()
    dest_dir = root / case_id / "evidence" / f"{now.year}" / f"{now.month:02d}"
    _ensure_dir(dest_dir)

    for f in files:
        src = (f or {}).get("src")
        if not src:
            results.append({"src_path": "", "error": "missing src"})
            continue

        # Resolve local path or download URL if enabled
        src_path = Path(src)
        if not src_path.exists():
            if src.startswith("http://") or src.startswith("https://"):
                downloaded = _maybe_download_url(src, dest_dir)
                if downloaded is None or not downloaded.exists():
                    results.append({"src_path": src, "error": "missing (url not downloaded)"})
                    continue
                src_path = downloaded
            else:
                results.append({"src_path": src, "error": "missing"})
                continue

        mime, _ = mimetypes.guess_type(src_path.name)
        mime = mime or "application/octet-stream"

        sha = _sha256_of_file(src_path)
        size = src_path.stat().st_size

        # Normalize name: <sha8>_<original_name_no_spaces>
        safe_name = f"{sha[:8]}_{src_path.name.replace(' ', '_')}"
        stored_path = dest_dir / safe_name
        shutil.copy2(src_path, stored_path)

        dos = _guess_date(src_path.name)
        provider = _guess_provider(src_path.name)
        ltype = _label_type(mime, src_path.name)

        results.append({
            "src_path": str(src_path),
            "stored_path": str(stored_path),
            "mime": mime,
            "bytes": size,
            "sha256": sha,
            "label_type": ltype,
            "date_of_service": dos,
            "provider": provider,
            "extra": {"task_id": task_id},
        })

    ok = any("error" not in r for r in results)
    return {"ok": ok, "items": results}



def exec_records_wrangler(payload: Dict[str, Any], *, case_id: str, task_id: str) -> Dict[str, Any]:
    """
    Create a 'records request packet' folder with a cover-letter HTML and a checklist.
    No outbound email/fax here—human approves & sends.
    """
    root = Path(settings.UPLOAD_ROOT).expanduser().expandvars()
    now = datetime.utcnow()
    packet_dir = root / case_id / "records_requests" / f"{now.year}" / f"{now.month:02d}" / f"{task_id}"
    packet_dir.mkdir(parents=True, exist_ok=True)

    providers = payload.get("providers") or []
    docs = payload.get("documents_requested") or ["medical records", "itemized bill"]
    method = payload.get("request_method", "email")
    follow_up_days = int(payload.get("follow_up_days", 7))
    client_name = payload.get("client_name") or "(Client Name)"
    client_dob  = payload.get("client_dob")  or "(DOB)"

    # Cover letter
    cover_html = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Records Request</title></head>
<body style="font-family:Arial,Helvetica,sans-serif;">
<h2>Records Request Packet</h2>
<p><b>Case ID:</b> {case_id}</p>
<p><b>Client:</b> {client_name} — <b>DOB:</b> {client_dob}</p>
<p><b>Requested Documents:</b> {", ".join(docs)}</p>
<p><b>Preferred Method:</b> {method} • <b>Follow-up in:</b> {follow_up_days} days</p>
<hr/>
<h3>Providers</h3>
<ol>
{''.join([f"<li><b>{p.get('name','(provider)')}</b> — {p.get('contact') or '(contact TBD)'} </li>" for p in providers])}
</ol>
<hr/>
<p>Attached: Signed client authorization (if required). Please provide the requested records and itemized bills.</p>
<p>Thank you,</p>
<p>Records Team</p>
</body></html>"""

    (packet_dir / "cover_letter.html").write_text(cover_html, encoding="utf-8")

    # Checklist / metadata
    meta_txt = [
        f"CASE_ID: {case_id}",
        f"TASK_ID: {task_id}",
        f"METHOD: {method}",
        f"FOLLOW_UP_DAYS: {follow_up_days}",
        f"DOCUMENTS: {', '.join(docs)}",
        "PROVIDERS:"
    ] + [f"  - {p.get('name')} | {p.get('contact') or '(contact TBD)'}" for p in providers]
    (packet_dir / "checklist.txt").write_text("\n".join(meta_txt), encoding="utf-8")

    return {
        "ok": True,
        "packet_path": str(packet_dir),
        "providers": providers,
        "documents_requested": docs,
        "request_method": method,
        "follow_up_days": follow_up_days,
    }