import json
import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Request, Query, BackgroundTasks, HTTPException, Depends, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, PlainTextResponse, Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from config import (
    AGENT_NAME,
    BUSINESS_NAME,
    GEMINI_MODEL,
    TELEGRAM_BOT_TOKEN,
    HOST,
    PORT,
    KB_PATH,
    STATIC_DIR,
    load_knowledge_base,
)
from database import (
    init_db,
    register_with_invite,
    login_user,
    logout_token,
    get_user_by_token,
    get_user_invites,
    get_chat_history,
    get_dashboard_data,
    reset_session,
    is_channel_identity_authorized,
    activate_channel_with_invite,
)
from agent import nabih_agent
from channels.telegram_bot import telegram_channel
from channels.whatsapp import (
    is_whatsapp_configured,
    verify_webhook_token,
    verify_signature,
    process_whatsapp_webhook,
)
from integrations import (
    is_sheets_configured,
    is_email_configured,
    fetch_webpage_text,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("nabih.server")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    logger.info("🚀 تشغيل %s (%s) — الموديل: %s", AGENT_NAME, BUSINESS_NAME, GEMINI_MODEL)
    logger.info("🔑 Gemini API: %s", "جاهز ✅" if nabih_agent.is_configured else "غير مضاف ⚠️")
    logger.info("🔒 نظام الدعوات: مفعّل (10 دعوات لكل مستخدم)")
    logger.info("💬 WhatsApp Cloud API: %s", "جاهز ✅" if is_whatsapp_configured() else "جاهز للربط لاحقاً (Webhook شغال)")
    await telegram_channel.start()
    yield
    await telegram_channel.stop()


app = FastAPI(
    title="NABIH (نبيه) - Invite-Only Omnichannel AI Platform",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _extract_token(authorization: Optional[str]) -> str:
    if not authorization:
        return ""
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return authorization.strip()


def require_auth(authorization: Optional[str] = Header(None)) -> dict:
    token = _extract_token(authorization)
    user = get_user_by_token(token)
    if not user:
        raise HTTPException(status_code=401, detail="يرجى تسجيل الدخول باستخدام حساب مفعّل بدعوة.")
    return user


# ========================
# النماذج (Schemas)
# ========================
class RegisterRequest(BaseModel):
    name: str
    email: str
    password: str
    invite_code: str


class LoginRequest(BaseModel):
    email: str
    password: str


class ChatRequest(BaseModel):
    message: str


class KBUpdateRequest(BaseModel):
    content: str


class BrowserFetchRequest(BaseModel):
    url: str


# ========================
# الصفحات الرئيسية و Widget الموقع
# ========================
@app.get("/", response_class=HTMLResponse)
async def serve_home():
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        return HTMLResponse("<h1>NABIH AI is running!</h1><p>Missing static/index.html</p>")
    return HTMLResponse(index_file.read_text(encoding="utf-8"))


@app.get("/widget.js")
async def serve_widget_js(request: Request):
    """سكربت خفيف لتركيب زر شات نبيه (محمي بالدعوة) في أي موقع إلكتروني."""
    base_url = str(request.base_url).rstrip("/")
    js_code = f"""(function() {{
  if (document.getElementById('nabih-chat-bubble')) return;
  var style = document.createElement('style');
  style.textContent = `
    #nabih-chat-bubble {{
      position: fixed; bottom: 22px; right: 22px; z-index: 99999;
      width: 60px; height: 60px; border-radius: 50%;
      background: linear-gradient(135deg, #06b6d4, #6366f1);
      color: #fff; border: none; cursor: pointer;
      box-shadow: 0 10px 28px rgba(6,182,212,0.45);
      font-size: 24px; display: flex; align-items: center; justify-content: center;
      transition: transform .2s ease, box-shadow .2s ease;
    }}
    #nabih-chat-bubble:hover {{ transform: scale(1.08); box-shadow: 0 14px 32px rgba(99,102,241,0.55); }}
    #nabih-chat-frame {{
      position: fixed; bottom: 96px; right: 22px; z-index: 99998;
      width: 400px; max-width: calc(100vw - 32px);
      height: 600px; max-height: calc(100vh - 124px);
      border: 1px solid rgba(255,255,255,0.14);
      border-radius: 20px; overflow: hidden;
      box-shadow: 0 24px 60px rgba(0,0,0,0.55);
      display: none; background: #070c18;
    }}
  `;
  document.head.appendChild(style);
  var btn = document.createElement('button');
  btn.id = 'nabih-chat-bubble';
  btn.title = 'تحدث مع نبيه (NABIH)';
  btn.textContent = 'ن';
  btn.style.fontWeight = '800';
  var frame = document.createElement('iframe');
  frame.id = 'nabih-chat-frame';
  frame.src = '{base_url}/?embed=1';
  btn.onclick = function() {{
    var open = frame.style.display === 'block';
    frame.style.display = open ? 'none' : 'block';
    btn.textContent = open ? 'ن' : '✕';
  }};
  document.body.appendChild(frame);
  document.body.appendChild(btn);
}})();"""
    return Response(content=js_code, media_type="application/javascript")


# ========================
# حالة النظام (عام)
# ========================
@app.get("/api/health")
async def health():
    return {
        "name": AGENT_NAME,
        "business_name": BUSINESS_NAME,
        "model": GEMINI_MODEL,
        "status": "online",
        "invite_only": True,
        "gemini_configured": nabih_agent.is_configured,
        "integrations": {
            "google_sheets": is_sheets_configured(),
            "email_smtp": is_email_configured(),
            "in_app_browser": True,
        },
        "channels": {
            "web": {"enabled": True, "status": "online"},
            "telegram": {
                "enabled": telegram_channel.running,
                "username": telegram_channel.bot_username,
                "status": "online" if telegram_channel.running else "not_configured",
            },
            "whatsapp": {
                "enabled": is_whatsapp_configured(),
                "status": "online" if is_whatsapp_configured() else "ready_for_keys",
                "webhook_path": "/webhook/whatsapp",
            },
        },
    }


# ========================
# التسجيل بالدعوة وتسجيل الدخول
# ========================
@app.post("/api/auth/register")
async def api_register(req: RegisterRequest):
    res = register_with_invite(req.name, req.email, req.password, req.invite_code)
    if not res["ok"]:
        raise HTTPException(status_code=400, detail=res["error"])
    return res


@app.post("/api/auth/login")
async def api_login(req: LoginRequest):
    res = login_user(req.email, req.password)
    if not res["ok"]:
        raise HTTPException(status_code=401, detail=res["error"])
    return res


@app.post("/api/auth/logout")
async def api_logout(authorization: Optional[str] = Header(None)):
    logout_token(_extract_token(authorization))
    return {"ok": True}


@app.get("/api/auth/me")
async def api_me(user: dict = Depends(require_auth)):
    invites_info = get_user_invites(user["id"])
    return {
        "user": user,
        "invites_summary": {
            "total": invites_info["total"],
            "remaining": invites_info["remaining"],
            "used": invites_info["used"],
        },
    }


@app.get("/api/invites")
async def api_my_invites(user: dict = Depends(require_auth)):
    return get_user_invites(user["id"])


# ========================
# الدردشة والإدارة (محمية بتسجيل الدخول فقط)
# ========================
@app.post("/api/chat")
async def api_chat(req: ChatRequest, user: dict = Depends(require_auth)):
    user_key = f"user_{user['id']}"
    result = await nabih_agent.chat(
        channel="web",
        user_id=user_key,
        user_message=req.message,
    )
    return result


@app.get("/api/history")
async def api_history(
    limit: int = Query(50, ge=1, le=200),
    user: dict = Depends(require_auth),
):
    user_key = f"user_{user['id']}"
    return {"messages": get_chat_history("web", user_key, limit=limit)}


@app.post("/api/reset")
async def api_reset(user: dict = Depends(require_auth)):
    user_key = f"user_{user['id']}"
    reset_session("web", user_key)
    return {"ok": True, "message": "تم بدء محادثة جديدة."}


@app.get("/api/dashboard")
async def api_dashboard(user: dict = Depends(require_auth)):
    return get_dashboard_data()


@app.get("/api/kb")
async def api_get_kb(user: dict = Depends(require_auth)):
    return {"content": load_knowledge_base()}


@app.post("/api/kb")
async def api_update_kb(req: KBUpdateRequest, user: dict = Depends(require_auth)):
    KB_PATH.write_text(req.content, encoding="utf-8")
    return {"ok": True, "message": "تم تحديث قاعدة المعرفة بنجاح!"}


@app.post("/api/browser/fetch")
async def api_browser_fetch(req: BrowserFetchRequest, user: dict = Depends(require_auth)):
    return fetch_webpage_text(req.url)


# ========================
# WhatsApp Cloud API Webhook
# ========================
@app.get("/webhook/whatsapp")
async def whatsapp_verify(
    hub_mode: Optional[str] = Query(None, alias="hub.mode"),
    hub_verify_token: Optional[str] = Query(None, alias="hub.verify_token"),
    hub_challenge: Optional[str] = Query(None, alias="hub.challenge"),
):
    ok, value = verify_webhook_token(
        hub_mode or "",
        hub_verify_token or "",
        hub_challenge or "",
    )
    if ok:
        return PlainTextResponse(content=value, status_code=200)
    raise HTTPException(status_code=403, detail=value)


@app.post("/webhook/whatsapp")
async def whatsapp_receive(request: Request, background_tasks: BackgroundTasks):
    raw_body = await request.body()
    sig = request.headers.get("X-Hub-Signature-256", "")
    if not verify_signature(raw_body, sig):
        raise HTTPException(status_code=403, detail="Invalid signature")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except json.JSONDecodeError:
        return JSONResponse({"status": "ignored"}, status_code=200)

    background_tasks.add_task(process_whatsapp_webhook, payload)
    return {"status": "received"}


# ========================
# Telegram Webhook (يعمل 24/7 على PythonAnywhere WSGI)
# ========================
def _tg_send_sync(chat_id: int | str, text: str) -> None:
    if not TELEGRAM_BOT_TOKEN or not text:
        return
    import httpx
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(url, json={"chat_id": chat_id, "text": text[:4000]})
            if resp.status_code >= 400:
                logger.error("Telegram sendMessage failed (%s): %s", resp.status_code, resp.text)
    except Exception as exc:
        logger.exception("Telegram sendMessage error: %s", exc)


@app.post("/webhook/telegram")
def telegram_webhook(payload: dict):
    if not TELEGRAM_BOT_TOKEN:
        return {"ok": False, "error": "TELEGRAM_BOT_TOKEN not configured"}
    try:
        msg = payload.get("message") or payload.get("edited_message")
        if not msg:
            return {"ok": True}

        chat = msg.get("chat") or {}
        chat_id = str(chat.get("id", "")).strip()
        text = str(msg.get("text", "")).strip()
        if not chat_id or not text:
            return {"ok": True}

        import re
        from database import save_message
        inv_re = re.compile(r"NABIH-[A-Z0-9]{4}-[A-Z0-9]{4}", re.IGNORECASE)

        if text.startswith("/start"):
            parts = text.split(maxsplit=1)
            if len(parts) > 1 and inv_re.fullmatch(parts[1].strip()):
                res = activate_channel_with_invite("telegram", chat_id, parts[1].strip())
                if res["ok"]:
                    _tg_send_sync(chat_id, "🎉 تم تفعيل حسابك بنجاح! أهلاً بك في نبيه (NABIH).\nاكتب رسالتك الآن!")
                else:
                    _tg_send_sync(chat_id, f"⚠️ {res['error']}")
                return {"ok": True}
            if is_channel_identity_authorized("telegram", chat_id):
                _tg_send_sync(chat_id, "أهلاً بك! أنا نبيه (NABIH) وحسابك مفعّل وجاهز. اكتب سؤالك أو طلبك مباشرة! (واكتب /reset لجلسة جديدة)")
            else:
                _tg_send_sync(chat_id, "🔒 أهلاً بك! نبيه (NABIH) يعمل بالدعوة فقط.\nأرسل كود الدعوة الخاص بك (مثال: NABIH-XXXX-XXXX) أو /invite NABIH-XXXX-XXXX لتفعيل حسابك.")
            return {"ok": True}

        if text.startswith("/reset"):
            if is_channel_identity_authorized("telegram", chat_id):
                reset_session("telegram", chat_id)
                _tg_send_sync(chat_id, "تم بدء محادثة جديدة! إزاي أقدر أساعدك؟ ✨")
            else:
                _tg_send_sync(chat_id, "🔒 حسابك غير مفعّل بعد. أرسل كود الدعوة أولاً.")
            return {"ok": True}

        if text.startswith("/invite"):
            parts = text.split(maxsplit=1)
            if len(parts) < 2:
                _tg_send_sync(chat_id, "اكتب الكود بعد الأمر، مثال:\n/invite NABIH-XXXX-XXXX")
                return {"ok": True}
            res = activate_channel_with_invite("telegram", chat_id, parts[1].strip())
            if res["ok"]:
                _tg_send_sync(chat_id, "🎉 تم تفعيل حسابك بنجاح! أهلاً بك في نبيه (NABIH).")
            else:
                _tg_send_sync(chat_id, f"⚠️ {res['error']}")
            return {"ok": True}

        if not is_channel_identity_authorized("telegram", chat_id):
            m = inv_re.search(text)
            if m:
                res = activate_channel_with_invite("telegram", chat_id, m.group(0))
                if res["ok"]:
                    _tg_send_sync(chat_id, "🎉 تم تفعيل حسابك بنجاح! أهلاً بك في نبيه (NABIH). اكتب رسالتك الآن!")
                else:
                    _tg_send_sync(chat_id, f"⚠️ {res['error']}")
                return {"ok": True}
            _tg_send_sync(chat_id, "🔒 عذراً، نبيه (NABIH) يعمل بالدعوة فقط.\nأرسل كود الدعوة الخاص بك (مثال: NABIH-XXXX-XXXX) لتفعيل حسابك.")
            return {"ok": True}

        save_message("telegram", chat_id, "user", text)
        result = nabih_agent._run_interaction_sync("telegram", chat_id, text)
        reply = result.get("reply", "")
        save_message("telegram", chat_id, "assistant", reply, result.get("tools_used", []))
        if reply:
            _tg_send_sync(chat_id, reply)
    except Exception as exc:
        logger.exception("Telegram webhook error: %s", exc)
    return {"ok": True}


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("server:app", host=HOST, port=PORT, reload=False)
