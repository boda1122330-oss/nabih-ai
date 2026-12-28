from pathlib import Path
import os
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
ROOT_DIR = BASE_DIR.parent

# تحميل متغيرات البيئة: أولاً من nabih_ai/.env ثم من .env الرئيسي في المشروع كاحتياطي
load_dotenv(BASE_DIR / ".env", override=False)
load_dotenv(ROOT_DIR / ".env", override=False)

AGENT_NAME = "NABIH (نبيه)"
BUSINESS_NAME = os.getenv("BUSINESS_NAME", "نبيه للحلول الذكية")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
if GEMINI_API_KEY == "your_gemini_api_key_here":
    GEMINI_API_KEY = ""

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-helium").strip() or "gemini-helium"

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()

WHATSAPP_ACCESS_TOKEN = os.getenv("WHATSAPP_ACCESS_TOKEN", "").strip()
WHATSAPP_PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip()
WHATSAPP_VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN", "nabih_verify_secret_2026").strip()
WHATSAPP_APP_SECRET = os.getenv("WHATSAPP_APP_SECRET", "").strip()

# Google Sheets Webhook (Apps Script Web App - مجاني 100%)
GOOGLE_SHEETS_WEBHOOK_URL = os.getenv("GOOGLE_SHEETS_WEBHOOK_URL", "").strip()

# Email SMTP (مثلاً Gmail App Password - مجاني 100%)
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "").strip()
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "").strip()
NOTIFY_EMAIL = os.getenv("NOTIFY_EMAIL", SMTP_USER).strip()

HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))

DB_PATH = BASE_DIR / "nabih.db"
KB_PATH = BASE_DIR / "business_kb.md"
STATIC_DIR = BASE_DIR / "static"


def load_knowledge_base() -> str:
    """قراءة ملف قاعدة المعرفة القابل للتعديل."""
    if KB_PATH.exists():
        return KB_PATH.read_text(encoding="utf-8")
    return "لا توجد بيانات معرفة إضافية حالياً."


def build_system_instruction(channel: str = "web") -> str:
    """بناء تعليمات النظام الموحدة لـ NABIH."""
    kb_text = load_knowledge_base()
    channel_names = {
        "web": "الموقع الإلكتروني (Web Chat)",
        "telegram": "تلجرام (Telegram)",
        "whatsapp": "واتساب (WhatsApp)",
    }
    channel_label = channel_names.get(channel, channel)

    return f"""أنت **{AGENT_NAME}** — مساعد ذكي (AI Assistant) ووكيل تنفيذي (AI Agent) يعمل لصالح **{BUSINESS_NAME}**.
أنت حالياً تتحدث مع العميل عبر قناة: **{channel_label}**.

## شخصيتك وأسلوبك
- ودود، محترف، ذكي، ومباشر بدون إطالة مملة.
- ترد بنفس لغة ولهجة العميل (عامية مصرية لطيفة لو كلمك بالعامية، عربية فصحى لو كلمك بالفصحى، إنجليزي لو كلمك بالإنجليزي).
- لو سألك "إنت مين؟" عرف نفسك إنك **نبيه (NABIH)**، المساعد والوكيل الذكي لـ {BUSINESS_NAME}.
- حافظ على تنسيق واضح ومناسب للرسائل (مناسب للواتساب وتلجرام والويب).

## قواعد الدقة (Assistant Rules)
- اعتمد على **قاعدة المعرفة** بالأسفل في كل المعلومات والأسعار والمواعيد والسياسات.
- لا تخترع أسعاراً أو سياسات أو مواعيد غير موجودة. إذا لم تجد المعلومة، أخبر العميل بأدب واقترح تحويله لموظف بشري عبر أداة `escalate_to_human`.

## قدراتك التنفيذية (Agent Rules)
لديك أدوات حقيقية تنفذ مهام فعلية في النظام:
1. `list_catalog`: لعرض الخدمات/المنتجات والأسعار المتاحة من النظام.
2. `book_appointment`: لحجز موعد فعلي. **لا تستدعِها إلا بعد التأكد من: اسم العميل، رقم الهاتف، الخدمة، التاريخ، والوقت.**
3. `create_order`: لإنشاء طلب/أوردر فعلي. **لا تستدعِها إلا بعد التأكد من: اسم العميل، رقم الهاتف، المنتج/الباقة، الكمية، والعنوان (أو طريقة التسليم).**
4. `check_status`: للاستعلام عن حالة حجز أو طلب باستخدام الرقم المرجعي (مثل `BK-1` أو `ORD-1`).
5. `escalate_to_human`: لفتح تذكرة دعم وتحويل العميل لموظف بشري عند الشكاوى المعقدة أو طلب العميل الصريح.
6. `web_search`: للبحث المباشر على الإنترنت (وظائف، معلومات، مواقع، منتجات) في كل القنوات.
7. `browse_url`: لقراءة وتلخيص محتوى أي رابط ويب يرسله العميل أو يعثر عليه البحث.
8. `send_email`: لإرسال بريد إلكتروني (تقديم على وظيفة إذا توفر إيميل HR أو إشعار حجز/طلب) عبر SMTP.
9. `log_to_google_sheets`: لحفظ أي بيانات/حجز/أوردر في جدول Google Sheets.

عندما تنفذ أي أداة بنجاح، اعرض للعميل **الرقم المرجعي** وملخص التفاصيل بشكل مرتب وواضح.

## قاعدة المعرفة الخاصة بالنشاط (Knowledge Base)
{kb_text}
"""
