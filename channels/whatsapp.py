import hashlib
import hmac
import logging
import re
from typing import Any
import httpx

from agent import nabih_agent
from config import (
    WHATSAPP_ACCESS_TOKEN,
    WHATSAPP_PHONE_NUMBER_ID,
    WHATSAPP_VERIFY_TOKEN,
    WHATSAPP_APP_SECRET,
)
from database import is_channel_identity_authorized, activate_channel_with_invite

logger = logging.getLogger("nabih.whatsapp")

GRAPH_API_VERSION = "v21.0"
INVITE_RE = re.compile(r"NABIH-[A-Z0-9]{4}-[A-Z0-9]{4}", re.IGNORECASE)


def is_whatsapp_configured() -> bool:
    return bool(WHATSAPP_ACCESS_TOKEN and WHATSAPP_PHONE_NUMBER_ID)


def verify_webhook_token(mode: str, token: str, challenge: str) -> tuple[bool, str]:
    """التحقق من Webhook عند ربطه في لوحة Meta for Developers."""
    if mode == "subscribe" and token == WHATSAPP_VERIFY_TOKEN:
        logger.info("✅ تم التحقق من WhatsApp Webhook بنجاح.")
        return True, challenge
    logger.warning("فشل التحقق من WhatsApp Webhook (verify token غير مطابق).")
    return False, "Verification failed"


def verify_signature(raw_body: bytes, signature_header: str) -> bool:
    """التحقق من توقيع Meta HMAC-SHA256 إذا كان WHATSAPP_APP_SECRET مضبوطاً."""
    if not WHATSAPP_APP_SECRET:
        return True
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(
        WHATSAPP_APP_SECRET.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    provided = signature_header.split("sha256=", 1)[1].strip()
    return hmac.compare_digest(expected, provided)


async def send_whatsapp_message(to_phone: str, text: str) -> bool:
    """إرسال رد نصي عبر Meta WhatsApp Cloud API."""
    if not is_whatsapp_configured():
        logger.warning("WhatsApp غير مهيأ بعد — تعذر إرسال الرسالة إلى %s", to_phone)
        return False

    url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{WHATSAPP_PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {WHATSAPP_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to_phone,
        "type": "text",
        "text": {"preview_url": False, "body": text[:4096]},
    }

    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(url, headers=headers, json=payload)
        if resp.status_code >= 400:
            logger.error("خطأ من WhatsApp API (%s): %s", resp.status_code, resp.text)
            return False
    return True


def extract_incoming_messages(payload: dict[str, Any]) -> list[tuple[str, str]]:
    """استخراج أزواج (رقم_المرسل, نص_الرسالة) من Webhook payload."""
    messages_out: list[tuple[str, str]] = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for msg in value.get("messages", []):
                sender = str(msg.get("from", "")).strip()
                msg_type = msg.get("type", "")
                if msg_type == "text":
                    body = msg.get("text", {}).get("body", "").strip()
                    if sender and body:
                        messages_out.append((sender, body))
                elif msg_type == "button":
                    body = msg.get("button", {}).get("text", "").strip()
                    if sender and body:
                        messages_out.append((sender, body))
                elif msg_type == "interactive":
                    inter = msg.get("interactive", {})
                    body = (
                        inter.get("button_reply", {}).get("title")
                        or inter.get("list_reply", {}).get("title")
                        or ""
                    ).strip()
                    if sender and body:
                        messages_out.append((sender, body))
    return messages_out


async def process_whatsapp_webhook(payload: dict[str, Any]) -> None:
    """معالجة رسائل الواتساب الواردة مع تطبيق نظام الدعوات."""
    incoming = extract_incoming_messages(payload)
    for sender, text in incoming:
        logger.info("[whatsapp:%s] رسالة واردة: %s", sender, text)

        if not is_channel_identity_authorized("whatsapp", sender):
            match = INVITE_RE.search(text)
            if match:
                res = activate_channel_with_invite("whatsapp", sender, match.group(0))
                if res["ok"]:
                    await send_whatsapp_message(
                        sender,
                        "🎉 تم تفعيل رقمك بنجاح في *نبيه (NABIH)*!\nتقدر دلوقتي تسألني أو تحجز موعد أو تعمل أوردر فوراً.",
                    )
                else:
                    await send_whatsapp_message(sender, f"⚠️ {res['error']}")
                continue

            await send_whatsapp_message(
                sender,
                "🔒 أهلاً بيك! *نبيه (NABIH)* متاح حالياً *بالدعوة فقط*.\n"
                "من فضلك أرسل كود الدعوة الخاص بك (مثال: NABIH-XXXX-XXXX) لتفعيل رقمك، "
                "أو اطلب دعوة من أحد مستخدمي نبيه.",
            )
            continue

        result = await nabih_agent.chat(
            channel="whatsapp",
            user_id=sender,
            user_message=text,
        )
        reply = result.get("reply", "")
        if reply:
            await send_whatsapp_message(sender, reply)
