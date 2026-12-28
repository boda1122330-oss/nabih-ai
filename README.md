# 🤖 NABIH (نبيه) — Omnichannel AI Assistant & Agent

نظام ذكي موحد يجمع بين **AI Assistant** (الرد الدقيق من قاعدة المعرفة) و **AI Agent** (تنفيذ مهام فعلية عبر Function Calling) ويعمل على **3 قنوات بعقل واحد**:
1. **الموقع الإلكتروني (Web Chat + Embed Widget)**
2. **تلجرام (Telegram Bot)**
3. **واتساب (WhatsApp Cloud API Webhook جاهز للربط)**

---

## ⚡ التشغيل السريع

1. انسخ ملف `.env.example` إلى `.env` (ملاحظة: لو عندك `GEMINI_API_KEY` في المجلد الرئيسي `ai video/.env` هيقرأه تلقائياً!).
2. شغّل السيرفر بضغطة واحدة عبر `run.bat` أو بالأمر:
   ```powershell
   cd nabih_ai
   python server.py
   ```
3. افتح المتصفح على: **http://localhost:8000**

---

## 📲 ربط تلجرام (خلال دقيقة ومجاني 100%)
1. افتح تلجرام وابحث عن `@BotFather`.
2. أرسل `/newbot` واختر اسماً مثل `NABIH Assistant` و username ينتهي بـ `bot`.
3. انسخ التوكن وضعه في `nabih_ai/.env`:
   ```env
   TELEGRAM_BOT_TOKEN=123456:ABC-DEF...
   ```
4. أعد تشغيل السيرفر — البوت هيشتغل فوراً!

---

## 💬 ربط واتساب (Meta WhatsApp Cloud API)
عندما تجهز حساب **Meta for Developers > WhatsApp > API Setup**:
1. ضع القيم في `nabih_ai/.env`:
   ```env
   WHATSAPP_ACCESS_TOKEN=EAAG...
   WHATSAPP_PHONE_NUMBER_ID=1234567890
   WHATSAPP_VERIFY_TOKEN=nabih_verify_secret_2026
   ```
2. شغّل نفق HTTPS مؤقت (مثلاً باستخدام `cloudflared.exe` الموجود عندك في المشروع!):
   ```powershell
   ..\cloudflared.exe tunnel --url http://localhost:8000
   ```
3. في لوحة Meta حط الـ Webhook URL:
   `https://<your-tunnel-url>/webhook/whatsapp`
   ونفس الـ `WHATSAPP_VERIFY_TOKEN`.

---

## 🎯 تخصيص نبيه لأي مجال
عدّل ملف `business_kb.md` مباشرة أو من تبويب **📚 قاعدة المعرفة** داخل الواجهة — نبيه هيطبق التعديلات فوراً على كل القنوات!

## 🌐 تركيب نبيه في أي موقع إلكتروني
من تبويب **🌐 تركيب في موقعك** داخل الواجهة انسخ سطر `<script src=".../widget.js" defer></script>` وحطه قبل `</body>` في موقعك.
