import html
import logging
import re
import smtplib
from email.mime.text import MIMEText
from typing import Any
from urllib.parse import urlparse
import httpx

from config import (
    GOOGLE_SHEETS_WEBHOOK_URL,
    SMTP_HOST,
    SMTP_PORT,
    SMTP_USER,
    SMTP_PASSWORD,
    NOTIFY_EMAIL,
)

logger = logging.getLogger("nabih.integrations")


def is_sheets_configured() -> bool:
    return bool(GOOGLE_SHEETS_WEBHOOK_URL)


def is_email_configured() -> bool:
    return bool(SMTP_USER and SMTP_PASSWORD)


def send_to_google_sheets(sheet_name: str, row_data: dict[str, Any]) -> dict[str, Any]:
    """إرسال صف جديد إلى Google Sheets عبر Google Apps Script Web App URL (مجاني 100%)."""
    if not is_sheets_configured():
        return {
            "ok": False,
            "error": "Google Sheets غير مربوط بعد. أضف GOOGLE_SHEETS_WEBHOOK_URL في ملف .env.",
        }
    try:
        payload = {"sheet": sheet_name, "data": row_data}
        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            resp = client.post(GOOGLE_SHEETS_WEBHOOK_URL, json=payload)
        if resp.status_code >= 400:
            return {"ok": False, "error": f"HTTP {resp.status_code}: {resp.text[:200]}"}
        return {"ok": True, "message": f"تم تسجيل البيانات في Google Sheets ({sheet_name}) بنجاح."}
    except Exception as exc:
        logger.warning("فشل الإرسال إلى Google Sheets: %s", exc)
        return {"ok": False, "error": str(exc)}


def send_email_smtp(to_email: str, subject: str, body: str) -> dict[str, Any]:
    """إرسال بريد إلكتروني عبر SMTP (مثل Gmail App Password - مجاني 100%)."""
    recipient = (to_email or NOTIFY_EMAIL).strip()
    if not is_email_configured():
        return {
            "ok": False,
            "error": "الإيميل غير مربوط بعد. أضف SMTP_USER و SMTP_PASSWORD في ملف .env.",
        }
    if not recipient or "@" not in recipient:
        return {"ok": False, "error": "عنوان البريد الإلكتروني غير صالح."}
    try:
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = subject
        msg["From"] = SMTP_USER
        msg["To"] = recipient

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.send_message(msg)
        return {"ok": True, "message": f"تم إرسال الإيميل إلى {recipient} بنجاح."}
    except Exception as exc:
        logger.warning("فشل إرسال الإيميل: %s", exc)
        return {"ok": False, "error": str(exc)}


def fetch_webpage_text(url: str, max_chars: int = 5000) -> dict[str, Any]:
    """جلب محتوى صفحة ويب واستخراج النص المقروء منها لمتصفح نبيه."""
    clean_url = (url or "").strip()
    if not clean_url:
        return {"ok": False, "error": "يرجى إدخال رابط صحيح."}
    if not clean_url.startswith(("http://", "https://")):
        clean_url = "https://" + clean_url

    parsed = urlparse(clean_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return {"ok": False, "error": "صيغة الرابط غير صالحة."}

    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (compatible; NABIH-AI-Browser/1.0)"
        }
        with httpx.Client(timeout=15.0, follow_redirects=True, headers=headers) as client:
            resp = client.get(clean_url)
        raw_html = resp.text[:250_000]

        title_match = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.IGNORECASE | re.DOTALL)
        title = html.unescape(re.sub(r"\s+", " ", title_match.group(1))).strip() if title_match else parsed.netloc

        cleaned = re.sub(r"<(script|style|noscript|svg|iframe)[^>]*>.*?</\1>", " ", raw_html, flags=re.IGNORECASE | re.DOTALL)
        cleaned = re.sub(r"<[^>]+>", " ", cleaned)
        cleaned = html.unescape(cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()

        return {
            "ok": True,
            "url": str(resp.url),
            "status_code": resp.status_code,
            "title": title,
            "text": cleaned[:max_chars],
        }
    except Exception as exc:
        logger.warning("فشل فتح الرابط %s: %s", clean_url, exc)
        return {"ok": False, "url": clean_url, "error": f"تعذر فتح الموقع: {exc}"}


def web_search(query: str, max_results: int = 6) -> dict[str, Any]:
    """بحث مجاني على الإنترنت (بدون API key) عبر DuckDuckGo HTML."""
    q = (query or "").strip()
    if not q:
        return {"ok": False, "error": "يرجى كتابة عبارة البحث."}
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
        }
        with httpx.Client(timeout=15.0, follow_redirects=True, headers=headers) as client:
            resp = client.post("https://html.duckduckgo.com/html/", data={"q": q})
        raw = resp.text

        results: list[dict[str, str]] = []
        blocks = re.findall(
            r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>.*?(?:<a[^>]+class="result__snippet"[^>]*>(.*?)</a>|<div[^>]+class="result__snippet"[^>]*>(.*?)</div>)?',
            raw,
            flags=re.IGNORECASE | re.DOTALL,
        )
        for href, title_html, snip1, snip2 in blocks:
            title = html.unescape(re.sub(r"<[^>]+>", "", title_html)).strip()
            snippet = html.unescape(re.sub(r"<[^>]+>", "", snip1 or snip2 or "")).strip()
            clean_href = html.unescape(href)
            if "uddg=" in clean_href:
                from urllib.parse import parse_qs
                qs = parse_qs(urlparse(clean_href).query)
                if "uddg" in qs:
                    clean_href = qs["uddg"][0]
            if title and clean_href:
                results.append({"title": title, "url": clean_href, "snippet": snippet})
            if len(results) >= max_results:
                break

        if not results:
            return {"ok": False, "query": q, "error": "لم يتم العثور على نتائج مطابقة حالياً."}
        return {"ok": True, "query": q, "count": len(results), "results": results}
    except Exception as exc:
        logger.warning("فشل البحث على الإنترنت (%s): %s", q, exc)
        return {"ok": False, "query": q, "error": f"تعذر إجراء البحث: {exc}"}

