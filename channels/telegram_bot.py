import logging
import re
from typing import Optional
from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

from agent import nabih_agent
from config import TELEGRAM_BOT_TOKEN, BUSINESS_NAME
from database import (
    reset_session,
    is_channel_identity_authorized,
    activate_channel_with_invite,
)

logger = logging.getLogger("nabih.telegram")

TELEGRAM_MAX_LEN = 4000
INVITE_RE = re.compile(r"NABIH-[A-Z0-9]{4}-[A-Z0-9]{4}", re.IGNORECASE)


def _split_message(text: str, limit: int = TELEGRAM_MAX_LEN) -> list[str]:
    if len(text) <= limit:
        return [text]
    chunks = []
    remaining = text
    while remaining:
        if len(remaining) <= limit:
            chunks.append(remaining)
            break
        split_at = remaining.rfind("\n", 0, limit)
        if split_at == -1:
            split_at = limit
        chunks.append(remaining[:split_at])
        remaining = remaining[split_at:].lstrip("\n")
    return chunks


class TelegramChannel:
    """محول قناة تلجرام (Telegram Bot) محمي بنظام الدعوات."""

    def __init__(self, token: str) -> None:
        self.token = token
        self.app: Optional[Application] = None
        self.running = False
        self.bot_username: Optional[str] = None

    async def _cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.message or not update.effective_chat:
            return
        chat_id = str(update.effective_chat.id)
        name = update.effective_user.first_name if update.effective_user else "صديقي"

        # لو المستخدم أتى من رابط دعوة: /start NABIH-XXXX-XXXX
        if context.args:
            possible_code = context.args[0].strip()
            if INVITE_RE.fullmatch(possible_code):
                res = activate_channel_with_invite("telegram", chat_id, possible_code)
                if res["ok"]:
                    await update.message.reply_text(
                        f"أهلاً بك يا {name}! 🎉\n"
                        f"تم تفعيل حسابك على تلجرام بنجاح باستخدام الدعوة `{res['invite_code']}`.\n"
                        "اكتب رسالتك الآن وهساعدك فوراً!"
                    )
                    return
                await update.message.reply_text(f"⚠️ {res['error']}")
                return

        if is_channel_identity_authorized("telegram", chat_id):
            await update.message.reply_text(
                f"أهلاً بك يا {name}! 👋\n"
                f"أنا **نبيه (NABIH)**، حسابك مفعّل وجاهز.\n"
                "اكتب سؤالك أو طلبك مباشرة! (واكتب /reset لبدء محادثة جديدة)"
            )
            return

        await update.message.reply_text(
            f"أهلاً بك يا {name}! 🔒\n"
            f"**نبيه (NABIH)** متاح حالياً **بالدعوة فقط**.\n\n"
            "للتفعيل، أرسل كود الدعوة الخاص بك مباشرة بالشكل:\n"
            "`/invite NABIH-XXXX-XXXX`\n"
            "أو أرسل الكود نفسه في رسالة."
        )

    async def _cmd_invite(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.message or not update.effective_chat:
            return
        chat_id = str(update.effective_chat.id)
        if not context.args:
            await update.message.reply_text("اكتب الكود بعد الأمر، مثال:\n`/invite NABIH-XXXX-XXXX`")
            return
        code = context.args[0].strip()
        res = activate_channel_with_invite("telegram", chat_id, code)
        if res["ok"]:
            await update.message.reply_text(
                "🎉 تم تفعيل حسابك بنجاح! أهلاً بيك في **نبيه (NABIH)**.\n"
                "تقدر دلوقتي تسألني أو تحجز موعد أو تعمل أوردر فوراً!"
            )
        else:
            await update.message.reply_text(f"⚠️ {res['error']}")

    async def _cmd_reset(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.message or not update.effective_chat:
            return
        chat_id = str(update.effective_chat.id)
        if not is_channel_identity_authorized("telegram", chat_id):
            await update.message.reply_text("🔒 حسابك غير مفعّل بعد. أرسل كود الدعوة أولاً لتفعيل نبيه.")
            return
        reset_session("telegram", chat_id)
        await update.message.reply_text("تم مسح سياق المحادثة وبدء جلسة جديدة! إزاي أقدر أساعدك؟ ✨")

    async def _handle_text(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.message or not update.message.text or not update.effective_chat:
            return
        chat_id = str(update.effective_chat.id)
        user_text = update.message.text.strip()

        # التحقق من نظام الدعوات قبل السماح باستخدام نبيه
        if not is_channel_identity_authorized("telegram", chat_id):
            match = INVITE_RE.search(user_text)
            if match:
                res = activate_channel_with_invite("telegram", chat_id, match.group(0))
                if res["ok"]:
                    await update.message.reply_text(
                        "🎉 تم تفعيل حسابك بنجاح! أهلاً بيك في **نبيه (NABIH)**.\n"
                        "اكتب سؤالك أو طلبك الآن!"
                    )
                else:
                    await update.message.reply_text(f"⚠️ {res['error']}")
                return

            await update.message.reply_text(
                "🔒 عذراً، **نبيه (NABIH)** يعمل **بالدعوة فقط**.\n"
                "من فضلك أرسل كود الدعوة الخاص بك (مثال: `NABIH-XXXX-XXXX`) لتفعيل حسابك،\n"
                "أو احصل على دعوة من أحد مستخدمي نبيه."
            )
            return

        try:
            await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)
        except Exception:
            pass

        result = await nabih_agent.chat(
            channel="telegram",
            user_id=chat_id,
            user_message=user_text,
        )
        reply = result.get("reply", "")
        for part in _split_message(reply):
            await update.message.reply_text(part)

    async def start(self) -> None:
        if not self.token:
            logger.info("Telegram غير مفعل (أضف TELEGRAM_BOT_TOKEN في .env لتفعيله).")
            return
        try:
            self.app = Application.builder().token(self.token).build()
            self.app.add_handler(CommandHandler("start", self._cmd_start))
            self.app.add_handler(CommandHandler("help", self._cmd_start))
            self.app.add_handler(CommandHandler("invite", self._cmd_invite))
            self.app.add_handler(CommandHandler("reset", self._cmd_reset))
            self.app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self._handle_text))

            await self.app.initialize()
            await self.app.start()
            if self.app.updater:
                await self.app.updater.start_polling(drop_pending_updates=True)
            me = await self.app.bot.get_me()
            self.bot_username = me.username
            self.running = True
            logger.info("✅ Telegram Bot شغال بنجاح: @%s", self.bot_username)
        except Exception as exc:
            self.running = False
            logger.exception("فشل تشغيل Telegram Bot: %s", exc)

    async def stop(self) -> None:
        if not self.app:
            return
        try:
            if self.app.updater and self.app.updater.running:
                await self.app.updater.stop()
            await self.app.stop()
            await self.app.shutdown()
            self.running = False
            logger.info("تم إيقاف Telegram Bot بأمان.")
        except Exception as exc:
            logger.warning("خطأ أثناء إيقاف Telegram Bot: %s", exc)


telegram_channel = TelegramChannel(TELEGRAM_BOT_TOKEN)
