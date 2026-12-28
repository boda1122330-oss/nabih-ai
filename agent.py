import asyncio
import json
import logging
from typing import Any, Optional
from google import genai

from config import GEMINI_API_KEY, GEMINI_MODEL, build_system_instruction
from database import (
    get_interaction_id,
    save_interaction_id,
    save_message,
    reset_session,
)
from tools import NABIH_TOOLS, execute_tool

logger = logging.getLogger("nabih.agent")

MAX_TOOL_ROUNDS = 5


class NabihAgent:
    """العقل الموحد لـ NABIH (نبيه): AI Assistant + AI Agent عبر كل القنوات."""

    def __init__(self) -> None:
        self.model = GEMINI_MODEL
        self.api_key = GEMINI_API_KEY
        self._client: Optional[genai.Client] = None
        if self.api_key:
            self._client = genai.Client(api_key=self.api_key)
        else:
            logger.warning("GEMINI_API_KEY غير مضبوط! لن يتمكن نبيه من الرد بالذكاء الاصطناعي حتى تضيف المفتاح في .env")

    @property
    def is_configured(self) -> bool:
        return self._client is not None

    def _run_interaction_sync(
        self,
        channel: str,
        user_id: str,
        user_message: str,
    ) -> dict[str, Any]:
        if not self._client:
            return {
                "reply": (
                    "⚠️ أهلاً بك في **نبيه (NABIH)**!\n"
                    "النظام شغال وجاهز، لكن مفتاح `GEMINI_API_KEY` غير مضاف بعد.\n"
                    "أضف المفتاح المجاني من https://aistudio.google.com/apikey داخل ملف `nabih_ai/.env` ثم أعد التشغيل."
                ),
                "tools_used": [],
            }

        system_instruction = build_system_instruction(channel)
        previous_id = get_interaction_id(channel, user_id)
        tools_used: list[dict[str, Any]] = []

        def _create(inp: Any, prev_id: Optional[str]):
            kwargs: dict[str, Any] = {
                "model": self.model,
                "input": inp,
                "system_instruction": system_instruction,
                "tools": NABIH_TOOLS,
            }
            if prev_id:
                kwargs["previous_interaction_id"] = prev_id
            return self._client.interactions.create(**kwargs)

        try:
            interaction = _create(user_message, previous_id)
        except Exception as exc:
            # لو الجلسة السابقة انتهت صلاحيتها (مثلاً بعد يوم على الباقة المجانية)، نبدأ جلسة جديدة تلقائياً
            if previous_id:
                logger.warning("تعذر استكمال الجلسة %s (%s) — جارٍ بدء جلسة جديدة", previous_id, exc)
                reset_session(channel, user_id)
                interaction = _create(user_message, None)
            else:
                raise

        # حلقة تنفيذ أدوات الـ AI Agent (Function Calling)
        for _ in range(MAX_TOOL_ROUNDS):
            function_calls = [
                step for step in (getattr(interaction, "steps", None) or [])
                if getattr(step, "type", None) == "function_call"
            ]
            if not function_calls:
                break

            result_inputs = []
            for fc in function_calls:
                fn_name = getattr(fc, "name", "")
                fn_id = getattr(fc, "id", "")
                raw_args = getattr(fc, "arguments", None)
                if isinstance(raw_args, dict):
                    fn_args = raw_args
                elif isinstance(raw_args, str):
                    try:
                        fn_args = json.loads(raw_args)
                    except json.JSONDecodeError:
                        fn_args = {}
                else:
                    fn_args = {}

                logger.info("[%s:%s] استدعاء أداة: %s(%s)", channel, user_id, fn_name, fn_args)
                result = execute_tool(fn_name, fn_args, channel=channel, user_id=user_id)
                tools_used.append({"name": fn_name, "arguments": fn_args, "result": result})

                result_inputs.append(
                    {
                        "type": "function_result",
                        "name": fn_name,
                        "call_id": fn_id,
                        "result": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}],
                    }
                )

            interaction = _create(result_inputs, interaction.id)

        if getattr(interaction, "id", None):
            save_interaction_id(channel, user_id, interaction.id)

        reply_text = (getattr(interaction, "output_text", None) or "").strip()
        if not reply_text:
            reply_text = "تم تنفيذ طلبك بنجاح! هل تحتاج أي مساعدة أخرى؟"

        return {"reply": reply_text, "tools_used": tools_used}

    async def chat(
        self,
        channel: str,
        user_id: str,
        user_message: str,
    ) -> dict[str, Any]:
        """استقبال رسالة من أي قناة والرد عليها + حفظ السجل في قاعدة البيانات."""
        clean_msg = (user_message or "").strip()
        if not clean_msg:
            return {"reply": "اكتب رسالتك وسأساعدك فوراً! 😊", "tools_used": []}

        save_message(channel, user_id, "user", clean_msg)

        try:
            result = await asyncio.to_thread(
                self._run_interaction_sync, channel, user_id, clean_msg
            )
        except Exception as exc:
            logger.exception("خطأ أثناء معالجة رسالة [%s:%s]", channel, user_id)
            err_name = type(exc).__name__
            if err_name == "AuthenticationError" or "401" in str(exc) or "API key not valid" in str(exc):
                err_msg = (
                    "⚠️ مفتاح `GEMINI_API_KEY` الحالي غير صالح أو منتهي.\n"
                    "احصل على مفتاح مجاني من: https://aistudio.google.com/apikey\n"
                    "وضعه في ملف `nabih_ai/.env` ثم أعد تشغيل السيرفر."
                )
            else:
                err_msg = f"عذراً، حدث خطأ مؤقت أثناء المعالجة. حاول مرة أخرى بعد لحظات.\n({err_name})"
            save_message(channel, user_id, "assistant", err_msg, [])
            return {"reply": err_msg, "tools_used": [], "error": str(exc)}

        save_message(channel, user_id, "assistant", result["reply"], result.get("tools_used", []))
        return result


# نسخة واحدة مشتركة لكل القنوات
nabih_agent = NabihAgent()
