import hashlib
import hmac
import secrets
import sqlite3
import json
from datetime import datetime
from typing import Any, Optional
from contextlib import contextmanager
from config import DB_PATH

INVITES_PER_USER = 10


def _now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _hash_password(password: str, salt: Optional[str] = None) -> tuple[str, str]:
    if not salt:
        salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return dk.hex(), salt


def verify_password(password: str, stored_hash: str, salt: str) -> bool:
    computed, _ = _hash_password(password, salt)
    return hmac.compare_digest(computed, stored_hash)


def _gen_invite_code() -> str:
    part1 = secrets.token_hex(2).upper()
    part2 = secrets.token_hex(2).upper()
    return f"NABIH-{part1}-{part2}"


@contextmanager
def get_conn():
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    """إنشاء جداول قاعدة البيانات + حساب المؤسس الأول (10 دعوات) عند أول تشغيل."""
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                password_salt TEXT NOT NULL,
                invited_by_user_id INTEGER,
                invited_by_code TEXT,
                role TEXT NOT NULL DEFAULT 'member',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS auth_tokens (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );

            CREATE TABLE IF NOT EXISTS invites (
                code TEXT PRIMARY KEY,
                owner_user_id INTEGER NOT NULL,
                used_by_user_id INTEGER,
                used_by_channel TEXT,
                used_by_external_id TEXT,
                used_at TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (owner_user_id) REFERENCES users(id)
            );

            CREATE TABLE IF NOT EXISTS channel_identities (
                channel TEXT NOT NULL,
                external_id TEXT NOT NULL,
                user_id INTEGER,
                invite_code TEXT NOT NULL,
                activated_at TEXT NOT NULL,
                PRIMARY KEY (channel, external_id)
            );

            CREATE TABLE IF NOT EXISTS sessions (
                session_key TEXT PRIMARY KEY,
                channel TEXT NOT NULL,
                user_id TEXT NOT NULL,
                interaction_id TEXT,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_key TEXT NOT NULL,
                channel TEXT NOT NULL,
                user_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                tools_used TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS appointments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reference_id TEXT UNIQUE NOT NULL,
                channel TEXT NOT NULL,
                user_id TEXT NOT NULL,
                customer_name TEXT NOT NULL,
                phone TEXT NOT NULL,
                service TEXT NOT NULL,
                date TEXT NOT NULL,
                time TEXT NOT NULL,
                notes TEXT,
                status TEXT NOT NULL DEFAULT 'confirmed',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reference_id TEXT UNIQUE NOT NULL,
                channel TEXT NOT NULL,
                user_id TEXT NOT NULL,
                customer_name TEXT NOT NULL,
                phone TEXT NOT NULL,
                item TEXT NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 1,
                address TEXT,
                notes TEXT,
                status TEXT NOT NULL DEFAULT 'pending_confirmation',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reference_id TEXT UNIQUE NOT NULL,
                channel TEXT NOT NULL,
                user_id TEXT NOT NULL,
                customer_name TEXT NOT NULL,
                contact_info TEXT,
                reason TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                created_at TEXT NOT NULL
            );
            """
        )

        # إنشاء حساب المؤسس الأول تلقائياً لو مفيش مستخدمين
        count = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()["cnt"]
        if count == 0:
            pw_hash, salt = _hash_password("nabih2026")
            now = _now_iso()
            cur = conn.execute(
                """
                INSERT INTO users (name, email, password_hash, password_salt, role, created_at)
                VALUES (?, ?, ?, ?, 'admin', ?)
                """,
                ("المؤسس (Admin)", "admin@nabih.ai", pw_hash, salt, now),
            )
            founder_id = cur.lastrowid
            # أول 10 دعوات لحساب المؤسس
            for _ in range(INVITES_PER_USER):
                code = _gen_invite_code()
                conn.execute(
                    "INSERT INTO invites (code, owner_user_id, created_at) VALUES (?, ?, ?)",
                    (code, founder_id, now),
                )


def _generate_invites_for_user(conn: sqlite3.Connection, user_id: int, count: int = INVITES_PER_USER) -> list[str]:
    codes: list[str] = []
    now = _now_iso()
    for _ in range(count):
        for _attempt in range(10):
            code = _gen_invite_code()
            exists = conn.execute("SELECT 1 FROM invites WHERE code = ?", (code,)).fetchone()
            if not exists:
                conn.execute(
                    "INSERT INTO invites (code, owner_user_id, created_at) VALUES (?, ?, ?)",
                    (code, user_id, now),
                )
                codes.append(code)
                break
    return codes


# ========================
# الحسابات والدعوات (Auth & Invites)
# ========================
def register_with_invite(name: str, email: str, password: str, invite_code: str) -> dict[str, Any]:
    clean_name = name.strip()
    clean_email = email.strip().lower()
    clean_code = invite_code.strip().upper()

    if not clean_name or len(clean_name) < 2:
        return {"ok": False, "error": "يرجى إدخال اسم صحيح."}
    if not clean_email or "@" not in clean_email:
        return {"ok": False, "error": "يرجى إدخال بريد إلكتروني صحيح."}
    if len(password) < 6:
        return {"ok": False, "error": "كلمة المرور يجب أن تكون 6 أحرف على الأقل."}
    if not clean_code:
        return {"ok": False, "error": "كود الدعوة مطلوب للتسجيل في نبيه."}

    with get_conn() as conn:
        inv = conn.execute("SELECT * FROM invites WHERE UPPER(code) = ?", (clean_code,)).fetchone()
        if not inv:
            return {"ok": False, "error": "كود الدعوة غير صحيح."}
        if inv["used_at"] is not None:
            return {"ok": False, "error": "كود الدعوة هذا مستخدم بالفعل."}

        existing = conn.execute("SELECT id FROM users WHERE email = ?", (clean_email,)).fetchone()
        if existing:
            return {"ok": False, "error": "هذا البريد الإلكتروني مسجل بالفعل."}

        pw_hash, salt = _hash_password(password)
        now = _now_iso()
        cur = conn.execute(
            """
            INSERT INTO users (name, email, password_hash, password_salt, invited_by_user_id, invited_by_code, role, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'member', ?)
            """,
            (clean_name, clean_email, pw_hash, salt, inv["owner_user_id"], inv["code"], now),
        )
        new_user_id = cur.lastrowid

        conn.execute(
            """
            UPDATE invites
            SET used_by_user_id = ?, used_by_channel = 'web', used_at = ?
            WHERE code = ?
            """,
            (new_user_id, now, inv["code"]),
        )

        # كل مستخدم جديد يحصل على 10 دعوات تلقائياً
        _generate_invites_for_user(conn, new_user_id, INVITES_PER_USER)

        token = secrets.token_urlsafe(32)
        conn.execute(
            "INSERT INTO auth_tokens (token, user_id, created_at) VALUES (?, ?, ?)",
            (token, new_user_id, now),
        )

    return {
        "ok": True,
        "token": token,
        "user": {
            "id": new_user_id,
            "name": clean_name,
            "email": clean_email,
            "role": "member",
        },
    }


def login_user(email: str, password: str) -> dict[str, Any]:
    clean_email = email.strip().lower()
    with get_conn() as conn:
        user = conn.execute("SELECT * FROM users WHERE email = ?", (clean_email,)).fetchone()
        if not user or not verify_password(password, user["password_hash"], user["password_salt"]):
            return {"ok": False, "error": "البريد الإلكتروني أو كلمة المرور غير صحيحة."}

        token = secrets.token_urlsafe(32)
        conn.execute(
            "INSERT INTO auth_tokens (token, user_id, created_at) VALUES (?, ?, ?)",
            (token, user["id"], _now_iso()),
        )

    return {
        "ok": True,
        "token": token,
        "user": {
            "id": user["id"],
            "name": user["name"],
            "email": user["email"],
            "role": user["role"],
        },
    }


def logout_token(token: str) -> None:
    if not token:
        return
    with get_conn() as conn:
        conn.execute("DELETE FROM auth_tokens WHERE token = ?", (token,))


def get_user_by_token(token: str) -> Optional[dict[str, Any]]:
    if not token:
        return None
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT u.id, u.name, u.email, u.role, u.created_at
            FROM auth_tokens t
            JOIN users u ON u.id = t.user_id
            WHERE t.token = ?
            """,
            (token,),
        ).fetchone()
        return dict(row) if row else None


def get_user_invites(user_id: int) -> dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT i.code, i.used_by_channel, i.used_by_external_id, i.used_at, i.created_at,
                   u.name AS used_by_name, u.email AS used_by_email
            FROM invites i
            LEFT JOIN users u ON u.id = i.used_by_user_id
            WHERE i.owner_user_id = ?
            ORDER BY (i.used_at IS NOT NULL) ASC, i.created_at ASC
            """,
            (user_id,),
        ).fetchall()
    items = [dict(r) for r in rows]
    remaining = sum(1 for x in items if x["used_at"] is None)
    return {
        "total": len(items),
        "remaining": remaining,
        "used": len(items) - remaining,
        "invites": items,
    }


def is_channel_identity_authorized(channel: str, external_id: str) -> bool:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT 1 FROM channel_identities WHERE channel = ? AND external_id = ?",
            (channel, str(external_id)),
        ).fetchone()
        return row is not None


def activate_channel_with_invite(channel: str, external_id: str, invite_code: str) -> dict[str, Any]:
    """تفعيل مستخدم تلجرام أو واتساب بكود دعوة صالح (مرة واحدة لكل حساب)."""
    clean_code = invite_code.strip().upper()
    ext_id = str(external_id)
    with get_conn() as conn:
        already = conn.execute(
            "SELECT invite_code FROM channel_identities WHERE channel = ? AND external_id = ?",
            (channel, ext_id),
        ).fetchone()
        if already:
            return {"ok": True, "already_active": True, "invite_code": already["invite_code"]}

        inv = conn.execute("SELECT * FROM invites WHERE UPPER(code) = ?", (clean_code,)).fetchone()
        if not inv:
            return {"ok": False, "error": "كود الدعوة غير صحيح. تأكد من الكود وحاول مرة أخرى."}
        if inv["used_at"] is not None:
            return {"ok": False, "error": "كود الدعوة هذا مستخدم بالفعل. اطلب كود دعوة جديد من أحد مستخدمي نبيه."}

        now = _now_iso()
        conn.execute(
            """
            UPDATE invites
            SET used_by_channel = ?, used_by_external_id = ?, used_at = ?
            WHERE code = ?
            """,
            (channel, ext_id, now, inv["code"]),
        )
        conn.execute(
            """
            INSERT INTO channel_identities (channel, external_id, user_id, invite_code, activated_at)
            VALUES (?, ?, NULL, ?, ?)
            """,
            (channel, ext_id, inv["code"], now),
        )
    return {"ok": True, "already_active": False, "invite_code": inv["code"]}


# ========================
# الجلسات والرسائل
# ========================
def make_session_key(channel: str, user_id: str) -> str:
    return f"{channel}:{user_id}"


def get_interaction_id(channel: str, user_id: str) -> Optional[str]:
    key = make_session_key(channel, user_id)
    with get_conn() as conn:
        row = conn.execute(
            "SELECT interaction_id FROM sessions WHERE session_key = ?", (key,)
        ).fetchone()
        return row["interaction_id"] if row else None


def save_interaction_id(channel: str, user_id: str, interaction_id: Optional[str]) -> None:
    key = make_session_key(channel, user_id)
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO sessions (session_key, channel, user_id, interaction_id, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(session_key) DO UPDATE SET
                interaction_id = excluded.interaction_id,
                updated_at = excluded.updated_at
            """,
            (key, channel, user_id, interaction_id, _now_iso()),
        )


def reset_session(channel: str, user_id: str) -> None:
    key = make_session_key(channel, user_id)
    with get_conn() as conn:
        conn.execute("DELETE FROM sessions WHERE session_key = ?", (key,))


def save_message(
    channel: str,
    user_id: str,
    role: str,
    content: str,
    tools_used: Optional[list[dict[str, Any]]] = None,
) -> None:
    key = make_session_key(channel, user_id)
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO messages (session_key, channel, user_id, role, content, tools_used, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                key,
                channel,
                user_id,
                role,
                content,
                json.dumps(tools_used, ensure_ascii=False) if tools_used else None,
                _now_iso(),
            ),
        )


def get_chat_history(channel: str, user_id: str, limit: int = 50) -> list[dict[str, Any]]:
    key = make_session_key(channel, user_id)
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT role, content, tools_used, created_at
            FROM messages
            WHERE session_key = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (key, limit),
        ).fetchall()
    result = []
    for r in reversed(rows):
        result.append(
            {
                "role": r["role"],
                "content": r["content"],
                "tools_used": json.loads(r["tools_used"]) if r["tools_used"] else [],
                "created_at": r["created_at"],
            }
        )
    return result


# ========================
# أدوات الـ AI Agent (حجوزات/أوردرات/تذاكر)
# ========================
def insert_appointment(
    channel: str,
    user_id: str,
    customer_name: str,
    phone: str,
    service: str,
    date: str,
    time: str,
    notes: str = "",
) -> dict[str, Any]:
    with get_conn() as conn:
        cur = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 AS next_id FROM appointments")
        next_num = 1000 + cur.fetchone()["next_id"]
        ref_id = f"BK-{next_num}"
        created_at = _now_iso()
        conn.execute(
            """
            INSERT INTO appointments (reference_id, channel, user_id, customer_name, phone, service, date, time, notes, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'confirmed', ?)
            """,
            (ref_id, channel, user_id, customer_name, phone, service, date, time, notes, created_at),
        )
    return {
        "reference_id": ref_id,
        "customer_name": customer_name,
        "phone": phone,
        "service": service,
        "date": date,
        "time": time,
        "notes": notes,
        "status": "confirmed",
        "created_at": created_at,
    }


def insert_order(
    channel: str,
    user_id: str,
    customer_name: str,
    phone: str,
    item: str,
    quantity: int = 1,
    address: str = "",
    notes: str = "",
) -> dict[str, Any]:
    with get_conn() as conn:
        cur = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 AS next_id FROM orders")
        next_num = 2000 + cur.fetchone()["next_id"]
        ref_id = f"ORD-{next_num}"
        created_at = _now_iso()
        conn.execute(
            """
            INSERT INTO orders (reference_id, channel, user_id, customer_name, phone, item, quantity, address, notes, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_confirmation', ?)
            """,
            (ref_id, channel, user_id, customer_name, phone, item, int(quantity), address, notes, created_at),
        )
    return {
        "reference_id": ref_id,
        "customer_name": customer_name,
        "phone": phone,
        "item": item,
        "quantity": int(quantity),
        "address": address,
        "notes": notes,
        "status": "pending_confirmation",
        "created_at": created_at,
    }


def insert_ticket(
    channel: str,
    user_id: str,
    customer_name: str,
    reason: str,
    contact_info: str = "",
) -> dict[str, Any]:
    with get_conn() as conn:
        cur = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 AS next_id FROM tickets")
        next_num = 3000 + cur.fetchone()["next_id"]
        ref_id = f"TCK-{next_num}"
        created_at = _now_iso()
        conn.execute(
            """
            INSERT INTO tickets (reference_id, channel, user_id, customer_name, contact_info, reason, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'open', ?)
            """,
            (ref_id, channel, user_id, customer_name, contact_info, reason, created_at),
        )
    return {
        "reference_id": ref_id,
        "customer_name": customer_name,
        "contact_info": contact_info,
        "reason": reason,
        "status": "open",
        "created_at": created_at,
    }


def find_by_reference(reference_id: str) -> Optional[dict[str, Any]]:
    ref = reference_id.strip().upper()
    with get_conn() as conn:
        if ref.startswith("BK-"):
            row = conn.execute(
                "SELECT * FROM appointments WHERE UPPER(reference_id) = ?", (ref,)
            ).fetchone()
            if row:
                return {"type": "appointment", **dict(row)}
        elif ref.startswith("ORD-"):
            row = conn.execute(
                "SELECT * FROM orders WHERE UPPER(reference_id) = ?", (ref,)
            ).fetchone()
            if row:
                return {"type": "order", **dict(row)}
        elif ref.startswith("TCK-"):
            row = conn.execute(
                "SELECT * FROM tickets WHERE UPPER(reference_id) = ?", (ref,)
            ).fetchone()
            if row:
                return {"type": "ticket", **dict(row)}
        else:
            for table, kind in (
                ("appointments", "appointment"),
                ("orders", "order"),
                ("tickets", "ticket"),
            ):
                row = conn.execute(
                    f"SELECT * FROM {table} WHERE UPPER(reference_id) = ?", (ref,)
                ).fetchone()
                if row:
                    return {"type": kind, **dict(row)}
    return None


def get_dashboard_data() -> dict[str, Any]:
    with get_conn() as conn:
        appointments = [
            dict(r) for r in conn.execute("SELECT * FROM appointments ORDER BY id DESC LIMIT 50").fetchall()
        ]
        orders = [
            dict(r) for r in conn.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 50").fetchall()
        ]
        tickets = [
            dict(r) for r in conn.execute("SELECT * FROM tickets ORDER BY id DESC LIMIT 50").fetchall()
        ]
        total_messages = conn.execute("SELECT COUNT(*) AS cnt FROM messages").fetchone()["cnt"]
        total_sessions = conn.execute("SELECT COUNT(*) AS cnt FROM sessions").fetchone()["cnt"]
        total_users = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()["cnt"]
        active_invites = conn.execute("SELECT COUNT(*) AS cnt FROM invites WHERE used_at IS NULL").fetchone()["cnt"]
    return {
        "stats": {
            "users": total_users,
            "active_invites": active_invites,
            "appointments": len(appointments),
            "orders": len(orders),
            "tickets": len(tickets),
            "messages": total_messages,
            "sessions": total_sessions,
        },
        "appointments": appointments,
        "orders": orders,
        "tickets": tickets,
    }
