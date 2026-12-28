from typing import Any
from config import load_knowledge_base
from database import (
    insert_appointment,
    insert_order,
    insert_ticket,
    find_by_reference,
)
from integrations import (
    send_to_google_sheets,
    send_email_smtp,
    fetch_webpage_text,
    web_search,
    is_sheets_configured,
    is_email_configured,
)

# تعريف الأدوات بصيغة Gemini Interactions API (Function Calling)
NABIH_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "list_catalog",
        "description": "استرجاع قاعدة المعرفة الكاملة للخدمات والمنتجات والأسعار والسياسات ومواعيد العمل المتاحة.",
        "parameters": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "type": "function",
        "name": "book_appointment",
        "description": "حجز موعد فعلي للعميل وتسجيله في قاعدة البيانات. لا تستدع هذه الأداة إلا بعد الحصول على الاسم ورقم الهاتف والخدمة والتاريخ والوقت.",
        "parameters": {
            "type": "object",
            "properties": {
                "customer_name": {"type": "string", "description": "اسم العميل الكامل."},
                "phone": {"type": "string", "description": "رقم هاتف العميل للتواصل."},
                "service": {"type": "string", "description": "اسم الخدمة أو الباقة المطلوبة."},
                "date": {"type": "string", "description": "التاريخ المطلوب (مثال: 2026-12-30 أو غداً)."},
                "time": {"type": "string", "description": "الوقت المطلوب (مثال: 16:00 أو 4 مساءً)."},
                "notes": {"type": "string", "description": "ملاحظات إضافية اختيارية."},
            },
            "required": ["customer_name", "phone", "service", "date", "time"],
        },
    },
    {
        "type": "function",
        "name": "create_order",
        "description": "إنشاء طلب أو أوردر جديد للعميل وحفظه في قاعدة البيانات. لا تستدع هذه الأداة إلا بعد معرفة اسم العميل ورقم الهاتف والمنتج/الباقة والكمية والعنوان.",
        "parameters": {
            "type": "object",
            "properties": {
                "customer_name": {"type": "string", "description": "اسم العميل."},
                "phone": {"type": "string", "description": "رقم هاتف العميل."},
                "item": {"type": "string", "description": "اسم المنتج أو الباقة المطلوبة."},
                "quantity": {"type": "integer", "description": "الكمية المطلوبة (افتراضي 1)."},
                "address": {"type": "string", "description": "العنوان أو طريقة التسليم (أونلاين/توصيل)."},
                "notes": {"type": "string", "description": "ملاحظات إضافية اختيارية."},
            },
            "required": ["customer_name", "phone", "item"],
        },
    },
    {
        "type": "function",
        "name": "check_status",
        "description": "الاستعلام عن حالة حجز أو طلب أو تذكرة دعم باستخدام الرقم المرجعي (مثل BK-1001 أو ORD-2001 أو TCK-3001).",
        "parameters": {
            "type": "object",
            "properties": {
                "reference_id": {
                    "type": "string",
                    "description": "الرقم المرجعي مثل BK-1001 أو ORD-2001 أو TCK-3001.",
                }
            },
            "required": ["reference_id"],
        },
    },
    {
        "type": "function",
        "name": "escalate_to_human",
        "description": "تحويل المحادثة لموظف بشري عبر إنشاء تذكرة دعم فني/خدمة عملاء في النظام.",
        "parameters": {
            "type": "object",
            "properties": {
                "customer_name": {"type": "string", "description": "اسم العميل."},
                "reason": {"type": "string", "description": "سبب التحويل أو ملخص المشكلة."},
                "contact_info": {"type": "string", "description": "رقم هاتف أو وسيلة تواصل إضافية."},
            },
            "required": ["customer_name", "reason"],
        },
    },
    {
        "type": "function",
        "name": "web_search",
        "description": "البحث المباشر على الإنترنت (مجاني) للعثور على وظائف، معلومات، أسعار، مواقع، أو أخبار حديثة.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "عبارة البحث (مثال: وظائف محاسب القاهرة 2026)."},
                "max_results": {"type": "integer", "description": "عدد النتائج المطلوب (افتراضي 6)."},
            },
            "required": ["query"],
        },
    },
    {
        "type": "function",
        "name": "browse_url",
        "description": "فتح أي رابط ويب وقراءة محتواه النصي لتلخيصه أو الإجابة عن أسئلة حوله.",
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "رابط الموقع (مثال: https://example.com)."}
            },
            "required": ["url"],
        },
    },
    {
        "type": "function",
        "name": "send_email",
        "description": "إرسال بريد إلكتروني فعلي عبر SMTP (لتأكيد حجز/طلب أو إرسال إشعار).",
        "parameters": {
            "type": "object",
            "properties": {
                "to_email": {"type": "string", "description": "البريد الإلكتروني للمستلم."},
                "subject": {"type": "string", "description": "عنوان الرسالة."},
                "body": {"type": "string", "description": "نص الرسالة."},
            },
            "required": ["subject", "body"],
        },
    },
    {
        "type": "function",
        "name": "log_to_google_sheets",
        "description": "حفظ صف بيانات في جدول Google Sheets المربوط بالنظام.",
        "parameters": {
            "type": "object",
            "properties": {
                "sheet_name": {"type": "string", "description": "اسم الورقة مثل Appointments أو Orders."},
                "summary": {"type": "string", "description": "ملخص البيانات المطلوب تسجيلها."},
                "customer_name": {"type": "string", "description": "اسم العميل."},
                "phone": {"type": "string", "description": "رقم الهاتف."},
            },
            "required": ["sheet_name", "summary"],
        },
    },
]


def execute_tool(
    name: str,
    arguments: dict[str, Any],
    channel: str,
    user_id: str,
) -> dict[str, Any]:
    """تنفيذ الأداة المطلوبة من الـ AI Agent وإرجاع نتيجة JSON."""
    args = arguments or {}

    if name == "list_catalog":
        return {"ok": True, "catalog": load_knowledge_base()}

    if name == "book_appointment":
        record = insert_appointment(
            channel=channel,
            user_id=user_id,
            customer_name=str(args.get("customer_name", "")).strip(),
            phone=str(args.get("phone", "")).strip(),
            service=str(args.get("service", "")).strip(),
            date=str(args.get("date", "")).strip(),
            time=str(args.get("time", "")).strip(),
            notes=str(args.get("notes", "")).strip(),
        )
        return {"ok": True, "message": "تم تسجيل الحجز بنجاح", "appointment": record}

    if name == "create_order":
        try:
            qty = max(1, int(args.get("quantity", 1) or 1))
        except (TypeError, ValueError):
            qty = 1
        record = insert_order(
            channel=channel,
            user_id=user_id,
            customer_name=str(args.get("customer_name", "")).strip(),
            phone=str(args.get("phone", "")).strip(),
            item=str(args.get("item", "")).strip(),
            quantity=qty,
            address=str(args.get("address", "")).strip(),
            notes=str(args.get("notes", "")).strip(),
        )
        return {"ok": True, "message": "تم إنشاء الطلب بنجاح", "order": record}

    if name == "check_status":
        ref = str(args.get("reference_id", "")).strip()
        record = find_by_reference(ref)
        if not record:
            return {"ok": False, "error": f"لم يتم العثور على أي سجل بالرقم المرجعي: {ref}"}
        return {"ok": True, "record": record}

    if name == "escalate_to_human":
        record = insert_ticket(
            channel=channel,
            user_id=user_id,
            customer_name=str(args.get("customer_name", "عميل")).strip(),
            reason=str(args.get("reason", "")).strip(),
            contact_info=str(args.get("contact_info", "")).strip(),
        )
        if is_sheets_configured():
            send_to_google_sheets("Tickets", record)
        if is_email_configured():
            send_email_smtp("", f"تذكرة دعم جديدة {record['reference_id']}", str(record))
        return {
            "ok": True,
            "message": "تم فتح تذكرة دعم وسيتم التواصل من فريقنا البشري قريباً",
            "ticket": record,
        }

    if name == "web_search":
        try:
            mr = max(1, min(10, int(args.get("max_results", 6) or 6)))
        except (TypeError, ValueError):
            mr = 6
        return web_search(str(args.get("query", "")), max_results=mr)

    if name == "browse_url":
        return fetch_webpage_text(str(args.get("url", "")))

    if name == "send_email":
        return send_email_smtp(
            to_email=str(args.get("to_email", "")),
            subject=str(args.get("subject", "رسالة من نبيه")),
            body=str(args.get("body", "")),
        )

    if name == "log_to_google_sheets":
        return send_to_google_sheets(
            sheet_name=str(args.get("sheet_name", "Logs")),
            row_data={
                "channel": channel,
                "user_id": user_id,
                "customer_name": str(args.get("customer_name", "")),
                "phone": str(args.get("phone", "")),
                "summary": str(args.get("summary", "")),
            },
        )

    return {"ok": False, "error": f"أداة غير معروفة: {name}"}
