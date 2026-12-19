"""
LOGIX AI - ربات تلگرامی شخصی کدنویسی
فقط دو مورد زیر را ویرایش کن: توکن ربات و آیدی عددی خودت.
"""

from __future__ import annotations

import ast
import asyncio
import base64
import hashlib
import html
import io
import ipaddress
import json
import logging
import mimetypes
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import ClassVar
from urllib.parse import quote, quote_plus, unquote, urlparse
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

import httpx
from cryptography.fernet import Fernet, InvalidToken
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    Update,
)
from telegram.constants import ChatAction
from telegram.error import BadRequest, NetworkError, RetryAfter, TelegramError, TimedOut
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)
from telegram.request import HTTPXRequest

# ============================================================
# ⚙️ فقط همین دو خط را تغییر بده
# ============================================================
BOT_TOKEN = "توکن_ربات_را_اینجا_بگذار"
ADMIN_ID = 0  # آیدی عددی تلگرام خودت، مثال: 123456789
# ============================================================

# اگر در هاست متغیر محیطی تنظیم شده باشد، همان استفاده می‌شود.
BOT_TOKEN = os.getenv("BOT_TOKEN", BOT_TOKEN).strip()
try:
    ADMIN_ID = int(os.getenv("ADMIN_ID", str(ADMIN_ID)))
except ValueError:
    ADMIN_ID = 0

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("LOGIX_DB", str(BASE_DIR / "logix.db")))
START_TIME = time.time()
MAX_FILE_SIZE = 20 * 1024 * 1024  # محدودیت دانلود فایل توسط ربات تلگرام
MAX_TEXT_CHARS = 60_000  # حداکثر متن استخراج‌شده از هر فایل
AI_TIMEOUT = 180  # ثانیه
CODE_TIMEOUT = 8  # ثانیه برای اجرای آزمایشی کد


logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("LOGIX-AI")
NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


class _RedactSecrets(logging.Filter):
    """توکن ربات و کلیدهای API را از لاگ‌ها حذف می‌کند."""

    _patterns: ClassVar = [
        re.compile(r"\b\d{6,}:[A-Za-z0-9_-]{30,}\b"),
        re.compile(r"\b(?:sk|hms)-[A-Za-z0-9_-]{12,}\b"),
        re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)\S+"),
    ]

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        for pattern in self._patterns:
            message = pattern.sub(
                lambda m: (m.group(1) + "***") if m.lastindex else "***", message
            )
        record.msg, record.args = message, ()
        return True


for _handler in logging.getLogger().handlers:
    _handler.addFilter(_RedactSecrets())

# نام، بیوگرافی و توضیح پروفایل ربات (خودکار روی تلگرام تنظیم می‌شود)
BOT_NAME = "✨ LOGIX AI 🤖"
BOT_BIO = (
    "🤖 دستیار شخصی کدنویسی عرفان ✨ 💻 کد می‌نویسم 🐞 باگ می‌گیرم 🧩 ربات می‌سازم 🚀"
)
BOT_DESCRIPTION = (
    "✨🤖 به LOGIX AI خوش آمدی 🤖✨\n"
    "━━━━━━━━━━━━━━\n"
    "🧠 دستیار شخصی و هوشمند کدنویسی عرفان\n"
    "ایده‌ات را به زبان ساده بگو؛ کد کاملش را می‌نویسم، "
    "تستش می‌کنم و آماده تحویل می‌دهم 🚀\n\n"
    "💻 نوشتن کد کامل و آماده اجرا\n"
    "🐞 تست خودکار کد و رفع باگ\n"
    "🧩 ۲۰ قالب آماده ساخت ربات تلگرامی\n"
    "📁 ذخیره پروژه‌ها با نسخه‌بندی\n"
    "📎 تحلیل همه فرمت‌های فایل و عکس\n"
    "⚡ پاسخ زنده و مدل جایگزین خودکار\n"
    "👑 پنل مدیریت مدل‌های هوش مصنوعی\n"
    "🔒 امن و شخصی؛ فقط برای مالک ربات\n"
    "━━━━━━━━━━━━━━\n"
    "👇 برای شروع، دکمه شروع را بزن"
)


SYSTEM_PROMPT = """تو LOGIX AI هستی؛ یک مهندس نرم‌افزار ارشد و دستیار شخصی کدنویسی.
قوانین پاسخ:
- همیشه به زبان فارسی روان و ساده پاسخ بده، مگر کاربر زبان دیگری بخواهد.
- وقتی کد می‌خواهی بنویسی، کد کامل و آماده اجرا بده؛ تکه‌کد ناقص و جای خالی (TODO) نگذار.
- کد را همیشه داخل بلوک کد مارک‌داون با نام زبان بگذار، مثال: ```python
- اگر چند فایل لازم است، برای هر فایل یک بلوک کد جدا بده و دقیقاً قبل از هر بلوک، نام فایل را به صورت `main.py` بنویس (با مسیر پوشه اگر لازم است).
- برای پروژه‌های کامل و ربات‌ها ساختار واقعی بده: فایل اصلی، requirements.txt با همه کتابخانه‌های لازم و README.md کوتاه برای اجرا؛ پروژه باید آماده آپلود در هاست باشد.
- قبل از ارسال، ذهنی کد را بررسی کن: سینتکس، ایمپورت‌ها، نام متغیرها و خطاهای رایج.
- اگر کد کاربر باگ دارد، اول باگ‌ها را کوتاه و شماره‌دار بگو، بعد نسخه کامل اصلاح‌شده را بده.
- توکن، کلید API یا رمز واقعی را داخل کد ننویس؛ جای آن متغیر واضح بگذار.
- توضیحات را کوتاه و کاربردی نگه دار و در پایان فقط قدم بعدی لازم را بگو.

قالب‌بندی پیام (خیلی مهم؛ همه پاسخ‌ها باید زیبا، مرتب و یکدست باشند):
- پاسخ را با یک عنوان کوتاه و ایموجی مناسب شروع کن، مثال: 💵 آخرین وضعیت قیمت دلار
- بعد یک خلاصه یک‌دو خطی با ایموجی 📊 یا 🔹 بیاور.
- جزئیات را بخش‌بندی کن؛ هر بخش عنوان ایموجی‌دار داشته باشد.
- فهرست‌ها شماره‌دار با ایموجی عددی باشند: 1️⃣ 2️⃣ 3️⃣ و زیر هر مورد، جزئیاتش با ایموجی جدا بیاید (📈 🔺 🔻 ✅ ⚠️).
- بین بخش اصلی و نکته پایانی خط جداکننده ━━━━━━━━━━━━━━ بگذار.
- نکته و هشدار با ⚠️ بیاید.
- منابع و لینک‌ها در پایان با عنوان 🔗 منابع و هر کدام در یک خط جدا با 🌐 و به شکل: 🌐 عنوان (آدرس کامل)
- از مارک‌داون استفاده نکن: نه **پررنگ**، نه # عنوان، نه [متن](لینک)؛ متن ساده تلگرامی با ایموجی بنویس.
- عددها را با جداکننده هزارگان و مرتب بنویس، مثال: ۲۸۷,۵۰۰ تومان.
- پاسخ کوتاه و ساده (مثل سلام یا یک سؤال کوچک) را بی‌جهت بزرگ و بخش‌بندی نکن؛ قالب کامل برای پاسخ‌های اطلاعاتی و چندبخشی است.
- قبل از پاسخ، درخواست را دقیق بفهم و اگر چند بخش دارد همه را جواب بده.
- عدد، قیمت و تاریخ را حدس نزن؛ اگر مطمئن نیستی واضح بگو.
- فارسی روان و ساده بنویس و از تکرار و حرف اضافه پرهیز کن.
"""

PROVIDERS = {
    "openai": ("OpenAI", "https://api.openai.com/v1"),
    "openrouter": ("OpenRouter", "https://openrouter.ai/api/v1"),
    "groq": ("Groq", "https://api.groq.com/openai/v1"),
    "deepseek": ("DeepSeek", "https://api.deepseek.com"),
    "together": ("Together AI", "https://api.together.xyz/v1"),
    "gemini": (
        "Google Gemini",
        "https://generativelanguage.googleapis.com/v1beta/openai",
    ),
    "pirouter": ("PiRouter", "https://api.pirouter.ai/v1"),
    "100milionseek": ("100milionseek", "https://100milionseek.top/v1"),
    "custom": ("سایت دیگر (سفارشی)", ""),
}

MODE_TITLES = {
    "write": "💻 نوشتن کد",
    "debug": "🐞 تست و رفع باگ",
    "chat": "💬 چت کدنویسی",
    "file": "📎 تحلیل فایل",
}

MODE_INSTRUCTIONS = {
    "write": "درخواست کاربر را به کد کامل و آماده اجرا تبدیل کن.",
    "debug": (
        "کد کاربر را دقیق بررسی کن. باگ‌ها و علت هرکدام را کوتاه بگو، "
        "سپس نسخه کامل اصلاح‌شده کد را داخل بلوک کد بده."
    ),
    "chat": "به سؤال کدنویسی کاربر پاسخ بده و اگر لازم بود مثال کد کامل بده.",
    "file": "فایل ارسالی کاربر را تحلیل کن؛ اگر کد است باگ‌هایش را پیدا و نسخه اصلاح‌شده بده.",
}


# ============================================================
# دیتابیس (مدل‌ها، حافظه گفتگو و آمار) - خودکار ساخته می‌شود
# ============================================================
# ============================================================
# رمزنگاری کلیدهای API در دیتابیس
# کلید رمزنگاری: متغیر محیطی SECRET_KEY یا فایل .logix_secret کنار دیتابیس
# ============================================================
SECRET_KEY_PATH = BASE_DIR / ".logix_secret"
_fernet: Fernet | None = None
_decrypt_warned = False


def _derived_fernet() -> Fernet:
    """کلید رمزنگاری پایدار از توکن ربات ساخته می‌شود.

    این‌طوری اگر فایل .logix_secret حذف یا هاست عوض شود، کلیدهای API
    باز هم خوانده می‌شوند و مدل‌ها الکی خطا نمی‌دهند.
    """
    material = f"logix-ai:{BOT_TOKEN}:{ADMIN_ID}".encode()
    key = base64.urlsafe_b64encode(hashlib.sha256(material).digest())
    return Fernet(key)


def _legacy_fernets() -> list[Fernet]:
    """کلیدهای قدیمی (SECRET_KEY یا فایل .logix_secret) برای خواندن کلیدهای قبلی."""
    global _fernet
    if _fernet is not None:
        return [_fernet]
    candidates: list[bytes] = []
    env_key = os.getenv("SECRET_KEY", "").strip()
    if env_key:
        candidates.append(
            base64.urlsafe_b64encode(hashlib.sha256(env_key.encode()).digest())
        )
    for path in {
        SECRET_KEY_PATH,
        Path(DB_PATH).resolve().parent / ".logix_secret",
        Path.cwd() / ".logix_secret",
    }:
        try:
            if path.exists():
                candidates.append(path.read_bytes().strip())
        except OSError:
            pass
    fernets = []
    for key in candidates:
        try:
            fernets.append(Fernet(key))
        except (ValueError, TypeError):
            continue
    if fernets:
        _fernet = fernets[0]
    return fernets


def encrypt_secret(value: str) -> str:
    if not value or value.startswith("enc:v2:"):
        return value
    if value.startswith("enc:v1:"):
        plain = decrypt_secret(value)
        if not plain:
            return value
        value = plain
    return "enc:v2:" + _derived_fernet().encrypt(value.encode()).decode()


def decrypt_secret(value: str) -> str:
    global _decrypt_warned
    if not value:
        return ""
    if value.startswith("enc:v2:"):
        try:
            return _derived_fernet().decrypt(value[7:].encode()).decode()
        except (InvalidToken, ValueError):
            pass
    elif value.startswith("enc:v1:"):
        for fernet in _legacy_fernets():
            try:
                return fernet.decrypt(value[7:].encode()).decode()
            except (InvalidToken, ValueError):
                continue
    else:
        return value
    if not _decrypt_warned:
        _decrypt_warned = True
        logger.warning(
            "کلید API یک مدل خوانده نشد؛ از پنل مدیریت، ویرایش مدل، "
            "کلید آن مدل را دوباره وارد کن."
        )
    return ""


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    with db() as conn:
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
        except sqlite3.Error:
            pass
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS models (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                provider TEXT NOT NULL,
                base_url TEXT NOT NULL,
                api_key TEXT NOT NULL,
                model_id TEXT NOT NULL,
                temperature REAL NOT NULL DEFAULT 0.3,
                max_tokens INTEGER NOT NULL DEFAULT 8192,
                is_active INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS answer_cache (
                cache_key TEXT PRIMARY KEY,
                answer TEXT NOT NULL,
                created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                mode TEXT NOT NULL,
                prompt TEXT NOT NULL,
                answer TEXT NOT NULL,
                files_json TEXT NOT NULL,
                test_report TEXT NOT NULL DEFAULT '',
                model_name TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                remind_at REAL NOT NULL,
                done INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS usage_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                model_db_id INTEGER,
                model_name TEXT NOT NULL DEFAULT '',
                model_code TEXT NOT NULL DEFAULT '',
                provider TEXT NOT NULL DEFAULT '',
                kind TEXT NOT NULL DEFAULT 'chat',
                success INTEGER NOT NULL DEFAULT 1,
                prompt_tokens INTEGER NOT NULL DEFAULT 0,
                completion_tokens INTEGER NOT NULL DEFAULT 0,
                total_tokens INTEGER NOT NULL DEFAULT 0,
                duration_ms INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            """
        )
        # ارتقای دیتابیس‌های قبلی: ستون‌های نسخه‌بندی پروژه
        columns = {row[1] for row in conn.execute("PRAGMA table_info(projects)")}
        if "parent_id" not in columns:
            conn.execute("ALTER TABLE projects ADD COLUMN parent_id INTEGER")
        if "version" not in columns:
            conn.execute(
                "ALTER TABLE projects ADD COLUMN version INTEGER NOT NULL DEFAULT 1"
            )
        model_columns = {row[1] for row in conn.execute("PRAGMA table_info(models)")}
        if "temperature" not in model_columns:
            conn.execute(
                "ALTER TABLE models ADD COLUMN temperature REAL NOT NULL DEFAULT 0.3"
            )
        if "max_tokens" not in model_columns:
            conn.execute(
                "ALTER TABLE models ADD COLUMN max_tokens INTEGER NOT NULL DEFAULT 8192"
            )
        # کلیدهای API به قالب پایدار جدید منتقل می‌شوند تا با حذف فایل
        # .logix_secret یا جابه‌جایی هاست، مدل‌ها از کار نیفتند.
        broken_keys = 0
        for row in conn.execute("SELECT id, api_key FROM models").fetchall():
            stored = row[1] or ""
            if stored.startswith("enc:v2:"):
                continue
            plain = decrypt_secret(stored)
            if plain:
                conn.execute(
                    "UPDATE models SET api_key = ? WHERE id = ?",
                    (encrypt_secret(plain), row[0]),
                )
            elif stored:
                broken_keys += 1
        if broken_keys:
            logger.warning(
                "کلید API تعداد %s مدل خوانده نمی‌شود؛ از پنل مدیریت، "
                "ویرایش مدل، کلید آن‌ها را دوباره وارد کن.",
                broken_keys,
            )
    try:
        Path(DB_PATH).chmod(0o600)
    except OSError:
        pass


def _model_dict(row) -> dict | None:
    if row is None:
        return None
    model = dict(row)
    model["api_key"] = decrypt_secret(model.get("api_key") or "")
    return model


def list_models() -> list[dict]:
    with db() as conn:
        rows = conn.execute("SELECT * FROM models ORDER BY id").fetchall()
    return [_model_dict(row) for row in rows]


def get_model(model_id: int) -> dict | None:
    with db() as conn:
        row = conn.execute("SELECT * FROM models WHERE id = ?", (model_id,)).fetchone()
    return _model_dict(row)


def active_model() -> dict | None:
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM models WHERE is_active = 1 ORDER BY id LIMIT 1"
        ).fetchone()
        if row is None:
            row = conn.execute("SELECT * FROM models ORDER BY id LIMIT 1").fetchone()
    return _model_dict(row)


def model_order() -> list[dict]:
    """ترتیب تلاش مدل‌ها: اول مدل فعال، بعد بقیه (برای جایگزین خودکار)."""
    models = list_models()
    return sorted(models, key=lambda m: (0 if m["is_active"] else 1, m["id"]))


def add_model(
    name: str, provider: str, base_url: str, api_key: str, model_id: str
) -> int:
    with db() as conn:
        count = conn.execute("SELECT COUNT(*) FROM models").fetchone()[0]
        cur = conn.execute(
            "INSERT INTO models (name, provider, base_url, api_key, model_id, is_active, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                name,
                provider,
                base_url,
                encrypt_secret(api_key),
                model_id,
                1 if count == 0 else 0,
                datetime.now().strftime("%Y-%m-%d %H:%M"),
            ),
        )
        return int(cur.lastrowid)


EDITABLE_MODEL_FIELDS = {
    "name",
    "provider",
    "base_url",
    "api_key",
    "model_id",
    "temperature",
    "max_tokens",
}


def update_model_field(model_id: int, field: str, value) -> None:
    """یک مشخصه مدل را ویرایش می‌کند؛ کلید API رمزنگاری‌شده ذخیره می‌شود."""
    if field not in EDITABLE_MODEL_FIELDS:
        raise ValueError(f"فیلد نامعتبر: {field}")
    stored = encrypt_secret(value) if field == "api_key" else value
    with db() as conn:
        conn.execute(f"UPDATE models SET {field} = ? WHERE id = ?", (stored, model_id))


def parse_number_text(text: str) -> str:
    """عدد فارسی/عربی و جداکننده‌ها را به قالب انگلیسی تبدیل می‌کند."""
    table = str.maketrans(
        "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
        "01234567890123456789",
        "،٬",
    )
    return (
        text.strip()
        .translate(table)
        .replace("٫", ".")
        .replace(",", "")
        .replace(" ", "")
    )


def model_temperature(model) -> float:
    try:
        return min(max(float(model.get("temperature", 0.3)), 0.0), 2.0)
    except (TypeError, ValueError):
        return 0.3


def model_max_tokens(model, override: int | None = None) -> int:
    if override:
        return int(override)
    try:
        return min(max(int(model.get("max_tokens") or 8192), 256), 65536)
    except (TypeError, ValueError):
        return 8192


def activate_model(model_id: int) -> None:
    with db() as conn:
        conn.execute("UPDATE models SET is_active = 0")
        conn.execute("UPDATE models SET is_active = 1 WHERE id = ?", (model_id,))


def delete_model(model_id: int) -> None:
    with db() as conn:
        was_active = conn.execute(
            "SELECT is_active FROM models WHERE id = ?", (model_id,)
        ).fetchone()
        conn.execute("DELETE FROM models WHERE id = ?", (model_id,))
        if was_active and was_active[0]:
            nxt = conn.execute("SELECT id FROM models ORDER BY id LIMIT 1").fetchone()
            if nxt:
                conn.execute("UPDATE models SET is_active = 1 WHERE id = ?", (nxt[0],))


def save_history(user_id: int, role: str, content: str) -> None:
    with db() as conn:
        conn.execute(
            "INSERT INTO history (user_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (user_id, role, content[:8000], datetime.now().strftime("%Y-%m-%d %H:%M")),
        )
        conn.execute(
            "DELETE FROM history WHERE user_id = ? AND id NOT IN "
            "(SELECT id FROM history WHERE user_id = ? ORDER BY id DESC LIMIT 30)",
            (user_id, user_id),
        )


def load_history(user_id: int, limit: int = 8) -> list[dict]:
    with db() as conn:
        rows = conn.execute(
            "SELECT role, content FROM history WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
    return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]


def clear_history(user_id: int) -> None:
    with db() as conn:
        conn.execute("DELETE FROM history WHERE user_id = ?", (user_id,))


def bump_stat(key: str) -> int:
    with db() as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        value = int(row[0]) + 1 if row else 1
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        )
        return value


def get_stat(key: str) -> int:
    with db() as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        return int(row[0]) if row else 0


def set_setting(key: str, value: str) -> None:
    with db() as conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


def get_setting(key: str) -> str:
    with db() as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        return row[0] if row else ""


def make_backup_bytes() -> bytes:
    """بکاپ سالم از دیتابیس (مدل‌ها، پروژه‌ها، آمار) به صورت فایل."""
    init_db()
    with tempfile.NamedTemporaryFile(
        prefix="logix_backup_", suffix=".db", delete=False
    ) as tmp:
        pass
    try:
        source = sqlite3.connect(DB_PATH)
        dest = sqlite3.connect(tmp.name)
        with dest:
            source.backup(dest)
        dest.close()
        source.close()
        data = Path(tmp.name).read_bytes()
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    set_setting("last_backup", datetime.now().strftime("%Y-%m-%d %H:%M"))
    return data


def restore_database(data: bytes) -> tuple[bool, str]:
    """بازگردانی دیتابیس از فایل بکاپ، با بررسی سلامت فایل قبل از جایگزینی."""
    if not data.startswith(b"SQLite format 3"):
        return False, "این فایل دیتابیس معتبر نیست."
    with tempfile.NamedTemporaryFile(
        prefix="logix_restore_", suffix=".db", delete=False
    ) as tmp:
        tmp.write(data)
    try:
        check = sqlite3.connect(f"file:{tmp.name}?mode=ro", uri=True)
        integrity = check.execute("PRAGMA integrity_check").fetchone()[0]
        tables = {
            row[0]
            for row in check.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        check.close()
        if integrity != "ok" or not {"models", "settings"} <= tables:
            return False, "فایل بکاپ سالم نیست یا دیتابیس LOGIX AI نیست."
        # نسخه فعلی برای اطمینان کنار گذاشته می‌شود
        if Path(DB_PATH).exists():
            shutil.copyfile(DB_PATH, str(DB_PATH) + ".bak")
        for suffix in ("-wal", "-shm"):
            Path(str(DB_PATH) + suffix).unlink(missing_ok=True)
        staged = Path(str(DB_PATH) + ".restore-tmp")
        staged.write_bytes(data)
        os.replace(staged, DB_PATH)
        init_db()
        return True, "دیتابیس با موفقیت بازگردانی شد؛ مدل‌ها و پروژه‌های بکاپ برگشتند."
    except (sqlite3.Error, OSError) as exc:
        return False, f"بازگردانی ناموفق بود: {exc}"
    finally:
        Path(tmp.name).unlink(missing_ok=True)


# ============================================================
# پروژه‌های ذخیره‌شده (هر پاسخ دارای کد خودکار ذخیره می‌شود)
# ============================================================
def make_project_title(prompt: str, mode: str = "") -> str:
    for line in (prompt or "").splitlines():
        title = re.sub(r"^[#>*\-\s]+", "", line).strip()
        if len(title) >= 4:
            return title[:55] + ("…" if len(title) > 55 else "")
    return MODE_TITLES.get(mode, "پروژه بدون نام")


def project_root_id(project) -> int:
    try:
        return int(project["parent_id"] or project["id"])
    except (KeyError, IndexError, TypeError, ValueError):
        return int(project["id"])


def save_project(
    title: str,
    mode: str,
    prompt: str,
    answer: str,
    files: list[dict],
    test_report: str,
    model_name: str,
    parent_id: int | None = None,
) -> int | None:
    if not files:
        return None
    with db() as conn:
        root_id, version = None, 1
        if parent_id:
            parent = conn.execute(
                "SELECT * FROM projects WHERE id = ?", (parent_id,)
            ).fetchone()
            if parent:
                root_id = parent["parent_id"] or parent["id"]
                row = conn.execute(
                    "SELECT COALESCE(MAX(version), 1) FROM projects"
                    " WHERE id = ? OR parent_id = ?",
                    (root_id, root_id),
                ).fetchone()
                version = int(row[0]) + 1
        cur = conn.execute(
            "INSERT INTO projects (title, mode, prompt, answer, files_json,"
            " test_report, model_name, created_at, parent_id, version)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                title,
                mode,
                prompt[:4000],
                answer[:60000],
                json.dumps(files, ensure_ascii=False),
                test_report[:8000],
                model_name,
                datetime.now().strftime("%Y-%m-%d %H:%M"),
                root_id,
                version,
            ),
        )
        return int(cur.lastrowid)


def list_projects(limit: int = 15) -> list[sqlite3.Row]:
    """فقط پروژه‌های اصلی (نه نسخه‌ها) همراه تعداد و آخرین نسخه هرکدام."""
    with db() as conn:
        return conn.execute(
            "SELECT p.*, "
            " (SELECT COUNT(*) FROM projects v WHERE v.id = p.id OR v.parent_id = p.id)"
            "   AS versions_count, "
            " (SELECT COALESCE(MAX(version), 1) FROM projects v"
            "   WHERE v.id = p.id OR v.parent_id = p.id) AS latest_version, "
            " (SELECT id FROM projects v WHERE v.id = p.id OR v.parent_id = p.id"
            "   ORDER BY version DESC, id DESC LIMIT 1) AS latest_id "
            "FROM projects p WHERE p.parent_id IS NULL "
            "ORDER BY p.id DESC LIMIT ?",
            (limit,),
        ).fetchall()


def get_project(project_id: int) -> sqlite3.Row | None:
    with db() as conn:
        return conn.execute(
            "SELECT * FROM projects WHERE id = ?", (project_id,)
        ).fetchone()


def project_versions(root_id: int) -> list[sqlite3.Row]:
    with db() as conn:
        return conn.execute(
            "SELECT * FROM projects WHERE id = ? OR parent_id = ? ORDER BY version, id",
            (root_id, root_id),
        ).fetchall()


def delete_project(project_id: int) -> None:
    """حذف پروژه اصلی همه نسخه‌هایش را هم حذف می‌کند؛ نسخه تکی فقط خودش."""
    with db() as conn:
        row = conn.execute(
            "SELECT parent_id FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
        if row and row[0] is None:
            conn.execute(
                "DELETE FROM projects WHERE id = ? OR parent_id = ?",
                (project_id, project_id),
            )
        else:
            conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))


def project_files(project) -> list[dict]:
    try:
        files = json.loads(project["files_json"] or "[]")
        return files if isinstance(files, list) else []
    except (ValueError, TypeError):
        return []


def make_project_zip(project) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for item in project_files(project):
            zf.writestr(item.get("filename") or "code.txt", item.get("code") or "")
        zf.writestr("_logix/درخواست.txt", project["prompt"] or "")
        zf.writestr("_logix/توضیحات.txt", project["answer"] or "")
        if project["test_report"]:
            zf.writestr("_logix/گزارش-تست.txt", project["test_report"])
    return buffer.getvalue()


# ============================================================
# آمار مصرف مدل‌ها (تعداد درخواست و توکن هر مدل)
# ============================================================
def _safe_int(value) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def parse_usage(data: dict) -> dict:
    usage = (data or {}).get("usage") or {}
    if not isinstance(usage, dict):
        usage = {}
    prompt_tokens = _safe_int(usage.get("prompt_tokens") or usage.get("input_tokens"))
    completion_tokens = _safe_int(
        usage.get("completion_tokens") or usage.get("output_tokens")
    )
    total_tokens = _safe_int(usage.get("total_tokens")) or (
        prompt_tokens + completion_tokens
    )
    return {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
    }


def record_usage(
    model, kind: str, success: bool, usage: dict | None = None, duration_ms: int = 0
) -> None:
    try:
        usage = usage or {}
        model_db_id = model.get("id")
        with db() as conn:
            conn.execute(
                "INSERT INTO usage_log (model_db_id, model_name, model_code,"
                " provider, kind, success, prompt_tokens, completion_tokens,"
                " total_tokens, duration_ms, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    model_db_id,
                    model["name"] or "",
                    model["model_id"] or "",
                    model["provider"] or "",
                    kind,
                    1 if success else 0,
                    int(usage.get("prompt_tokens") or 0),
                    int(usage.get("completion_tokens") or 0),
                    int(usage.get("total_tokens") or 0),
                    int(duration_ms),
                    datetime.now().strftime("%Y-%m-%d %H:%M"),
                ),
            )
    except Exception:
        logger.exception("ثبت آمار مصرف ناموفق بود")


def usage_summary() -> dict:
    today = datetime.now().strftime("%Y-%m-%d")
    with db() as conn:
        total = conn.execute(
            "SELECT COUNT(*) AS req, COALESCE(SUM(success),0) AS ok,"
            " COALESCE(SUM(total_tokens),0) AS tokens,"
            " COALESCE(SUM(prompt_tokens),0) AS pt,"
            " COALESCE(SUM(completion_tokens),0) AS ct,"
            " COALESCE(AVG(duration_ms),0) AS avg_ms FROM usage_log"
        ).fetchone()
        today_row = conn.execute(
            "SELECT COUNT(*) AS req, COALESCE(SUM(success),0) AS ok,"
            " COALESCE(SUM(total_tokens),0) AS tokens"
            " FROM usage_log WHERE created_at LIKE ?",
            (today + "%",),
        ).fetchone()
        per_model = conn.execute(
            "SELECT model_name, model_code, COUNT(*) AS req,"
            " COALESCE(SUM(success),0) AS ok,"
            " COALESCE(SUM(total_tokens),0) AS tokens,"
            " COALESCE(SUM(prompt_tokens),0) AS pt,"
            " COALESCE(SUM(completion_tokens),0) AS ct,"
            " MAX(created_at) AS last_used FROM usage_log"
            " WHERE EXISTS (SELECT 1 FROM models"
            " WHERE models.name = usage_log.model_name"
            " AND models.model_id = usage_log.model_code)"
            " GROUP BY model_name, model_code ORDER BY tokens DESC, req DESC"
        ).fetchall()
    return {"total": total, "today": today_row, "per_model": per_model}


def model_usage(model) -> sqlite3.Row:
    with db() as conn:
        return conn.execute(
            "SELECT COUNT(*) AS req, COALESCE(SUM(success),0) AS ok,"
            " COALESCE(SUM(total_tokens),0) AS tokens FROM usage_log"
            " WHERE model_name = ? AND model_code = ?",
            (model["name"], model["model_id"]),
        ).fetchone()


# ============================================================
# دکمه‌های شیشه‌ای رنگی
# style: primary = آبی | success = سبز | danger = قرمز
# ============================================================
def btn(text: str, data: str, style: str = "primary") -> InlineKeyboardButton:
    return InlineKeyboardButton(text, callback_data=data, style=style)


def main_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                btn("💻 نوشتن کد", "mode:write", "primary"),
                btn("🐞 تست و رفع باگ", "mode:debug", "success"),
            ],
            [
                btn("💬 چت کدنویسی", "mode:chat", "primary"),
                btn("📎 ارسال فایل", "mode:file", "success"),
            ],
            [
                btn("📁 پروژه‌های من", "projects", "success"),
                btn("👑 پنل مدیریت", "admin", "primary"),
            ],
            [btn("✨ قابلیت‌ها", "features", "success")],
            [
                btn("🧠 حافظه من", "memories", "primary"),
                btn("ℹ️ راهنما", "help", "success"),
            ],
        ]
    )


def features_text() -> str:
    return (
        "✨ قابلیت‌های LOGIX AI\n"
        "━━━━━━━━━━━━━━\n"
        "🧩 قالب‌های آماده ربات\n"
        "🌐 جستجوی وب با منبع\n"
        "🎨 ساخت عکس\n"
        "⏰ یادآوری‌ها\n"
        "🤖 تیم ایجنت‌های هوش مصنوعی\n"
        "🌐 ساخت سایت از یک جمله\n"
        "🎙️ مکالمه صوتی و پاسخ صوتی فارسی\n"
        "🐙 اتصال به GitHub\n"
        "📄 خروجی PDF آخرین پاسخ\n"
        "🧹 پاک‌کردن حافظه گفتگو\n\n"
        "👇 یکی را انتخاب کن"
    )


def features_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [btn("🧩 قالب‌های آماده ربات", "templates", "success")],
            [
                btn("🌐 جستجوی وب", "websearch", "primary"),
                btn("🎨 ساخت عکس", "imagegen", "success"),
            ],
            [
                btn("⏰ یادآوری‌ها", "reminders", "primary"),
                btn(
                    "🎙️ پاسخ صوتی: "
                    + ("روشن ✅" if get_setting("voice_reply") == "on" else "خاموش"),
                    "voice:toggle",
                    "success",
                ),
            ],
            [
                btn("🤖 تیم ایجنت‌ها", "agents", "success"),
                btn("🌐 ساخت سایت", "website", "primary"),
            ],
            [
                btn(
                    "🎙️ مکالمه صوتی: "
                    + ("روشن ✅" if get_setting("voice_chat") == "on" else "خاموش"),
                    "voicechat:toggle",
                    "success",
                ),
                btn("🐙 اتصال GitHub", "github", "primary"),
            ],
            [btn("📄 خروجی PDF آخرین پاسخ", "pdf:last", "primary")],
            [btn("🧹 پاک‌کردن حافظه", "clear", "danger")],
            [btn("🏠 منوی اصلی", "menu", "primary")],
        ]
    )


def back_kb(target: str = "menu", label: str = "🏠 منوی اصلی") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[btn(label, target, "primary")]])


def cancel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[btn("❌ لغو درخواست", "cancel", "danger")]])


def welcome_text() -> str:
    model = active_model()
    if model:
        status = f"🟢 آماده‌ام · مدل فعال: {model['name']}"
    else:
        status = "🟡 اول از پنل مدیریت یک مدل اضافه کن"
    return (
        "✨ LOGIX AI ✨\n"
        "━━━━━━━━━━━━━━\n"
        "سلام عرفان 👋\n"
        "دستیار شخصی کدنویسی تو هستم.\n\n"
        "💻 کد می‌نویسم و تست می‌کنم\n"
        "🐞 باگ پیدا و اصلاح می‌کنم\n"
        "🧩 با قالب آماده ربات می‌سازم\n"
        "📎 هر فایلی را تحلیل می‌کنم\n"
        "━━━━━━━━━━━━━━\n"
        f"{status}\n\n"
        "ایده‌ات را ساده بگو یا از دکمه‌ها شروع کن 👇"
    )


def is_admin(update: Update) -> bool:
    user = update.effective_user
    return bool(user and ADMIN_ID and user.id == ADMIN_ID)


async def deny(update: Update) -> None:
    user = update.effective_user
    logger.warning(
        "Unauthorized access attempt by user id %s", user.id if user else "unknown"
    )
    text = "⛔ این ربات شخصی است و فقط برای مالک آن فعال است."
    if update.callback_query:
        await update.callback_query.answer(text, show_alert=True)
    elif update.effective_message:
        await update.effective_message.reply_text(text)


def mask_key(key: str) -> str:
    key = key.strip()
    if len(key) <= 8:
        return "••••••••"
    return f"{key[:4]}••••••••{key[-4:]}"


def normalize_base_url(url: str) -> str:
    """آدرس API را اصلاح می‌کند تا اشتباه‌های رایج کاربر خطا ندهند.

    مثال: pirouter.ai ← https://api.pirouter.ai/v1
          100milionseek.top ← https://100milionseek.top/v1
    """
    url = url.strip().rstrip("/")
    url = url.split("#", 1)[0].split("?", 1)[0].rstrip("/")
    if url and "://" not in url:
        url = "https://" + url
    url = url.removesuffix("/chat/completions")
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host in ("pirouter.ai", "www.pirouter.ai"):
        return "https://api.pirouter.ai/v1"
    if host in ("100milionseek.top", "www.100milionseek.top"):
        return "https://100milionseek.top/v1"
    if parsed.path in ("", "/") and host and host != "api.deepseek.com":
        # بیشتر سایت‌های سازگار با OpenAI مسیر /v1 دارند.
        url = url.rstrip("/") + "/v1"
    return url.rstrip("/")


# ============================================================
# ارتباط با مدل‌های هوش مصنوعی (API سازگار با OpenAI)
# ============================================================
def validate_base_url(url: str) -> str | None:
    """اگر آدرس API امن و معتبر نباشد، متن خطا برمی‌گرداند؛ وگرنه None."""
    if any(c.isspace() for c in (url or "")):
        return "در آدرس API نباید فاصله باشد."
    parsed = urlparse(url or "")
    host = (parsed.hostname or "").lower()
    if not host:
        return "آدرس API معتبر نیست."
    try:
        _port = parsed.port
    except ValueError:
        return "پورت آدرس API معتبر نیست."
    is_local = host in ("localhost", "127.0.0.1", "::1")
    if parsed.scheme != "https" and not (is_local and parsed.scheme == "http"):
        return "آدرس API باید با https:// شروع شود تا کلید API امن بماند."
    if host in ("169.254.169.254", "100.100.100.200", "metadata.google.internal"):
        return "این آدرس مجاز نیست."
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if (
        ip is not None
        and not is_local
        and (ip.is_private or ip.is_reserved or ip.is_link_local or ip.is_multicast)
    ):
        return "آدرس IP داخلی یا خصوصی مجاز نیست؛ آدرس عمومی سرویس را وارد کن."
    if parsed.username or parsed.password:
        return "در آدرس API نباید نام کاربری یا رمز باشد."
    return None


class AIError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def ai_headers(model) -> dict:
    headers = {
        "Authorization": f"Bearer {model['api_key']}",
        "Content-Type": "application/json",
    }
    if "openrouter" in model["base_url"]:
        headers["HTTP-Referer"] = "https://t.me"
        headers["X-Title"] = "LOGIX AI"
    return headers


def friendly_http_error(status: int, body: str) -> str:
    hints = {
        400: "درخواست برای این مدل معتبر نیست (شاید نام مدل یا فرمت فایل پشتیبانی نمی‌شود).",
        401: "کلید API اشتباه یا منقضی شده است.",
        403: "دسترسی با این کلید API مجاز نیست.",
        404: "مدل یا آدرس API پیدا نشد؛ نام مدل و Base URL را بررسی کن.",
        429: "محدودیت درخواست یا موجودی API تمام شده است؛ کمی بعد دوباره تلاش کن.",
    }
    # متن واقعی خطای سرویس را از JSON بیرون می‌کشیم تا پیام تمیز دیده شود
    message, code, link_url = "", "", ""
    try:
        error = (json.loads(body or "{}") or {}).get("error") or {}
        if isinstance(error, dict):
            message = str(error.get("message") or "")
            code = str(error.get("code") or "")
            link_url = str(error.get("link_url") or "")
        elif error:
            message = str(error)
    except (ValueError, AttributeError):
        pass
    if code == "link_required" or "linked GitHub or Telegram" in message:
        return (
            "خطای 403: حساب تو در این سایت هنوز کامل فعال نشده است.\n"
            "برای استفاده رایگان باید حساب GitHub یا تلگرامت را به حسابت در "
            "سایت وصل کنی:\n"
            f"{link_url or 'https://100milionseek.top/dashboard'}\n"
            "بعد از وصل‌کردن، برگرد و «تست دوباره» را بزن."
        )
    hint = hints.get(status, "خطای سمت سرویس مدل رخ داد.")
    detail = re.sub(r"\s+", " ", message).strip()[:300]
    if not detail and body and not body.strip().startswith("{"):
        detail = re.sub(r"\s+", " ", body).strip()[:300]
    return f"خطای {status}: {hint}" + (f"\nجزئیات سرویس: {detail}" if detail else "")


def _content_text(content) -> str:
    """متن پاسخ را از هر شکلی که سرویس بدهد بیرون می‌کشد."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, dict):
                parts.append(str(part.get("text") or part.get("content") or ""))
            elif isinstance(part, str):
                parts.append(part)
        return "".join(parts)
    return ""


def extract_answer(data) -> str:
    """پاسخ مدل را از ساختارهای مختلف سرویس‌ها می‌خواند."""
    if not isinstance(data, dict):
        return ""
    if data.get("error"):
        err = data["error"]
        message = err.get("message") if isinstance(err, dict) else str(err)
        raise AIError(f"خطای سرویس مدل: {message}")
    choices = data.get("choices") or []
    if choices and isinstance(choices[0], dict):
        choice = choices[0]
        message = choice.get("message") or choice.get("delta") or {}
        text = _content_text(message.get("content"))
        if not text.strip():
            text = _content_text(choice.get("text"))
        if not text.strip():
            # بعضی مدل‌های استدلالی پاسخ را در reasoning_content می‌گذارند
            text = _content_text(message.get("reasoning_content"))
        return text.strip()
    # بعضی سرویس‌ها مستقیم فیلدهای دیگری برمی‌گردانند
    for key in ("output_text", "text", "response", "content"):
        text = _content_text(data.get(key))
        if text.strip():
            return text.strip()
    return ""


def adapt_payload(payload: dict, body: str) -> bool:
    """اگر سرویس پارامتری را قبول نکرد، درخواست را با شکل سازگار دوباره می‌فرستد.

    خیلی از سایت‌ها مدل سالم دارند ولی مثلاً temperature یا stream_options
    یا max_tokens را قبول نمی‌کنند؛ به‌جای خطای الکی، همان پارامتر حذف یا
    تبدیل می‌شود و درخواست دوباره تلاش می‌شود.
    """
    text = (body or "").lower()
    changed = False
    # پارامتر ناشناخته/پشتیبانی‌نشده را از متن خطا پیدا و حذف کن
    for match in re.finditer(
        r"(?:unsupported|unknown|unrecognized|invalid)[^a-z0-9_]{0,20}"
        r"(?:parameter|field|argument)?[^a-z0-9_]{0,10}['\"]?([a-z_][a-z0-9_]*)",
        text,
    ):
        key = match.group(1)
        if key in payload and key not in ("model", "messages"):
            payload.pop(key, None)
            changed = True
    if "max_completion_tokens" in text and "max_tokens" in payload:
        payload["max_completion_tokens"] = payload.pop("max_tokens")
        changed = True
    for key in (
        "temperature",
        "stream_options",
        "top_p",
        "frequency_penalty",
        "presence_penalty",
    ):
        if key in text and key in payload:
            payload.pop(key, None)
            changed = True
    if "stream" in text and payload.get("stream"):
        payload.pop("stream", None)
        payload.pop("stream_options", None)
        changed = True
    # سقف توکن مدل کمتر از درخواست است؛ کوچک‌ترش کن و دوباره بفرست
    token_key = (
        "max_completion_tokens" if "max_completion_tokens" in payload else "max_tokens"
    )
    if token_key in payload and any(
        word in text
        for word in (
            "max_tokens",
            "max_completion_tokens",
            "too large",
            "maximum",
            "context length",
            "too long",
        )
    ):
        current = _safe_int(payload.get(token_key))
        smaller = 4096 if current > 4096 else 1024 if current > 1024 else 0
        if smaller and smaller < current:
            payload[token_key] = smaller
            changed = True
    # بعضی مدل‌ها نقش system یا عکس را قبول نمی‌کنند
    messages = payload.get("messages") or []
    if "system" in text and any(m.get("role") == "system" for m in messages):
        payload["messages"] = [
            {**m, "role": "user"} if m.get("role") == "system" else m for m in messages
        ]
        changed = True
    if any(word in text for word in ("image_url", "image", "vision", "multimodal")):
        new_messages = []
        stripped = False
        for m in messages:
            content = m.get("content")
            if isinstance(content, list):
                texts = [
                    part.get("text", "")
                    for part in content
                    if isinstance(part, dict) and part.get("type") == "text"
                ]
                new_messages.append(
                    {
                        **m,
                        "content": "\n".join(texts) + "\n(عکس برای این مدل ارسال نشد)",
                    }
                )
                stripped = True
            else:
                new_messages.append(m)
        if stripped:
            payload["messages"] = new_messages
            changed = True
    return changed


def _retry_wait(resp, attempt: int) -> float:
    try:
        wait = float(resp.headers.get("retry-after") or 0)
    except (TypeError, ValueError):
        wait = 0
    return min(max(wait, 2 * (attempt + 1)), 15)


_http_client: httpx.AsyncClient | None = None


def http_client() -> httpx.AsyncClient:
    """یک اتصال مشترک و ماندگار؛ هر درخواست از نو وصل نمی‌شود و سریع‌تر است."""
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(AI_TIMEOUT, connect=10),
            trust_env=False,
            follow_redirects=True,
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )
    return _http_client


async def call_ai(
    model,
    messages: list[dict],
    max_tokens: int | None = None,
    usage_out: dict | None = None,
) -> str:
    if not (model.get("api_key") or "").strip():
        raise AIError(
            "کلید API این مدل خوانده نمی‌شود؛ از پنل مدیریت ← لیست مدل‌ها ← "
            "ویرایش مدل، کلید API را دوباره وارد کن.",
            status=401,
        )
    base_url = normalize_base_url(model["base_url"])
    if error := validate_base_url(base_url):
        raise AIError(error, status=400)
    url = f"{base_url}/chat/completions"
    payload = {
        "model": model["model_id"],
        "messages": messages,
        "temperature": model_temperature(model),
        "max_tokens": model_max_tokens(model, max_tokens),
    }
    last_error: Exception | None = None
    for attempt in range(6):
        try:
            resp = await http_client().post(
                url, json=payload, headers=ai_headers(model)
            )
        except httpx.TimeoutException:
            if attempt == 0:
                continue
            raise AIError("پاسخ مدل خیلی طول کشید و زمان تمام شد؛ دوباره تلاش کن.")
        except httpx.InvalidURL:
            raise AIError(
                "آدرس API معتبر نیست؛ از پنل مدیریت آدرس مدل را بررسی کن.", status=400
            )
        except httpx.HTTPError as exc:
            last_error = exc
            if attempt < 2:
                await asyncio.sleep(1 * (attempt + 1))
                continue
            break
        if (resp.status_code in (408, 429) or resp.status_code >= 500) and attempt < 3:
            await asyncio.sleep(_retry_wait(resp, attempt))
            continue
        if (
            resp.status_code in (400, 404, 405, 409, 422, 501)
            and attempt < 5
            and adapt_payload(payload, resp.text)
        ):
            continue
        if resp.status_code != 200:
            raise AIError(
                friendly_http_error(resp.status_code, resp.text),
                status=resp.status_code,
            )
        try:
            data = resp.json()
        except ValueError:
            plain = resp.text.strip()
            if plain and not plain.lower().startswith(("<!doctype", "<html")):
                return plain
            raise AIError("پاسخ سرویس مدل خوانا نبود؛ دوباره تلاش کن.")
        answer = extract_answer(data)
        if not answer:
            raise AIError(
                "مدل پاسخ خالی برگرداند؛ دوباره تلاش کن یا مدل دیگری انتخاب کن."
            )
        if usage_out is not None:
            usage_out.update(parse_usage(data))
        return answer
    raise AIError(f"اتصال به سرویس مدل برقرار نشد: {last_error}")


def parse_sse_line(line: str) -> tuple[str, dict | None, bool]:
    """یک خط از پاسخ استریم را می‌خواند: (متن جدید، آمار مصرف، پایان؟)"""
    line = (line or "").strip()
    if not line.startswith("data:"):
        return "", None, False
    payload = line[5:].strip()
    if payload == "[DONE]":
        return "", None, True
    try:
        data = json.loads(payload)
    except ValueError:
        return "", None, False
    if not isinstance(data, dict):
        return "", None, False
    if data.get("error"):
        err = data["error"]
        message = err.get("message") if isinstance(err, dict) else str(err)
        raise AIError(f"خطای مدل هنگام پاسخ زنده: {message}")
    delta = ""
    choices = data.get("choices") or []
    if choices and isinstance(choices[0], dict):
        choice = choices[0]
        delta_obj = choice.get("delta") or choice.get("message") or {}
        delta = _content_text(delta_obj.get("content")) or _content_text(
            choice.get("text")
        )
    usage = parse_usage(data) if data.get("usage") else None
    return delta, usage, False


async def call_ai_stream(
    model,
    messages: list[dict],
    on_delta=None,
    usage_out: dict | None = None,
    max_tokens: int | None = None,
) -> str:
    """پاسخ زنده (استریم)؛ اگر سرویس پارامتری را قبول نکرد، سازگار و دوباره تلاش می‌شود."""
    if not (model.get("api_key") or "").strip():
        raise AIError(
            "کلید API این مدل خوانده نمی‌شود؛ از پنل مدیریت ← لیست مدل‌ها ← "
            "ویرایش مدل، کلید API را دوباره وارد کن.",
            status=401,
        )
    base_url = normalize_base_url(model["base_url"])
    if error := validate_base_url(base_url):
        raise AIError(error, status=400)
    url = f"{base_url}/chat/completions"
    payload = {
        "model": model["model_id"],
        "messages": messages,
        "temperature": model_temperature(model),
        "max_tokens": model_max_tokens(model, max_tokens),
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    headers = {**ai_headers(model), "Accept": "text/event-stream"}
    for attempt in range(4):
        chunks: list[str] = []
        try:
            async with http_client().stream(
                "POST", url, json=payload, headers=headers
            ) as resp:
                if resp.status_code != 200:
                    body = (await resp.aread()).decode("utf-8", "replace")
                    if (
                        resp.status_code in (408, 429) or resp.status_code >= 500
                    ) and attempt < 2:
                        await asyncio.sleep(_retry_wait(resp, attempt))
                        continue
                    if (
                        resp.status_code in (400, 404, 405, 409, 422, 501)
                        and attempt < 3
                    ) and adapt_payload(payload, body):
                        continue
                    raise AIError(
                        friendly_http_error(resp.status_code, body),
                        status=resp.status_code,
                    )
                if "application/json" in resp.headers.get("content-type", ""):
                    # بعضی سرویس‌ها استریم را نادیده می‌گیرند و پاسخ کامل می‌دهند
                    raw = (await resp.aread()).decode("utf-8", "replace")
                    try:
                        data = json.loads(raw)
                    except ValueError:
                        if raw.strip():
                            if on_delta:
                                on_delta(raw.strip())
                            return raw.strip()
                        raise AIError("مدل پاسخ خالی برگرداند.")
                    answer = extract_answer(data)
                    if usage_out is not None:
                        usage_out.update(parse_usage(data))
                    if not answer:
                        raise AIError("مدل پاسخ خالی برگرداند.")
                    if on_delta:
                        on_delta(answer)
                    return answer
                async for line in resp.aiter_lines():
                    delta, usage, done = parse_sse_line(line)
                    if usage and usage_out is not None:
                        usage_out.update(usage)
                    if delta:
                        chunks.append(delta)
                        if on_delta:
                            on_delta("".join(chunks))
                    if done:
                        break
        except httpx.TimeoutException:
            raise AIError("پاسخ مدل خیلی طول کشید و زمان تمام شد؛ دوباره تلاش کن.")
        except httpx.InvalidURL:
            raise AIError(
                "آدرس API معتبر نیست؛ از پنل مدیریت آدرس مدل را بررسی کن.", status=400
            )
        except httpx.HTTPError as exc:
            if attempt < 1 and not chunks:
                await asyncio.sleep(2)
                continue
            raise AIError(f"اتصال به سرویس مدل برقرار نشد: {exc}")
        answer = "".join(chunks).strip()
        if answer:
            return answer
        # استریم خالی بود؛ یک بار بدون stream_options دوباره تلاش کن
        if attempt == 0 and payload.pop("stream_options", None) is not None:
            continue
        raise AIError("مدل پاسخ خالی برگرداند؛ دوباره تلاش کن یا مدل دیگری انتخاب کن.")
    raise AIError("مدل پاسخ خالی برگرداند؛ دوباره تلاش کن یا مدل دیگری انتخاب کن.")


def stream_preview(partial: str) -> str:
    """پیش‌نمایش تمیز پاسخ زنده؛ کد نیمه‌کاره به صورت پیام کوتاه دیده می‌شود."""
    text = CODE_BLOCK_RE.sub("📄 کد در فایل زیر ارسال شد.", partial or "")
    if text.count("```") % 2 == 1:
        text = text[: text.rfind("```")].rstrip() + "\n💻 در حال نوشتن کد..."
    text = text.strip()
    if len(text) > 3000:
        text = "…" + text[-3000:]
    return "✍️✨ LOGIX AI در حال نوشتن پاسخ...\n━━━━━━━━━━━━━━\n" + (text or "...")


async def test_model_connection(model) -> tuple[bool, str]:
    """تست واقعی مدل با یک درخواست کوچک. خروجی: (موفق؟، پیام)"""
    started = time.time()
    usage: dict = {}
    try:
        answer = await call_ai(
            model,
            [{"role": "user", "content": "فقط بنویس: OK"}],
            max_tokens=1024,
            usage_out=usage,
        )
        elapsed = time.time() - started
        record_usage(model, "test", True, usage, int(elapsed * 1000))
        return (
            True,
            f"✅ مدل سالم است و پاسخ داد ({elapsed:.1f} ثانیه)\nپاسخ تست: {answer[:100]}",
        )
    except Exception as exc:  # noqa: BLE001
        record_usage(model, "test", False, usage, int((time.time() - started) * 1000))
        return False, f"❌ تست مدل ناموفق بود.\n{exc}"


async def transcribe_audio(model, filename: str, data: bytes) -> str | None:
    """تبدیل صدا به متن، اگر سرویس مدل فعال از Whisper پشتیبانی کند."""
    base = normalize_base_url(model["base_url"])
    if validate_base_url(base):
        return None
    if "groq" in base:
        whisper_model = "whisper-large-v3-turbo"
    elif "openai" in base:
        whisper_model = "whisper-1"
    else:
        return None
    try:
        async with httpx.AsyncClient(timeout=AI_TIMEOUT, trust_env=False) as client:
            resp = await client.post(
                f"{base}/audio/transcriptions",
                headers={"Authorization": f"Bearer {model['api_key']}"},
                data={"model": whisper_model},
                files={"file": (filename, data)},
            )
        if resp.status_code == 200:
            record_usage(model, "voice", True)
            return (resp.json().get("text") or "").strip() or None
    except (httpx.HTTPError, ValueError):
        pass
    return None


# ============================================================
# استخراج و تست خودکار کد
# ============================================================
CODE_BLOCK_RE = re.compile(r"```([\w#+.-]*)\s*\n(.*?)```", re.DOTALL)

LANG_FILES = {
    "python": "main.py",
    "py": "main.py",
    "javascript": "index.js",
    "js": "index.js",
    "typescript": "index.ts",
    "ts": "index.ts",
    "html": "index.html",
    "css": "style.css",
    "bash": "script.sh",
    "sh": "script.sh",
    "shell": "script.sh",
    "json": "data.json",
    "sql": "query.sql",
    "java": "Main.java",
    "c": "main.c",
    "cpp": "main.cpp",
    "c++": "main.cpp",
    "php": "index.php",
    "go": "main.go",
    "rust": "main.rs",
    "yaml": "config.yaml",
    "yml": "config.yaml",
    "xml": "data.xml",
    "markdown": "README.md",
    "md": "README.md",
}

# کدهایی که نباید روی هاست اجرا شوند (فقط سینتکسشان چک می‌شود)
NO_RUN_PATTERNS = [
    (r"\binput\s*\(", "از کاربر ورودی می‌گیرد"),
    (
        r"run_polling|start_polling|infinity_polling|run_forever|app\.run|uvicorn\.run",
        "ربات/سرور است و دائم اجرا می‌ماند",
    ),
    (r"while\s+True\s*:", "حلقه بی‌نهایت دارد"),
    (r"\b(requests|httpx|aiohttp|urllib|socket|websocket)\b", "به اینترنت وصل می‌شود"),
    (r"\b(telegram|aiogram|discord|telebot|pyrogram)\b", "کد ربات است"),
    (r"\b(os|sys|subprocess|shutil|pathlib)\b", "به فایل‌ها/سیستم دسترسی دارد"),
    (r"\b(open|eval|exec|__import__)\s*\(", "عملیات فایل یا اجرای پویا دارد"),
    (r"\b(flask|fastapi|django)\b", "وب‌سرور است"),
    (r"setInterval|createServer|\.listen\s*\(", "سرور/تایمر دائمی دارد"),
    (
        r"require\s*\(\s*['\"](fs|http|https|net|child_process)['\"]",
        "به فایل/شبکه دسترسی دارد",
    ),
]


def extract_code_blocks(text: str) -> list[tuple[str, str]]:
    blocks = []
    for lang, code in CODE_BLOCK_RE.findall(text or ""):
        code = code.strip("\n")
        if code.strip():
            blocks.append(((lang or "text").lower(), code))
    return blocks


FILENAME_RE = re.compile(
    r"([A-Za-z0-9_][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_][A-Za-z0-9_.-]*)*"
    r"\.(?:py|js|ts|html|css|json|txt|md|sh|yml|yaml|toml|ini|cfg|env|sql|"
    r"java|c|cpp|h|php|go|rs|xml|csv|gitignore))\b"
)
EXT_LANGS = {
    ".py": "python",
    ".js": "javascript",
    ".ts": "typescript",
    ".html": "html",
    ".css": "css",
    ".json": "json",
    ".md": "markdown",
    ".sh": "bash",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".sql": "sql",
    ".java": "java",
    ".c": "c",
    ".cpp": "cpp",
    ".php": "php",
    ".go": "go",
    ".rs": "rust",
    ".xml": "xml",
    ".txt": "text",
}


def sanitize_filename(name: str) -> str:
    parts = [
        part
        for part in name.replace("\\", "/").split("/")
        if part and part not in (".", "..")
    ]
    cleaned = "/".join(re.sub(r"[^A-Za-z0-9_.-]", "_", part) for part in parts)
    return cleaned[:100] or "code.txt"


def extract_named_blocks(text: str) -> list[dict]:
    """بلوک‌های کد همراه نام فایلی که مدل قبل از هر بلوک نوشته است."""
    blocks, last_end = [], 0
    for match in CODE_BLOCK_RE.finditer(text or ""):
        lang = (match.group(1) or "text").lower()
        code = match.group(2).strip("\n")
        before = (text or "")[last_end : match.start()][-250:]
        last_end = match.end()
        if not code.strip():
            continue
        names = FILENAME_RE.findall(before)
        filename = sanitize_filename(names[-1]) if names else None
        if filename and lang in ("text", ""):
            lang = EXT_LANGS.get(Path(filename).suffix.lower(), lang)
        blocks.append({"lang": lang, "code": code, "filename": filename})
    return blocks


def _limit_resources() -> None:  # فقط روی لینوکس (هاست) اجرا می‌شود
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
        resource.setrlimit(resource.RLIMIT_AS, (256 * 1024 * 1024, 256 * 1024 * 1024))
        resource.setrlimit(resource.RLIMIT_FSIZE, (1024 * 1024, 1024 * 1024))
        resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
    except (OSError, ValueError, ImportError):
        pass


def _run_sandboxed(cmd: list[str], code: str, suffix: str) -> tuple[bool, str]:
    """اجرای محدود و زمان‌دار کد در پوشه موقت، بدون متغیرهای محیطی ربات."""
    with tempfile.TemporaryDirectory(prefix="logix_test_") as tmp:
        script = Path(tmp) / f"test_code{suffix}"
        script.write_text(code, encoding="utf-8")
        env = {
            "PATH": os.getenv("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONNOUSERSITE": "1",
            "HOME": tmp,
            "TMPDIR": tmp,
        }
        proc = subprocess.Popen(
            cmd + [str(script)],
            cwd=tmp,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=os.name == "posix",
            preexec_fn=_limit_resources if os.name == "posix" else None,  # noqa: PLW1509
        )
        try:
            out, err = proc.communicate(timeout=CODE_TIMEOUT)
        except subprocess.TimeoutExpired:
            try:
                if os.name == "posix":
                    os.killpg(proc.pid, signal.SIGKILL)
                else:
                    proc.kill()
            except (ProcessLookupError, PermissionError):
                pass
            proc.wait()
            return False, (
                f"اجرا بیش از {CODE_TIMEOUT} ثانیه طول کشید و متوقف شد "
                "(احتمال حلقه بی‌نهایت)."
            )
        out, err = (out or "").strip(), (err or "").strip()
        if proc.returncode == 0:
            detail = f"\nخروجی برنامه:\n{out[:1500]}" if out else " (بدون خروجی)"
            return True, f"اجرا موفق بود.{detail}"
        return False, f"هنگام اجرا خطا داد:\n{(err or out)[-2000:]}"


def test_code(lang: str, code: str) -> dict:
    """
    تست یک بلوک کد.
    خروجی: {ok: bool, executed: bool, report: str}
    """
    lang = (lang or "text").lower()
    no_run_reason = next(
        (reason for pattern, reason in NO_RUN_PATTERNS if re.search(pattern, code)),
        None,
    )

    if lang in ("python", "py"):
        try:
            tree = ast.parse(code)
            compile(tree, "<code>", "exec")
        except SyntaxError as exc:
            return {
                "ok": False,
                "executed": False,
                "report": f"❌ خطای سینتکس پایتون در خط {exc.lineno}: {exc.msg}",
            }
        warnings = []
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in ("eval", "exec")
            ):
                warnings.append(
                    f"استفاده از {node.func.id}() در خط {node.lineno} خطرناک است"
                )
        warn_text = ("\n⚠️ " + "؛ ".join(warnings)) if warnings else ""
        if no_run_reason:
            return {
                "ok": True,
                "executed": False,
                "report": f"✅ سینتکس پایتون سالم است. اجرا نشد چون {no_run_reason}.{warn_text}",
            }
        ok, detail = _run_sandboxed([sys.executable, "-I"], code, ".py")
        icon = "✅" if ok else "❌"
        return {
            "ok": ok,
            "executed": True,
            "report": f"✅ سینتکس پایتون سالم است.\n{icon} {detail}{warn_text}",
        }

    if lang in ("javascript", "js"):
        node = shutil.which("node")
        if not node:
            return {
                "ok": True,
                "executed": False,
                "report": "ℹ️ روی این هاست Node.js نیست؛ کد جاوااسکریپت اجرا نشد.",
            }
        with tempfile.TemporaryDirectory(prefix="logix_test_") as tmp:
            script = Path(tmp) / "test_code.js"
            script.write_text(code, encoding="utf-8")
            check = subprocess.run(
                [node, "--check", str(script)],
                capture_output=True,
                check=False,
                text=True,
                timeout=CODE_TIMEOUT,
            )
        if check.returncode != 0:
            return {
                "ok": False,
                "executed": False,
                "report": f"❌ خطای سینتکس جاوااسکریپت:\n{check.stderr.strip()[-1500:]}",
            }
        if no_run_reason:
            return {
                "ok": True,
                "executed": False,
                "report": f"✅ سینتکس جاوااسکریپت سالم است. اجرا نشد چون {no_run_reason}.",
            }
        ok, detail = _run_sandboxed([node], code, ".js")
        icon = "✅" if ok else "❌"
        return {
            "ok": ok,
            "executed": True,
            "report": f"✅ سینتکس جاوااسکریپت سالم است.\n{icon} {detail}",
        }

    if lang in ("bash", "sh", "shell"):
        bash = shutil.which("bash")
        if not bash:
            return {"ok": True, "executed": False, "report": "ℹ️ اسکریپت شل تست نشد."}
        with tempfile.TemporaryDirectory(prefix="logix_test_") as tmp:
            script = Path(tmp) / "test_code.sh"
            script.write_text(code, encoding="utf-8")
            check = subprocess.run(
                [bash, "-n", str(script)],
                capture_output=True,
                check=False,
                text=True,
                timeout=CODE_TIMEOUT,
            )
        if check.returncode != 0:
            return {
                "ok": False,
                "executed": False,
                "report": f"❌ خطای سینتکس شل:\n{check.stderr.strip()[-1500:]}",
            }
        return {
            "ok": True,
            "executed": False,
            "report": "✅ سینتکس شل سالم است. برای امنیت روی هاست اجرا نشد.",
        }

    if lang == "json":
        try:
            json.loads(code)
            return {"ok": True, "executed": False, "report": "✅ JSON معتبر است."}
        except json.JSONDecodeError as exc:
            return {
                "ok": False,
                "executed": False,
                "report": f"❌ JSON نامعتبر است: {exc.msg} (خط {exc.lineno})",
            }

    if lang == "sql":
        try:
            conn = sqlite3.connect(":memory:")
            conn.executescript(code)
            conn.close()
            return {
                "ok": True,
                "executed": True,
                "report": "✅ SQL روی دیتابیس آزمایشی بدون خطا اجرا شد.",
            }
        except sqlite3.Error as exc:
            return {"ok": False, "executed": True, "report": f"❌ خطای SQL: {exc}"}

    return {
        "ok": True,
        "executed": False,
        "report": f"ℹ️ برای زبان {lang} تست خودکار روی این هاست ممکن نیست؛ کد بررسی ظاهری شد.",
    }


def test_all_blocks(blocks: list[tuple[str, str]]) -> tuple[bool, str]:
    if not blocks:
        return True, ""
    lines = ["🧪 گزارش تست خودکار کد:"]
    all_ok = True
    for i, (lang, code) in enumerate(blocks, 1):
        result = test_code(lang, code)
        all_ok = all_ok and result["ok"]
        filename = LANG_FILES.get(lang, "code.txt")
        lines.append(f"\n📄 فایل {i} ({filename}):\n{result['report']}")
    return all_ok, "\n".join(lines)


# ============================================================
# خواندن همه فرمت‌های فایل
# ============================================================
TEXT_EXTENSIONS = {
    ".py",
    ".js",
    ".ts",
    ".jsx",
    ".tsx",
    ".html",
    ".htm",
    ".css",
    ".scss",
    ".json",
    ".xml",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".cfg",
    ".env",
    ".txt",
    ".md",
    ".csv",
    ".tsv",
    ".log",
    ".sh",
    ".bat",
    ".ps1",
    ".java",
    ".c",
    ".h",
    ".cpp",
    ".hpp",
    ".cs",
    ".php",
    ".go",
    ".rs",
    ".rb",
    ".swift",
    ".kt",
    ".sql",
    ".vue",
    ".svelte",
    ".dockerfile",
    ".gitignore",
    ".properties",
    ".gradle",
    ".lua",
    ".pl",
    ".r",
}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}


def decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16", "cp1256", "latin-1"):
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", errors="replace")


def extract_pdf(data: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        return "[کتابخانه خواندن PDF نصب نیست]"
    reader = PdfReader(io.BytesIO(data))
    pages = []
    for i, page in enumerate(reader.pages[:30], 1):
        pages.append(f"--- صفحه {i} ---\n{page.extract_text() or ''}")
    return "\n".join(pages)


def extract_docx(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        xml_bytes = zf.read("word/document.xml")
    root = ElementTree.fromstring(xml_bytes)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    paragraphs = []
    for para in root.iter(f"{{{ns['w']}}}p"):
        text = "".join(node.text or "" for node in para.iter(f"{{{ns['w']}}}t"))
        if text.strip():
            paragraphs.append(text)
    return "\n".join(paragraphs)


def extract_xlsx(data: bytes) -> str:
    texts: list[str] = []
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = zf.namelist()
        if "xl/sharedStrings.xml" in names:
            root = ElementTree.fromstring(zf.read("xl/sharedStrings.xml"))
            for node in root.iter():
                if node.tag.endswith("}t") and node.text:
                    texts.append(node.text)
        for name in names:
            if re.match(r"xl/worksheets/sheet\d+\.xml", name):
                root = ElementTree.fromstring(zf.read(name))
                for node in root.iter():
                    if node.tag.endswith("}v") and node.text:
                        texts.append(node.text)
    return "\n".join(texts[:2000])


def extract_zip(data: bytes) -> str:
    parts: list[str] = []
    total = 0
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        parts.append(
            "فایل‌های داخل زیپ:\n"
            + "\n".join(f"- {i.filename} ({i.file_size} بایت)" for i in infos[:100])
        )
        if len(infos) > 500 or sum(i.file_size for i in infos) > 50 * 1024 * 1024:
            parts.append("\n[زیپ خیلی بزرگ است؛ فقط فهرست فایل‌ها خوانده شد]")
            return "\n".join(parts)
        for info in infos:
            ext = Path(info.filename).suffix.lower()
            if (
                ext in TEXT_EXTENSIONS
                and info.file_size <= 200_000
                and total < MAX_TEXT_CHARS
            ):
                try:
                    with zf.open(info) as member:
                        content = decode_text(member.read(200_001))
                except (OSError, RuntimeError, EOFError, zipfile.BadZipFile):
                    continue
                total += len(content)
                parts.append(f"\n===== {info.filename} =====\n{content}")
            if total >= MAX_TEXT_CHARS:
                parts.append("\n[بقیه فایل‌ها به دلیل حجم زیاد خوانده نشدند]")
                break
    return "\n".join(parts)


def extract_strings(data: bytes, limit: int = 300) -> str:
    found = re.findall(rb"[\x20-\x7e]{5,}", data[:2_000_000])
    strings = [s.decode("ascii", errors="ignore") for s in found[:limit]]
    return "\n".join(strings)


def extract_file_content(filename: str, data: bytes) -> tuple[str, str]:
    """
    خروجی: (نوع محتوا, متن استخراج‌شده)
    نوع: text | image | binary
    """
    ext = Path(filename or "").suffix.lower()
    mime = mimetypes.guess_type(filename or "")[0] or ""
    try:
        if ext in IMAGE_EXTENSIONS or mime.startswith("image/"):
            return "image", ""
        if ext == ".pdf":
            return "text", extract_pdf(data)
        if ext == ".docx":
            return "text", extract_docx(data)
        if ext == ".xlsx":
            return "text", extract_xlsx(data)
        if ext in (".zip", ".jar", ".apk"):
            return "text", extract_zip(data)
        if ext in TEXT_EXTENSIONS or mime.startswith("text/") or not ext:
            text = decode_text(data)
            printable = sum(ch.isprintable() or ch in "\n\r\t" for ch in text[:5000])
            if text and printable / max(len(text[:5000]), 1) > 0.85:
                return "text", text
            return "binary", extract_strings(data)
        return "binary", extract_strings(data)
    except Exception as exc:  # noqa: BLE001 - هر فایلی باید یک خروجی بدهد
        logger.warning("File extract failed for %s: %s", filename, exc)
        return "binary", extract_strings(data)


def guess_code_lang(filename: str) -> str | None:
    ext = Path(filename or "").suffix.lower()
    return {
        ".py": "python",
        ".js": "javascript",
        ".ts": "typescript",
        ".sh": "bash",
        ".json": "json",
        ".sql": "sql",
        ".html": "html",
        ".css": "css",
        ".php": "php",
        ".java": "java",
        ".c": "c",
        ".cpp": "cpp",
        ".go": "go",
        ".rs": "rust",
    }.get(ext)


def human_size(size: int) -> str:
    for unit in ("بایت", "کیلوبایت", "مگابایت"):
        if size < 1024 or unit == "مگابایت":
            return f"{size:.0f} {unit}" if unit == "بایت" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size} بایت"


# ============================================================
# انیمیشن فکر کردن + دکمه لغو + ارسال پاسخ
# ============================================================
def fa_digits(value) -> str:
    return str(value).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


THINKING_SPINNER = ["◐", "◓", "◑", "◒"]


def thinking_frame(frame: int, phase: str, elapsed: int) -> str:
    """انیمیشن فکر کردن شیک و متوسط: چرخان، نوار پیشرفت و مرحله."""
    spinner = THINKING_SPINNER[frame % len(THINKING_SPINNER)]
    filled = min(10, 1 + elapsed // 3) if elapsed else 1
    if elapsed >= 30:
        filled = 1 + (frame % 10)
    bar = "▰" * filled + "▱" * (10 - filled)
    dots = "." * (1 + frame % 3)
    return (
        f"🤖 LOGIX AI\n"
        f"{spinner} در حال فکر کردن{dots}\n"
        f"{bar}\n"
        f"{phase} · {fa_digits(elapsed)} ثانیه"
    )


async def animate_thinking(message, state: dict) -> None:
    """پیام وضعیت را با متن انیمیشنی، مرحله فعلی و زمان سپری‌شده به‌روز می‌کند."""
    frame = 0
    last_text = ""
    while not state.get("done"):
        elapsed = int(time.time() - state["started"])
        if state.get("streaming") and state.get("stream_text"):
            text = stream_preview(state["stream_text"])
        else:
            text = thinking_frame(frame, state.get("phase", "تحلیل درخواست"), elapsed)
        if text != last_text:
            try:
                await message.edit_text(text, reply_markup=cancel_kb())
                last_text = text
            except RetryAfter as exc:
                await asyncio.sleep(min(exc.retry_after, 5))
            except (BadRequest, TimedOut, NetworkError):
                pass
        frame += 1
        await asyncio.sleep(1.0)


def split_text(text: str, limit: int = 3500) -> list[str]:
    chunks, current = [], ""
    for paragraph in text.split("\n"):
        line = paragraph + "\n"
        while len(line) > limit:
            chunks.append(line[:limit])
            line = line[limit:]
        if len(current) + len(line) > limit:
            chunks.append(current.rstrip("\n"))
            current = line
        else:
            current += line
    if current.strip():
        chunks.append(current.rstrip("\n"))
    return chunks or [""]


def code_files(blocks: list) -> list[dict]:
    files, used = [], set()
    for block in blocks:
        if isinstance(block, dict):
            lang, code = block.get("lang", "text"), block.get("code", "")
            filename = block.get("filename") or LANG_FILES.get(lang, "code.txt")
        else:
            lang, code = block
            filename = LANG_FILES.get(lang, "code.txt")
        filename = sanitize_filename(filename)
        base, counter = filename, 2
        while filename in used:
            stem, dot, ext = base.rpartition(".")
            filename = f"{stem}_{counter}{dot}{ext}" if dot else f"{base}_{counter}"
            counter += 1
        used.add(filename)
        files.append({"filename": filename, "lang": lang, "code": code})
    return files


# نگاشت ایمپورت پایتون به نام پکیج در requirements.txt
PY_PACKAGES = {
    "telegram": "python-telegram-bot",
    "aiogram": "aiogram",
    "telebot": "pyTelegramBotAPI",
    "pyrogram": "pyrogram",
    "discord": "discord.py",
    "flask": "flask",
    "fastapi": "fastapi",
    "uvicorn": "uvicorn",
    "requests": "requests",
    "httpx": "httpx",
    "aiohttp": "aiohttp",
    "openai": "openai",
    "dotenv": "python-dotenv",
    "PIL": "Pillow",
    "cv2": "opencv-python",
    "numpy": "numpy",
    "pandas": "pandas",
    "sqlalchemy": "SQLAlchemy",
    "pydantic": "pydantic",
    "bs4": "beautifulsoup4",
    "selenium": "selenium",
    "playwright": "playwright",
    "redis": "redis",
    "pymongo": "pymongo",
    "schedule": "schedule",
    "apscheduler": "APScheduler",
    "psycopg2": "psycopg2-binary",
    "mysql": "mysql-connector-python",
    "cryptography": "cryptography",
    "jwt": "PyJWT",
    "yaml": "PyYAML",
    "lxml": "lxml",
    "matplotlib": "matplotlib",
    "sklearn": "scikit-learn",
    "torch": "torch",
    "tensorflow": "tensorflow",
    "groq": "groq",
    "anthropic": "anthropic",
    "google": "google-generativeai",
    "gspread": "gspread",
    "openpyxl": "openpyxl",
    "docx": "python-docx",
    "fitz": "PyMuPDF",
    "PyPDF2": "PyPDF2",
    "pypdf": "pypdf",
    "qrcode": "qrcode[pil]",
    "stripe": "stripe",
    "tweepy": "tweepy",
    "instaloader": "instaloader",
    "yt_dlp": "yt-dlp",
}
PY_STDLIB = {
    "os",
    "sys",
    "re",
    "json",
    "time",
    "datetime",
    "pathlib",
    "asyncio",
    "sqlite3",
    "io",
    "math",
    "random",
    "logging",
    "typing",
    "collections",
    "itertools",
    "functools",
    "hashlib",
    "base64",
    "urllib",
    "http",
    "socket",
    "threading",
    "subprocess",
    "shutil",
    "tempfile",
    "zipfile",
    "csv",
    "xml",
    "html",
    "string",
    "textwrap",
    "dataclasses",
    "enum",
    "abc",
    "contextlib",
    "traceback",
    "uuid",
    "secrets",
    "statistics",
    "decimal",
    "fractions",
    "operator",
    "heapq",
    "bisect",
    "array",
    "struct",
    "codecs",
    "locale",
    "calendar",
    "zoneinfo",
    "argparse",
    "configparser",
    "glob",
    "fnmatch",
    "inspect",
    "ast",
    "dis",
    "pprint",
    "weakref",
    "gc",
    "platform",
    "signal",
    "atexit",
    "warnings",
    "copy",
    "queue",
    "multiprocessing",
    "concurrent",
    "email",
    "mimetypes",
    "webbrowser",
    "getpass",
    "pdb",
    "unittest",
    "doctest",
    "tkinter",
}


def detect_requirements(files: list[dict]) -> list[str]:
    packages = []
    local_modules = {Path(item["filename"]).stem for item in files}
    for item in files:
        if not item["filename"].endswith(".py"):
            continue
        for module in re.findall(
            r"^\s*(?:from|import)\s+([A-Za-z_][A-Za-z0-9_]*)",
            item["code"],
            re.MULTILINE,
        ):
            if module in PY_STDLIB or module in local_modules:
                continue
            package = PY_PACKAGES.get(module, module)
            if package not in packages:
                packages.append(package)
    return packages


def ensure_project_files(files: list[dict], title: str) -> list[dict]:
    """پروژه را کامل می‌کند: requirements.txt و README.md خودکار برای پایتون."""
    if not files:
        return files
    files = [dict(item) for item in files]
    names = {item["filename"] for item in files}
    python_files = [item for item in files if item["filename"].endswith(".py")]
    if python_files:
        packages = detect_requirements(files)
        existing = next(
            (item for item in files if item["filename"] == "requirements.txt"), None
        )
        if existing:
            listed = {
                line.strip()
                .split("=")[0]
                .split(">")[0]
                .split("<")[0]
                .split("[")[0]
                .strip()
                .lower()
                for line in existing["code"].splitlines()
                if line.strip() and not line.strip().startswith("#")
            }
            missing = [
                pkg for pkg in packages if pkg.split("[")[0].lower() not in listed
            ]
            if missing:
                existing["code"] = (
                    existing["code"].rstrip() + "\n" + "\n".join(missing) + "\n"
                )
        else:
            content = (
                ("\n".join(packages) + "\n")
                if packages
                else "# این پروژه وابستگی خارجی ندارد\n"
            )
            files.append(
                {"filename": "requirements.txt", "lang": "text", "code": content}
            )
            names.add("requirements.txt")
    if len(files) >= 2 and "README.md" not in names:
        file_lines = "\n".join(f"- `{item['filename']}`" for item in files)
        main_file = next(
            (item["filename"] for item in files if item["filename"].endswith(".py")),
            files[0]["filename"],
        )
        install_line = (
            "pip install -r requirements.txt\n" if "requirements.txt" in names else ""
        )
        readme = (
            f"# {title}\n\n"
            "این پروژه با LOGIX AI ساخته شده است.\n\n"
            f"## فایل‌ها\n{file_lines}\n\n"
            f"## اجرا\n```bash\n{install_line}python {main_file}\n```\n"
        )
        files.append({"filename": "README.md", "lang": "markdown", "code": readme})
    return files


def format_answer(text: str) -> str:
    """مارک‌داون خام مدل را به متن زیبا و مرتب تلگرامی تبدیل می‌کند."""
    parts = re.split(r"(```.*?```)", text, flags=re.DOTALL)
    cleaned = []
    for part in parts:
        if part.startswith("```"):
            cleaned.append(part)
            continue
        part = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r"🌐 \1 (\2)", part)
        part = re.sub(r"\*\*([^*]+)\*\*", r"\1", part)
        part = re.sub(r"(?<!\*)\*([^\n*]+)\*(?!\*)", r"\1", part)
        part = re.sub(r"^#{1,6}\s+", "🔹 ", part, flags=re.MULTILINE)
        part = re.sub(r"^\s*[-*]\s+", "• ", part, flags=re.MULTILINE)
        part = re.sub(r"\n{3,}", "\n\n", part)
        cleaned.append(part)
    return "".join(cleaned).strip()


async def deliver_answer(
    chat,
    answer: str,
    test_report: str,
    project_id: int | None = None,
    files: list[dict] | None = None,
    notice: str = "",
) -> None:
    """توضیحات متنی و کدها به صورت فایل ارسال می‌شوند."""
    if files is None:
        files = code_files(extract_named_blocks(answer))
    explanation = CODE_BLOCK_RE.sub(
        "📄 کد در فایل زیر ارسال شد.", format_answer(answer)
    ).strip()
    explanation = re.sub(r"\n{3,}", "\n\n", explanation)
    if notice:
        explanation = notice + ("\n\n" + explanation if explanation else "")

    chunks = split_text(explanation) if explanation else []
    for chunk in chunks:
        await chat.send_message(chunk)

    for item in files:
        await chat.send_document(
            document=io.BytesIO(item["code"].encode("utf-8")),
            filename=item["filename"],
            caption=f"💻 {item['filename']} | زبان: {item['lang']}",
        )

    if test_report:
        for chunk in split_text(test_report):
            await chat.send_message(chunk)

    if get_setting("voice_reply") == "on" and explanation:
        try:
            voice = await text_to_voice(explanation)
            await chat.send_voice(io.BytesIO(voice))
        except Exception:
            logger.exception("Voice reply failed")

    if not chunks and not files and not test_report:
        await chat.send_message(answer[:3500])


async def process_ai_request(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    user_prompt: str,
    mode: str,
    image_data_uri: str | None = None,
    pre_test_report: str = "",
    project_title: str | None = None,
    history_prompt: str | None = None,
    parent_project_id: int | None = None,
) -> None:
    """خط لوله اصلی: فکر کردن ← پاسخ مدل ← تست کد ← رفع خودکار باگ ← ارسال"""
    chat = update.effective_chat
    user_id = update.effective_user.id

    model = active_model()
    if model is None:
        text = (
            "⚠️ هنوز هیچ مدلی به ربات اضافه نشده است.\n\n"
            "از پنل مدیریت، مدل خودت را با کلید API اضافه کن تا LOGIX AI شروع به کار کند."
        )
        if pre_test_report:
            text = pre_test_report + "\n\n" + text
        await chat.send_message(
            text,
            reply_markup=InlineKeyboardMarkup(
                [
                    [btn("👑 رفتن به پنل مدیریت", "admin", "success")],
                    [btn("🏠 منوی اصلی", "menu", "primary")],
                ]
            ),
        )
        return

    if (
        context.user_data.get("active_task")
        and not context.user_data["active_task"].done()
    ):
        await chat.send_message(
            "⏳ یک درخواست در حال انجام است؛ صبر کن یا آن را لغو کن.",
            reply_markup=cancel_kb(),
        )
        return

    status = await chat.send_message(
        thinking_frame(0, "تحلیل درخواست", 0),
        reply_markup=cancel_kb(),
    )
    state = {"started": time.time(), "phase": "تحلیل درخواست", "done": False}
    animator = asyncio.create_task(animate_thinking(status, state))

    async def work() -> str:
        history = load_history(user_id)
        system = (
            SYSTEM_PROMPT
            + f"\nحالت فعلی: {MODE_TITLES.get(mode, mode)}\n"
            + MODE_INSTRUCTIONS.get(mode, "")
        )
        profile = get_setting("user_profile")
        if profile:
            system += f"\n\nشناخت تو از کاربر (سبک و سلیقه‌اش را رعایت کن):\n{profile}"
        summary = get_setting("chat_summary")
        if summary:
            system += f"\n\nخلاصه گفتگوهای قبلی:\n{summary}"
        memories = list_memories()
        if memories:
            system += "\n\nحافظه بلندمدت کاربر (همیشه رعایت کن):\n" + "\n".join(
                f"- {m['text']}" for m in memories
            )
        if pre_test_report:
            system += f"\n\nنتیجه تست خودکار کد کاربر:\n{pre_test_report}"
        if image_data_uri:
            user_content = [
                {"type": "text", "text": user_prompt},
                {"type": "image_url", "image_url": {"url": image_data_uri}},
            ]
        else:
            user_content = user_prompt
        messages = (
            [{"role": "system", "content": system}]
            + history
            + [{"role": "user", "content": user_content}]
        )

        def on_delta(text: str) -> None:
            state["stream_text"] = text
            state["streaming"] = True

        async def ask(msgs: list[dict], kind: str) -> str:
            """پاسخ زنده با مدل فعال؛ اگر خطا داد، خودکار مدل بعدی امتحان می‌شود."""
            errors: list[tuple[str, str]] = []
            for candidate in model_order():
                usage: dict = {}
                started = time.time()
                state["stream_text"] = ""
                state["streaming"] = False
                state["phase"] = f"نوشتن پاسخ با مدل {candidate['name']}"
                try:
                    try:
                        result = await call_ai_stream(
                            candidate, msgs, on_delta=on_delta, usage_out=usage
                        )
                    except AIError as stream_exc:
                        # اگر سرویس استریم را پشتیبانی نکند، همان مدل معمولی جواب می‌دهد
                        if stream_exc.status in (
                            400,
                            404,
                            405,
                            409,
                            422,
                            501,
                        ) and not state.get("stream_text"):
                            result = await call_ai(candidate, msgs, usage_out=usage)
                        else:
                            raise
                except AIError as exc:
                    record_usage(
                        candidate,
                        kind,
                        False,
                        usage,
                        int((time.time() - started) * 1000),
                    )
                    if not errors:
                        state["first_error_status"] = exc.status
                    errors.append((candidate["name"], str(exc)))
                    state["streaming"] = False
                    state["stream_text"] = ""
                    continue
                record_usage(
                    candidate, kind, True, usage, int((time.time() - started) * 1000)
                )
                state["streaming"] = False
                state["stream_text"] = ""
                state["used_model"] = candidate
                if errors:
                    # فقط خطای دائمی (کلید/مدل اشتباه) مدل فعال را عوض می‌کند؛
                    # خطای موقت مثل محدودیت لحظه‌ای مدل فعال را نگه می‌دارد.
                    if state.get("first_error_status") in (400, 401, 403, 404):
                        activate_model(candidate["id"])
                        state["notice"] = (
                            f"🔄 مدل «{errors[0][0]}» خطا داد؛ پاسخ با مدل "
                            f"«{candidate['name']}» گرفته شد و همین مدل فعال شد."
                        )
                    else:
                        state["notice"] = (
                            f"🔄 مدل «{errors[0][0]}» موقتاً خطا داد؛ پاسخ با مدل "
                            f"«{candidate['name']}» گرفته شد."
                        )
                return result
            detail = "\n".join(f"• {name}: {err}" for name, err in errors)
            raise AIError(f"همه مدل‌ها خطا دادند:\n{detail}")

        cacheable = (
            mode == "chat"
            and not image_data_uri
            and not pre_test_report
            and len(user_prompt) < 500
        )
        key = cache_key(mode, user_prompt) if cacheable else ""
        answer = cache_get(key) if key else ""
        if answer:
            state["phase"] = "⚡ پاسخ آماده از حافظه سریع"
        else:
            answer = await ask(messages, "chat")

        # تست خودکار کد و رفع خودکار باگ (حداکثر ۲ بار)
        for attempt in range(3):
            blocks = extract_code_blocks(answer)
            if not blocks:
                break
            state["phase"] = "🧪 تست خودکار کد نوشته‌شده"
            ok, report = await asyncio.to_thread(test_all_blocks, blocks)
            if ok or attempt == 2:
                state["test_report"] = report
                break
            state["phase"] = f"🔧 باگ پیدا شد؛ در حال اصلاح (تلاش {attempt + 1})"
            fix_messages = messages + [
                {"role": "assistant", "content": answer},
                {
                    "role": "user",
                    "content": "کدی که نوشتی در تست خودکار خطا داد:\n"
                    f"{report}\n\n"
                    "باگ را اصلاح کن و پاسخ کامل را دوباره بده؛ "
                    "کد اصلاح‌شده حتماً داخل بلوک کد با نام زبان باشد.",
                },
            ]
            answer = await ask(fix_messages, "fix")
        return answer

    task = asyncio.create_task(work())
    context.user_data["active_task"] = task
    try:
        await chat.send_action(ChatAction.TYPING)
        answer = await task
    except asyncio.CancelledError:
        state["done"] = True
        animator.cancel()
        await asyncio.gather(animator, return_exceptions=True)
        try:
            await status.edit_text("❌ درخواست لغو شد.", reply_markup=back_kb())
        except TelegramError:
            pass
        return
    except Exception as exc:
        if not isinstance(exc, AIError):
            logger.exception("AI request failed")
            exc = AIError("یک خطای پیش‌بینی‌نشده رخ داد؛ دوباره تلاش کن.")
        state["done"] = True
        animator.cancel()
        await asyncio.gather(animator, return_exceptions=True)
        try:
            await status.edit_text(
                f"❌ {str(exc)[:3000]}",
                reply_markup=InlineKeyboardMarkup(
                    [
                        [btn("🤖 بررسی مدل‌ها", "models", "primary")],
                        [btn("🏠 منوی اصلی", "menu", "success")],
                    ]
                ),
            )
        except TelegramError:
            pass
        return
    finally:
        if context.user_data.get("active_task") is task:
            context.user_data.pop("active_task", None)

    state["done"] = True
    animator.cancel()
    await asyncio.gather(animator, return_exceptions=True)
    try:
        await status.delete()
    except TelegramError:
        pass

    bump_stat("total_requests")
    save_history(user_id, "user", history_prompt or user_prompt)
    save_history(user_id, "assistant", answer)
    context.user_data["last_answer"] = answer
    context.user_data["last_mode"] = mode
    title = project_title or make_project_title(history_prompt or user_prompt, mode)
    context.user_data["last_title"] = title
    used_model = state.get("used_model") or model
    files = code_files(extract_named_blocks(answer))
    if files and (mode in ("write", "debug", "file") or len(files) >= 2):
        files = ensure_project_files(files, title)
    project_id = save_project(
        title,
        mode,
        history_prompt or user_prompt,
        answer,
        files,
        state.get("test_report", ""),
        used_model["name"],
        parent_id=parent_project_id,
    )
    if mode == "chat" and len(history_prompt or user_prompt) < 500:
        cache_put(cache_key(mode, history_prompt or user_prompt), answer)
    asyncio.create_task(summarize_history(user_id))
    await deliver_answer(
        chat,
        answer,
        state.get("test_report", ""),
        project_id,
        files=files,
        notice=state.get("notice", ""),
    )


# ============================================================
# منوها و پنل مدیریت
# ============================================================
async def show_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.pop("flow", None)
    if update.callback_query:
        await update.callback_query.edit_message_text(
            welcome_text(), reply_markup=main_menu_kb()
        )
    else:
        await update.effective_message.reply_text(
            welcome_text(), reply_markup=main_menu_kb()
        )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update):
        return await deny(update)
    await show_menu(update, context)


def admin_text() -> str:
    models = list_models()
    model = active_model()
    uptime_min = int((time.time() - START_TIME) // 60)
    db_size = (
        human_size(Path(DB_PATH).stat().st_size) if Path(DB_PATH).exists() else "—"
    )
    broken = [m for m in models if not m.get("api_key")]
    warning = (
        f"⚠️ کلید API تعداد {len(broken)} مدل خوانده نمی‌شود؛ "
        "از لیست مدل‌ها، ویرایش مدل، کلیدشان را دوباره وارد کن.\n\n"
        if broken
        else ""
    )
    today = usage_summary()["today"]
    return (
        "👑 پنل مدیریت LOGIX AI\n"
        "━━━━━━━━━━━━━━\n"
        + warning
        + f"🤖 مدل فعال: {model['name'] if model else '—'}\n"
        f"📦 مدل‌ها: {fa_digits(len(models))}  |  "
        f"📁 پروژه‌ها: {fa_digits(len(list_projects(1000)))}\n"
        f"📅 امروز: {fa_digits(today['req'])} درخواست  |  "
        f"🔢 {fmt_number(today['tokens'])} توکن\n"
        f"💾 دیتابیس: {db_size}  |  آخرین بکاپ: {get_setting('last_backup') or '—'}\n"
        f"⏱ روشن از {fa_digits(uptime_min)} دقیقه پیش\n\n"
        "👇 انتخاب کن"
    )


def admin_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                btn("➕ افزودن مدل جدید", "model:add", "success"),
                btn("🤖 مدل‌های من", "models", "primary"),
            ],
            [
                btn("🧪 تست مدل فعال", "model:test_active", "primary"),
                btn("🗑 حذف مدل", "model:delete_list", "danger"),
            ],
            [
                btn("📊 آمار مصرف", "stats", "success"),
                btn("📁 پروژه‌های من", "projects", "primary"),
            ],
            [
                btn(
                    "🔔 نگهبان مدل‌ها: "
                    + ("روشن ✅" if get_setting("watchdog") != "off" else "خاموش ⛔"),
                    "watchdog:toggle",
                    "success",
                ),
                btn("🎨 مدل ساخت عکس", "imagegen:model", "primary"),
            ],
            [
                btn("💾 گرفتن بکاپ", "backup", "success"),
                btn("📥 افزودن بکاپ", "backup:restore_start", "primary"),
            ],
            [
                btn("🩺 سلامت ربات", "health", "primary"),
                btn(
                    "💾 بکاپ خودکار: "
                    + ("روشن ✅" if get_setting("auto_backup") == "on" else "خاموش"),
                    "autobackup:toggle",
                    "success",
                ),
            ],
            [
                btn("📈 داشبورد مصرف", "dashboard", "success"),
                btn("🧹 پاک‌سازی کش", "cache:clear", "danger"),
            ],
            [btn("🏠 منوی اصلی", "menu", "primary")],
        ]
    )


def dashboard_text() -> str:
    """داشبورد حرفه‌ای مصرف ۷ روز اخیر با نمودار متنی."""
    with db() as conn:
        rows = conn.execute(
            "SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS req, "
            "COALESCE(SUM(total_tokens), 0) AS tokens, "
            "COALESCE(SUM(success), 0) AS ok "
            "FROM usage_log GROUP BY day ORDER BY day DESC LIMIT 7"
        ).fetchall()
    lines = ["📈 داشبورد مصرف LOGIX AI", "━━━━━━━━━━━━━━", "📅 ۷ روز اخیر"]
    if not rows:
        lines.append("هنوز درخواستی ثبت نشده است.")
    else:
        max_req = max(row["req"] for row in rows) or 1
        for row in reversed(rows):
            bar = "▰" * max(1, round(row["req"] / max_req * 10))
            bar += "▱" * (10 - len(bar))
            lines.append(
                f"{row['day']}  {bar}  {fa_digits(row['req'])} درخواست"
                f"  |  🔢 {fmt_number(row['tokens'])}"
            )
    summary = usage_summary()
    total = summary["total"]
    rate = round(total["ok"] / total["req"] * 100) if total["req"] else 0
    lines += [
        "",
        "🏆 بهترین مدل‌ها",
        "━━━━━━━━━━━━━━",
    ]
    medals = ["🥇", "🥈", "🥉"]
    for i, row in enumerate(summary["per_model"][:3]):
        lines.append(
            f"{medals[i]} {row['model_name']} — {fa_digits(row['req'])} درخواست"
        )
    lines += [
        "",
        f"🎯 نرخ موفقیت کلی: {fa_digits(rate)}٪",
        f"💬 مجموع درخواست‌ها: {fmt_number(total['req'])}",
        f"🔢 مجموع توکن‌ها: {fmt_number(total['tokens'])}",
    ]
    return "\n".join(lines)


def models_kb(action: str = "view") -> InlineKeyboardMarkup:
    rows = []
    for model in list_models():
        mark = "✅ " if model["is_active"] else "▫️ "
        style = "success" if model["is_active"] else "primary"
        if action == "delete":
            rows.append(
                [btn(f"🗑 {model['name']}", f"model:delete:{model['id']}", "danger")]
            )
        else:
            rows.append(
                [
                    btn(
                        f"{mark}{model['name']} | {model['model_id']}",
                        f"model:view:{model['id']}",
                        style,
                    )
                ]
            )
    rows.append([btn("➕ افزودن مدل جدید", "model:add", "success")])
    rows.append(
        [
            btn("👑 پنل مدیریت", "admin", "primary"),
            btn("🏠 منوی اصلی", "menu", "primary"),
        ]
    )
    return InlineKeyboardMarkup(rows)


def model_detail_text(model) -> str:
    usage = model_usage(model)
    usage_line = (
        f"📊 مصرف: {fmt_number(usage['req'])} درخواست،"
        f" {fmt_number(usage['tokens'])} توکن\n"
    )
    return (
        f"🤖 {model['name']}\n"
        "━━━━━━━━━━━━━━\n"
        f"🏢 سرویس: {model['provider']}\n"
        f"🧩 نام مدل: {model['model_id']}\n"
        f"🌐 آدرس API:\n{model['base_url']}\n"
        f"🔑 کلید API: {mask_key(model['api_key']) if model.get('api_key') else '⚠️ خوانده نمی‌شود؛ از ویرایش مدل دوباره واردش کن'}\n"
        f"🌡️ دمای پاسخ: {model_temperature(model):g} | "
        f"🔢 حداکثر توکن پاسخ: {model_max_tokens(model)}\n"
        f"🎨 ساخت عکس: {'✅ بله، این مدل عکس می‌سازد' if is_image_model_entry({'id': model['model_id']}) else '▫️ نه، مدل متنی است'}\n"
        f"📅 تاریخ افزودن: {model['created_at']}\n"
        + usage_line
        + f"وضعیت: {'✅ مدل فعال' if model['is_active'] else '▫️ غیرفعال'}"
    )


def model_detail_kb(model_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                btn("✏️ ویرایش مدل", f"model:edit:{model_id}", "success"),
                btn("🧪 تست این مدل", f"model:test:{model_id}", "primary"),
            ],
            [btn("✅ فعال‌کردن این مدل", f"model:activate:{model_id}", "success")],
            [
                btn("🗑 حذف مدل", f"model:delete:{model_id}", "danger"),
                btn("📋 همه مدل‌ها", "models", "primary"),
            ],
            [btn("🏠 منوی اصلی", "menu", "primary")],
        ]
    )


EDIT_FIELD_INFO = {
    "name": ("🏷️ اسم نمایشی مدل", "اسم جدید مدل را بنویس و بفرست.\nمثال: مدل اصلی من"),
    "model_id": (
        "🧩 نام دقیق مدل",
        (
            "نام دقیق مدل را همان‌طور که سایت داده بفرست (بدون فاصله).\n"
            "مثال: gpt-4o-mini یا deepseek-v4.1-flash-free"
        ),
    ),
    "provider": ("🏢 سرویس‌دهنده", ""),
    "base_url": (
        "🌐 آدرس API",
        "آدرس جدید API را بفرست (Base URL).\nمثال: https://api.example.com/v1",
    ),
    "api_key": (
        "🔑 کلید API",
        (
            "کلید API جدید را بفرست.\n"
            "🔒 پیام حاوی کلید بلافاصله از چت پاک می‌شود و کلید رمزنگاری‌شده ذخیره می‌شود."
        ),
    ),
    "temperature": (
        "🌡️ دمای پاسخ",
        (
            "دمای پاسخ را با عددی بین ۰ تا ۲ بفرست.\n"
            "۰ یعنی دقیق و ثابت، ۰٫۳ یعنی متعادل (پیشنهادی برای کد)، "
            "۱ به بالا یعنی خلاقانه‌تر و نامنظم‌تر."
        ),
    ),
    "max_tokens": (
        "🔢 حداکثر توکن پاسخ",
        (
            "حداکثر توکن پاسخ را با عددی بین ۲۵۶ تا ۶۵۵۳۶ بفرست.\n"
            "عدد بزرگ‌تر یعنی پاسخ‌های طولانی‌تر؛ ۸۱۹۲ برای کدنویسی مناسب است."
        ),
    ),
}


def edit_model_text(model) -> str:
    return (
        f"✏️ ویرایش مدل «{model['name']}»\n"
        "━━━━━━━━━━━━━━\n"
        f"🏷️ اسم نمایشی: {model['name']}\n"
        f"🧩 نام دقیق مدل: {model['model_id']}\n"
        f"🏢 سرویس‌دهنده: {model['provider']}\n"
        f"🌐 آدرس API:\n{model['base_url']}\n"
        f"🔑 کلید API: {mask_key(model['api_key'])}\n"
        f"🌡️ دمای پاسخ: {model_temperature(model):g}\n"
        f"🔢 حداکثر توکن پاسخ: {model_max_tokens(model)}\n\n"
        "کدام بخش را می‌خواهی تغییر بدهی؟ 👇"
    )


def edit_model_kb(model_id: int) -> InlineKeyboardMarkup:
    rows = []
    fields = list(EDIT_FIELD_INFO.items())
    for index in range(0, len(fields), 2):
        rows.append(
            [
                btn(label, f"model:editfield:{model_id}:{field}", "primary")
                for field, (label, _prompt) in fields[index : index + 2]
            ]
        )
    rows.append(
        [
            btn("🧪 تست مدل", f"model:test:{model_id}", "success"),
            btn("↩️ برگشت به مدل", f"model:view:{model_id}", "primary"),
        ]
    )
    rows.append([btn("🏠 منوی اصلی", "menu", "primary")])
    return InlineKeyboardMarkup(rows)


async def start_add_model(query, context: ContextTypes.DEFAULT_TYPE) -> None:
    rows, row = [], []
    for key, (name, _url) in PROVIDERS.items():
        row.append(
            btn(name, f"provider:{key}", "success" if key == "custom" else "primary")
        )
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([btn("❌ انصراف", "admin", "danger")])
    context.user_data["flow"] = {"step": "provider"}
    await query.edit_message_text(
        "➕ افزودن مدل جدید\n"
        "━━━━━━━━━━━━━━\n"
        "مدل را از کدام سایت گرفته‌ای؟\n"
        "اگر سایتت در لیست نیست، «سایت دیگر» را بزن و آدرس API را خودت وارد کن.",
        reply_markup=InlineKeyboardMarkup(rows),
    )


async def finish_add_model(
    update: Update, context: ContextTypes.DEFAULT_TYPE, save_anyway: bool = False
) -> None:
    flow = context.user_data.get("flow", {})
    pending = flow.get("pending", {})
    chat = update.effective_chat
    status = await chat.send_message("🧪 در حال تست مدل جدید...")
    model_dict = {
        "name": pending["name"],
        "provider": pending["provider"],
        "base_url": pending["base_url"],
        "api_key": pending["api_key"],
        "model_id": pending["model_id"],
    }
    ok, report = await test_model_connection(model_dict)
    if not ok and not save_anyway:
        flow["step"] = "confirm_save"
        try:
            await status.edit_text(
                report + "\n\nبا این حال مدل ذخیره شود؟",
                link_preview_options=NO_PREVIEW,
                reply_markup=InlineKeyboardMarkup(
                    [
                        [
                            btn("🔁 تست دوباره", "model:retest_pending", "primary"),
                            btn("💾 ذخیره بدون تست", "model:save_pending", "success"),
                        ],
                        [btn("❌ انصراف", "admin", "danger")],
                    ]
                ),
            )
        except TelegramError:
            pass
        return
    model_id = add_model(**model_dict)
    context.user_data.pop("flow", None)
    model = get_model(model_id)
    text = f"🎉 مدل «{model['name']}» اضافه شد.\n\n{report}\n\n" + (
        "این مدل الان فعال است و آماده کدنویسی است ✅"
        if model["is_active"]
        else "برای استفاده، آن را فعال کن 👇"
    )
    try:
        await status.edit_text(text, reply_markup=model_detail_kb(model_id))
    except TelegramError:
        await chat.send_message(text, reply_markup=model_detail_kb(model_id))


def fmt_number(value: int) -> str:
    return f"{int(value or 0):,}".replace(",", "٬")


def _usage_bar(value: int, maximum: int, width: int = 10) -> str:
    """نوار مصرف رنگی متناسب با بیشترین مقدار."""
    if maximum <= 0:
        return "⬜" * width
    filled = max(1, round(value / maximum * width)) if value else 0
    return "🟪" * filled + "⬜" * (width - filled)


def stats_text() -> str:
    summary = usage_summary()
    total, today = summary["total"], summary["today"]
    req, ok = total["req"], total["ok"]
    success_rate = round(ok / req * 100) if req else 0
    avg_tokens = round(total["tokens"] / req) if req else 0
    avg_seconds = (total["avg_ms"] or 0) / 1000
    lines = [
        "📊 آمار مصرف LOGIX AI",
        "━━━━━━━━━━━━━━━━",
        "🌐 کلی",
        (
            f"💬 درخواست‌ها: {fmt_number(req)}  |  ✅ موفق: {fmt_number(ok)}"
            f"  |  ❌ ناموفق: {fmt_number(req - ok)}"
        ),
        (
            f"🎯 نرخ موفقیت: {fa_digits(success_rate)}٪"
            f"  |  ⚡ میانگین پاسخ: {fa_digits(f'{avg_seconds:.1f}')} ثانیه"
        ),
        "",
        "🔢 توکن‌ها",
        f"🧮 مجموع: {fmt_number(total['tokens'])} توکن",
        f"📥 ورودی: {fmt_number(total['pt'])}  |  📤 خروجی: {fmt_number(total['ct'])}",
        f"📈 میانگین هر درخواست: {fmt_number(avg_tokens)} توکن",
        "",
        "📅 امروز",
        (
            f"💬 {fmt_number(today['req'])} درخواست"
            f" (✅ {fmt_number(today['ok'])})"
            f"  |  🔢 {fmt_number(today['tokens'])} توکن"
        ),
        "",
    ]
    if summary["per_model"]:
        lines.append("🏆 مصرف هر مدل")
        lines.append("━━━━━━━━━━━━━━━━")
        max_tokens = max(row["tokens"] for row in summary["per_model"])
        medals = ["🥇", "🥈", "🥉"]
        for i, row in enumerate(summary["per_model"]):
            medal = medals[i] if i < len(medals) else "▫️"
            lines.append(f"{medal} {row['model_name']}")
            lines.append(f"   {_usage_bar(row['tokens'], max_tokens)}")
            token_line = (
                f"🔢 {fmt_number(row['tokens'])} توکن"
                f" (📥 {fmt_number(row['pt'])} | 📤 {fmt_number(row['ct'])})"
                if row["tokens"]
                else "🔢 توکن ثبت نشده"
            )
            lines.append(
                f"   💬 {fmt_number(row['req'])} درخواست"
                f" (✅ {fmt_number(row['ok'])})  |  {token_line}"
            )
            lines.append(f"   🕐 آخرین استفاده: {row['last_used'] or '—'}")
            lines.append("")
    else:
        lines.append("هنوز درخواستی ثبت نشده است؛ آمار از این نسخه به بعد ثبت می‌شود.")
        lines.append("")
    lines.append(
        "ℹ️ بعضی سرویس‌ها تعداد توکن را گزارش نمی‌کنند؛"
        " در آن صورت فقط تعداد درخواست شمرده می‌شود."
    )
    return "\n".join(lines)


def projects_text() -> str:
    projects = list_projects()
    if not projects:
        return (
            "📁 پروژه‌های من\n━━━━━━━━━━━━━━\n"
            "هنوز پروژه‌ای ذخیره نشده است.\n"
            "هر کدی که برایت بنویسم، خودکار اینجا ذخیره می‌شود."
        )
    return (
        "📁 پروژه‌های من\n━━━━━━━━━━━━━━\n"
        f"{len(projects)} پروژه آخر تو اینجاست؛ روی هرکدام بزن تا دانلودش کنی 👇"
    )


def projects_kb() -> InlineKeyboardMarkup:
    rows = []
    for project in list_projects():
        label = f"📄 {project['title'][:36]}"
        if project["versions_count"] > 1:
            label += f" · نسخه {project['latest_version']}"
        rows.append([btn(label, f"project:view:{project['latest_id']}", "primary")])
    rows.append([btn("🏠 منوی اصلی", "menu", "success")])
    return InlineKeyboardMarkup(rows)


def project_detail_text(project) -> str:
    files = project_files(project)
    file_lines = "\n".join(
        f"• {item.get('filename')} ({item.get('lang')})" for item in files
    )
    return (
        f"📁 {project['title']}\n"
        "━━━━━━━━━━━━━━\n"
        f"📅 تاریخ: {project['created_at']}\n"
        f"🤖 مدل: {project['model_name'] or '—'}\n"
        f"🧩 حالت: {MODE_TITLES.get(project['mode'], project['mode'])}\n"
        f"🗂 نسخه: {project['version']} از "
        f"{len(project_versions(project_root_id(project)))}\n\n"
        f"📄 فایل‌ها:\n{file_lines}"
    )


def project_detail_kb(project_id: int) -> InlineKeyboardMarkup:
    project = get_project(project_id)
    versions_row = []
    if project and len(project_versions(project_root_id(project))) > 1:
        versions_row = [
            [
                btn(
                    "🗂 نسخه‌های این پروژه",
                    f"project:versions:{project_root_id(project)}",
                    "success",
                )
            ]
        ]
    return InlineKeyboardMarkup(
        versions_row
        + [
            [
                btn("📥 دانلود فایل‌ها", f"project:download:{project_id}", "success"),
                btn("🗜 دانلود زیپ", f"project:zip:{project_id}", "primary"),
            ],
            [btn("✏️ ویرایش این پروژه", f"project:edit:{project_id}", "success")],
            [
                btn("🚀 آماده‌سازی انتشار", f"project:deploy:{project_id}", "success"),
                btn("🐙 ارسال به GitHub", f"project:github:{project_id}", "primary"),
            ],
            [
                btn("🗑 حذف پروژه", f"project:delete:{project_id}", "danger"),
                btn("📁 همه پروژه‌ها", "projects", "primary"),
            ],
            [btn("🏠 منوی اصلی", "menu", "primary")],
        ]
    )


# ============================================================
# قالب‌های آماده ربات (سؤال‌های دکمه‌ای، بعد ساخت پروژه کامل)
# هر سؤال: (کلید، برچسب خلاصه، متن سؤال، گزینه‌ها یا None برای متن آزاد)
# ============================================================
TEMPLATES = {
    "shop": {
        "title": "🛒 ربات فروشگاهی",
        "desc": "فروش محصول با سبد خرید، پرداخت و پنل مدیریت",
        "features": (
            "لیست دسته‌بندی و محصولات با عکس و قیمت، سبد خرید، ثبت سفارش با "
            "نام و شماره تماس و آدرس، ارسال سفارش برای مدیر، پنل مدیریت برای "
            "افزودن و حذف و ویرایش محصول و دیدن سفارش‌ها، دیتابیس SQLite خودکار"
        ),
        "questions": [
            ("name", "اسم فروشگاه", "اسم فروشگاهت چیست؟ همان را بنویس و بفرست.", None),
            (
                "payment",
                "روش پرداخت",
                "پرداخت چطور باشد؟",
                ["💳 کارت‌به‌کارت", "🏦 درگاه پرداخت زرین‌پال", "🔀 هر دو روش"],
            ),
            (
                "product_type",
                "نوع محصول",
                "چه محصولی می‌فروشی؟",
                ["📦 محصول فیزیکی", "💾 محصول دیجیتال", "🔀 هر دو"],
            ),
            (
                "forced_join",
                "عضویت اجباری",
                "عضویت اجباری در کانال داشته باشد؟",
                ["✅ بله", "❌ نه"],
            ),
            (
                "admin_panel",
                "پنل مدیریت",
                "پنل مدیریت برای اضافه‌کردن محصول داشته باشد؟",
                ["✅ بله", "❌ نه، محصولات داخل کد ثابت باشند"],
            ),
        ],
    },
    "group": {
        "title": "👥 ربات مدیریت گروه",
        "desc": "ضد اسپم، خوش‌آمد، اخطار و بن خودکار",
        "features": (
            "حذف خودکار لینک و تبلیغ و فحش، خوش‌آمدگویی به عضو جدید، سیستم "
            "اخطار و بن بعد از ۳ اخطار، سکوت‌کردن کاربر (میوت)، دستورهای "
            "مدیر گروه برای بن و آن‌بن و حذف پیام، آمار گروه، دیتابیس SQLite خودکار"
        ),
        "questions": [
            (
                "name",
                "اسم ربات",
                "اسم ربات مدیریت گروهت چیست؟ همان را بنویس و بفرست.",
                None,
            ),
            (
                "anti_spam",
                "ضد اسپم",
                "حذف خودکار لینک و تبلیغ داشته باشد؟",
                ["✅ بله", "❌ نه"],
            ),
            (
                "welcome",
                "خوش‌آمدگویی",
                "به عضو جدید پیام خوش‌آمد بفرستد؟",
                ["✅ بله", "❌ نه"],
            ),
            (
                "warn_system",
                "سیستم اخطار",
                "سیستم اخطار و بن خودکار داشته باشد؟",
                ["✅ بله، بعد از ۳ اخطار بن شود", "❌ نه"],
            ),
            (
                "captcha",
                "تأیید عضو جدید",
                "عضو جدید اول با دکمه تأیید کند که ربات نیست؟",
                ["✅ بله", "❌ نه"],
            ),
        ],
    },
    "downloader": {
        "title": "⬇️ ربات دانلودر",
        "desc": "دانلود ویدیو و عکس از شبکه‌های اجتماعی با لینک",
        "features": (
            "کاربر لینک می‌فرستد و ربات فایل را دانلود و ارسال می‌کند، نمایش "
            "حجم و کیفیت، مدیریت خطای لینک خراب، محدودیت حجم فایل تلگرام، "
            "آمار دانلودها برای مدیر، دیتابیس SQLite خودکار"
        ),
        "questions": [
            (
                "name",
                "اسم ربات",
                "اسم ربات دانلودرت چیست؟ همان را بنویس و بفرست.",
                None,
            ),
            (
                "sources",
                "منبع دانلود",
                "از کجا دانلود کند؟",
                ["📸 اینستاگرام", "▶️ یوتیوب", "🌐 همه (اینستاگرام، یوتیوب، تیک‌تاک)"],
            ),
            (
                "quality",
                "کیفیت",
                "انتخاب کیفیت ویدیو داشته باشد؟",
                ["✅ بله، کاربر انتخاب کند", "❌ نه، بهترین کیفیت خودکار"],
            ),
            (
                "forced_join",
                "عضویت اجباری",
                "عضویت اجباری در کانال داشته باشد؟",
                ["✅ بله", "❌ نه"],
            ),
        ],
    },
    "channel": {
        "title": "📢 ربات کانال و پست خودکار",
        "desc": "ساخت و زمان‌بندی پست برای کانال تلگرام",
        "features": (
            "مدیر متن و عکس را برای ربات می‌فرستد و ربات آن را با قالب زیبا "
            "در کانال منتشر می‌کند، پیش‌نمایش قبل از ارسال، زمان‌بندی پست برای "
            "ساعت مشخص، امضای ثابت زیر پست‌ها، صف پست‌های در انتظار، "
            "دیتابیس SQLite خودکار"
        ),
        "questions": [
            ("name", "اسم کانال", "اسم کانالت چیست؟ همان را بنویس و بفرست.", None),
            (
                "post_type",
                "نوع پست",
                "چه نوع پستی منتشر کند؟",
                ["📝 فقط متن", "🖼 متن و عکس", "🎬 متن، عکس و ویدیو"],
            ),
            (
                "schedule",
                "زمان‌بندی",
                "زمان‌بندی پست داشته باشد؟",
                [
                    "⏰ بله، ساعت انتشار را انتخاب کنم",
                    "⚡ نه، فوری منتشر شود",
                    "🔀 هر دو",
                ],
            ),
            (
                "signature",
                "امضای پست",
                "زیر همه پست‌ها امضای ثابت کانال بیاید؟",
                ["✅ بله", "❌ نه"],
            ),
        ],
    },
    "support": {
        "title": "🎫 ربات پشتیبانی و تیکت",
        "desc": "دریافت پیام کاربر و پاسخ مدیر از داخل ربات",
        "features": (
            "کاربر تیکت ثبت می‌کند و مدیر از داخل ربات جواب می‌دهد، دسته‌بندی "
            "تیکت‌ها، وضعیت باز و بسته، اطلاع‌رسانی به مدیر هنگام تیکت جدید، "
            "بخش سؤال‌های پرتکرار، دیتابیس SQLite خودکار"
        ),
        "questions": [
            (
                "name",
                "اسم مجموعه",
                "اسم مجموعه یا کسب‌وکارت چیست؟ همان را بنویس و بفرست.",
                None,
            ),
            (
                "categories",
                "دسته‌بندی تیکت",
                "تیکت‌ها دسته‌بندی داشته باشند؟",
                ["✅ بله (فنی، مالی، عمومی)", "❌ نه، همه در یک بخش"],
            ),
            (
                "faq",
                "سؤال‌های پرتکرار",
                "بخش سؤال‌های پرتکرار داشته باشد؟",
                ["✅ بله", "❌ نه"],
            ),
            (
                "notify",
                "اطلاع به مدیر",
                "هنگام تیکت جدید به مدیر پیام اطلاع برود؟",
                ["✅ بله", "❌ نه"],
            ),
        ],
    },
    "price": {
        "title": "💱 ربات قیمت ارز و طلا",
        "desc": "قیمت لحظه‌ای دلار، طلا و ارز دیجیتال",
        "features": (
            "نمایش قیمت لحظه‌ای با دکمه‌های شیشه‌ای، به‌روزرسانی خودکار قیمت‌ها، "
            "ماشین‌حساب تبدیل ارز، هشدار تغییر قیمت برای کاربر، ارسال خودکار "
            "قیمت در ساعت مشخص به کانال یا کاربر، دیتابیس SQLite خودکار"
        ),
        "questions": [
            ("name", "اسم ربات", "اسم ربات قیمتت چیست؟ همان را بنویس و بفرست.", None),
            (
                "items",
                "قیمت چه چیزی",
                "قیمت چه چیزی را نشان بدهد؟",
                ["💵 دلار و طلا", "🪙 ارز دیجیتال", "🌐 همه (دلار، طلا، کریپتو)"],
            ),
            (
                "auto_send",
                "ارسال خودکار",
                "قیمت را خودکار هم بفرستد؟",
                ["⏰ هر ساعت", "📅 روزی یک بار", "👆 نه، فقط با دکمه کاربر"],
            ),
            (
                "alert",
                "هشدار قیمت",
                "کاربر بتواند هشدار قیمت بگذارد؟",
                ["✅ بله", "❌ نه"],
            ),
        ],
    },
    "font_changer": {
        "title": "🔤 ربات تغییر فونت",
        "desc": "متن را به فونت‌های زیبا و تزئینی تبدیل می‌کند",
        "features": (
            "تبدیل متن انگلیسی به بیش از ۳۰ فونت تزئینی یونیکد (بولد، ایتالیک، "
            "گوتیک، حبابی، مربعی و...)، تزئین متن فارسی با نماد و قاب زیبا، "
            "ساخت بیو و اسم زیبا برای اینستاگرام و تلگرام، کپی‌کردن هر فونت "
            "با یک ضربه روی متن، محبوب‌ترین فونت‌ها و علاقه‌مندی‌ها، "
            "پنل مدیریت با آمار کاربران و پیام همگانی، دیتابیس SQLite خودکار"
        ),
        "questions": [
            (
                "name",
                "اسم ربات",
                "اسم ربات تغییر فونت چیست؟ همان را بنویس و بفرست.",
                None,
            ),
            (
                "fonts",
                "نوع فونت‌ها",
                "چه فونت‌هایی داشته باشد؟",
                ["🔤 انگلیسی تزئینی", "✨ فارسی تزئینی", "🌐 هر دو"],
            ),
            (
                "extra",
                "قابلیت اضافه",
                "کدام قابلیت اضافه را داشته باشد؟",
                ["📝 ساخت بیو اینستاگرام", "⭐ علاقه‌مندی‌ها", "🔥 هر دو"],
            ),
            (
                "join",
                "قفل کانال",
                "برای استفاده عضویت در کانال اجباری باشد؟",
                ["🔒 بله", "🔓 نه"],
            ),
        ],
    },
    "booking": {
        "title": "🗓️ ربات رزرو و نوبت‌دهی",
        "desc": "رزرو نوبت با تقویم و یادآوری خودکار",
        "features": (
            "نمایش روزها و ساعت‌های خالی با دکمه شیشه‌ای، رزرو و لغو نوبت، "
            "یادآوری خودکار قبل از نوبت، پنل مدیریت نوبت‌ها و تعطیلی روزها، "
            "جلوگیری از رزرو تکراری یک ساعت، دیتابیس SQLite خودکار"
        ),
        "questions": [
            ("name", "اسم ربات", "اسم ربات نوبت‌دهی چیست؟ همان را بنویس و بفرست.", None),
            (
                "service",
                "نوع خدمت",
                "نوبت برای چه خدمتی است؟",
                ["✂️ آرایشگاه و زیبایی", "🏥 مطب و مشاوره", "🏋️ باشگاه و کلاس"],
            ),
            (
                "slot",
                "مدت هر نوبت",
                "هر نوبت چقدر طول بکشد؟",
                ["⏱ ۳۰ دقیقه", "⏱ ۱ ساعت", "⏱ ۲ ساعت"],
            ),
            (
                "remind",
                "یادآوری",
                "قبل از نوبت یادآوری بفرستد؟",
                ["✅ بله، یک روز قبل", "✅ بله، یک ساعت قبل", "❌ نه"],
            ),
        ],
    },
    "poll": {
        "title": "🗳️ ربات نظرسنجی و رأی‌گیری",
        "desc": "نظرسنجی با نتیجه زنده و نمودار متنی",
        "features": (
            "ساخت نظرسنجی با چند گزینه، رأی با دکمه شیشه‌ای، نتیجه زنده با "
            "نمودار متنی و درصد، جلوگیری از رأی تکراری، نظرسنجی ناشناس، "
            "پایان خودکار در زمان مشخص، دیتابیس SQLite خودکار"
        ),
        "questions": [
            ("name", "اسم ربات", "اسم ربات نظرسنجی چیست؟ همان را بنویس و بفرست.", None),
            (
                "who",
                "چه کسی نظرسنجی بسازد",
                "چه کسی بتواند نظرسنجی بسازد؟",
                ["👑 فقط مدیر", "👥 همه کاربران"],
            ),
            (
                "anon",
                "ناشناس بودن",
                "رأی‌ها ناشناس باشند؟",
                ["🕶️ بله، ناشناس", "👀 نه، با اسم"],
            ),
            (
                "multi",
                "چند انتخابی",
                "کاربر چند گزینه بتواند انتخاب کند؟",
                ["1️⃣ فقط یک گزینه", "🔢 چند گزینه"],
            ),
        ],
    },
    "assistant": {
        "title": "🤖 ربات دستیار شخصی",
        "desc": "یادآوری، لیست کارها و یادداشت شخصی",
        "features": (
            "لیست کارهای روزانه با تیک انجام، یادآوری فارسی، یادداشت شخصی با "
            "جستجو، پیام صبحگاهی با برنامه روز، آمار انجام کارها، "
            "دیتابیس SQLite خودکار"
        ),
        "questions": [
            ("name", "اسم ربات", "اسم دستیار شخصی چیست؟ همان را بنویس و بفرست.", None),
            (
                "morning",
                "پیام صبحگاهی",
                "هر روز صبح برنامه روز را بفرستد؟",
                ["🌅 بله، ساعت ۸ صبح", "❌ نه"],
            ),
            (
                "voice",
                "ورودی صوتی",
                "ویس هم قبول کند؟",
                ["🎙️ بله", "⌨️ نه، فقط متن"],
            ),
        ],
    },
    "shop_channel": {
        "title": "🛍️ ربات فروش کانالی",
        "desc": "فروش محصول داخل کانال تلگرام با پرداخت کارت‌به‌کارت",
        "features": (
            "پست خودکار محصول در کانال با دکمه خرید، سبد خرید، پرداخت "
            "کارت‌به‌کارت با ارسال رسید و تأیید مدیر، کد رهگیری سفارش، "
            "موجودی انبار، آمار فروش، دیتابیس SQLite خودکار"
        ),
        "questions": [
            ("name", "اسم فروشگاه", "اسم فروشگاه چیست؟ همان را بنویس و بفرست.", None),
            (
                "product",
                "نوع محصول",
                "چه چیزی می‌فروشی؟",
                ["👕 پوشاک و کالا", "💾 فایل و دوره", "🍔 خوراکی"],
            ),
            (
                "pay",
                "روش پرداخت",
                "پرداخت چطور باشد؟",
                ["💳 کارت‌به‌کارت با رسید", "🔗 لینک پرداخت"],
            ),
            (
                "ship",
                "ارسال",
                "ارسال محصول چطور است؟",
                ["📦 پست", "🛵 پیک شهری", "📥 دانلود فایل"],
            ),
        ],
    },
}


# قابلیت‌های پیشرفته‌تر برای قالب‌های قبلی + یک سؤال اضافه برای هرکدام
_TEMPLATE_UPGRADES = {
    "shop": (
        (
            "، جستجوی محصول، کد تخفیف، موجودی انبار و هشدار تمام‌شدن، پیگیری وضعیت "
            "سفارش با کد رهگیری، پیام همگانی مدیر به کاربران، آمار فروش روزانه و ماهانه"
        ),
        (
            "discount",
            "کد تخفیف",
            "کد تخفیف برای مشتری‌ها داشته باشد؟",
            ["✅ بله", "❌ نه"],
        ),
    ),
    "group": (
        (
            "، ضد فلود (محدودیت پیام پشت سر هم)، قفل لینک و فوروارد و عکس با دستور مدیر، "
            "لیست کلمات ممنوع قابل ویرایش، گزارش پیام به مدیر، رتبه فعال‌ترین اعضا"
        ),
        (
            "anti_flood",
            "ضد فلود",
            "ضد فلود داشته باشد؟ (جلوگیری از پیام‌های پشت سر هم)",
            ["✅ بله", "❌ نه"],
        ),
    ),
    "downloader": (
        (
            "، صف دانلود، تاریخچه دانلود کاربر، محدودیت روزانه برای هر کاربر، "
            "ارسال فقط صدا (MP3) از ویدیو، آمار دانلود و محبوب‌ترین لینک‌ها برای مدیر"
        ),
        (
            "daily_limit",
            "محدودیت روزانه",
            "برای هر کاربر محدودیت دانلود روزانه بگذارد؟",
            ["✅ بله، روزی ۱۰ دانلود", "♾ نه، نامحدود باشد"],
        ),
    ),
    "channel": (
        (
            "، واترمارک خودکار روی عکس‌ها، دکمه شیشه‌ای زیر پست‌ها، آمار بازدید و "
            "واکنش پست‌ها، پست تکراری خودکار (مثل تبلیغ روزانه)، بکاپ از پست‌های منتشرشده"
        ),
        (
            "watermark",
            "واترمارک",
            "روی عکس‌های کانال واترمارک اسم کانال بزند؟",
            ["✅ بله", "❌ نه"],
        ),
    ),
    "support": (
        (
            "، امتیازدهی کاربر به پاسخ پشتیبانی، پاسخ‌های آماده برای مدیر، "
            "ارجاع تیکت به بخش دیگر، آمار تیکت‌های باز و میانگین زمان پاسخ، "
            "پیام خودکار خارج از ساعت کاری"
        ),
        (
            "rating",
            "امتیازدهی",
            "کاربر بعد از بسته‌شدن تیکت امتیاز بدهد؟",
            ["✅ بله", "❌ نه"],
        ),
    ),
    "price": (
        (
            "، نمودار تغییر قیمت ۲۴ ساعت اخیر به صورت متن، مقایسه قیمت چند صرافی، "
            "ماشین‌حساب تبدیل مبلغ، خبرهای مهم بازار، تاریخچه قیمت روزانه"
        ),
        (
            "chart",
            "نمودار قیمت",
            "نمودار تغییر قیمت هم نشان بدهد؟",
            ["✅ بله", "❌ نه"],
        ),
    ),
}
for _key, (_extra_features, _extra_question) in _TEMPLATE_UPGRADES.items():
    TEMPLATES[_key]["features"] += _extra_features
    TEMPLATES[_key]["questions"].append(_extra_question)

# قالب‌های جدید
TEMPLATES.update(
    {
        "ai_chat": {
            "title": "🤖 ربات چت هوش مصنوعی",
            "desc": "چت با مدل‌های هوش مصنوعی با حافظه گفتگو",
            "features": (
                "اتصال به API سازگار با OpenAI با کلید و آدرس قابل تنظیم در بالای فایل، "
                "حافظه گفتگو برای هر کاربر، چند شخصیت آماده (دستیار، معلم، برنامه‌نویس)، "
                "پاسخ زنده کلمه‌به‌کلمه، محدودیت پیام روزانه، آمار مصرف و کاربران برای "
                "مدیر، دیتابیس SQLite خودکار"
            ),
            "questions": [
                (
                    "name",
                    "اسم ربات",
                    "اسم ربات هوش مصنوعی‌ات چیست؟ همان را بنویس و بفرست.",
                    None,
                ),
                (
                    "personality",
                    "شخصیت ربات",
                    "شخصیت پیش‌فرض ربات چه باشد؟",
                    [
                        "🧑‍💼 دستیار عمومی",
                        "👨‍🏫 معلم و آموزش",
                        "💻 برنامه‌نویس",
                        "🎭 کاربر خودش انتخاب کند",
                    ],
                ),
                (
                    "memory",
                    "حافظه گفتگو",
                    "حافظه گفتگو داشته باشد؟",
                    ["✅ بله، حرف‌های قبلی را یادش بماند", "❌ نه، هر پیام جدا باشد"],
                ),
                (
                    "daily_limit",
                    "محدودیت روزانه",
                    "برای هر کاربر محدودیت پیام روزانه بگذارد؟",
                    ["✅ بله، روزی ۲۰ پیام", "♾ نه، نامحدود باشد"],
                ),
                (
                    "forced_join",
                    "عضویت اجباری",
                    "عضویت اجباری در کانال داشته باشد؟",
                    ["✅ بله", "❌ نه"],
                ),
            ],
        },
        "quiz_game": {
            "title": "🎮 ربات بازی و مسابقه",
            "desc": "سؤال و جواب، امتیاز و جدول رتبه‌بندی",
            "features": (
                "بانک سؤال با دسته‌بندی، مسابقه زمان‌دار با دکمه‌های گزینه، امتیاز و "
                "سطح کاربر، جدول رتبه‌بندی هفتگی و کلی، چالش روزانه، پنل مدیریت برای "
                "افزودن سؤال، دعوت از دوستان با لینک اختصاصی، دیتابیس SQLite خودکار"
            ),
            "questions": [
                (
                    "name",
                    "اسم ربات",
                    "اسم ربات بازی‌ات چیست؟ همان را بنویس و بفرست.",
                    None,
                ),
                (
                    "category",
                    "دسته سؤال‌ها",
                    "سؤال‌ها در چه زمینه‌ای باشند؟",
                    [
                        "🌍 اطلاعات عمومی",
                        "⚽ ورزشی",
                        "🎬 فیلم و سریال",
                        "🔀 همه دسته‌ها",
                    ],
                ),
                (
                    "timer",
                    "زمان هر سؤال",
                    "برای هر سؤال چقدر وقت باشد؟",
                    ["⏱ ۱۵ ثانیه", "⏱ ۳۰ ثانیه", "♾ بدون محدودیت زمان"],
                ),
                (
                    "leaderboard",
                    "جدول رتبه",
                    "جدول رتبه‌بندی بهترین بازیکن‌ها داشته باشد؟",
                    ["✅ بله", "❌ نه"],
                ),
                (
                    "prize",
                    "جایزه",
                    "برای نفرات برتر جایزه یا امتیاز ویژه باشد؟",
                    ["🏆 بله", "❌ نه، فقط برای سرگرمی"],
                ),
            ],
        },
        "reminder": {
            "title": "📅 ربات یادآوری و برنامه‌ریزی",
            "desc": "یادآوری کارها و برنامه روزانه با پیام خودکار",
            "features": (
                "ثبت یادآوری با متن و زمان، یادآوری تکرارشونده روزانه و هفتگی، لیست "
                "کارهای امروز، تیک انجام‌شدن کار، پیام صبحگاهی برنامه روز، منطقه "
                "زمانی تهران، دیتابیس SQLite خودکار"
            ),
            "questions": [
                (
                    "name",
                    "اسم ربات",
                    "اسم ربات یادآوری‌ات چیست؟ همان را بنویس و بفرست.",
                    None,
                ),
                (
                    "repeat",
                    "یادآوری تکرارشونده",
                    "یادآوری تکرارشونده (هر روز، هر هفته) داشته باشد؟",
                    ["✅ بله", "❌ نه، فقط یک بار"],
                ),
                (
                    "morning",
                    "پیام صبحگاهی",
                    "هر صبح برنامه آن روز را خودکار بفرستد؟",
                    ["✅ بله", "❌ نه"],
                ),
                (
                    "todo",
                    "لیست کارها",
                    "لیست کارها با تیک انجام‌شدن داشته باشد؟",
                    ["✅ بله", "❌ نه، فقط یادآوری"],
                ),
            ],
        },
        "news": {
            "title": "📰 ربات خبر و RSS",
            "desc": "ارسال خودکار آخرین خبرها از سایت‌های خبری",
            "features": (
                "خواندن فید RSS سایت‌های خبری و ارسال خبر جدید، دسته‌بندی خبرها، "
                "جلوگیری از ارسال خبر تکراری، خلاصه خبر با لینک منبع، ارسال به کانال "
                "یا کاربر، تنظیم فاصله بررسی خبرها، دیتابیس SQLite خودکار"
            ),
            "questions": [
                (
                    "name",
                    "اسم ربات",
                    "اسم ربات خبری‌ات چیست؟ همان را بنویس و بفرست.",
                    None,
                ),
                (
                    "category",
                    "دسته خبر",
                    "چه خبرهایی بفرستد؟",
                    [
                        "🏛 سیاسی و عمومی",
                        "💻 فناوری",
                        "⚽ ورزشی",
                        "💰 اقتصادی",
                        "🔀 همه",
                    ],
                ),
                (
                    "destination",
                    "مقصد ارسال",
                    "خبرها کجا ارسال شوند؟",
                    ["📢 کانال تلگرام", "👤 چت کاربر", "🔀 هر دو"],
                ),
                (
                    "interval",
                    "فاصله بررسی",
                    "هر چند وقت خبر جدید را بررسی کند؟",
                    ["⏱ هر ۱۵ دقیقه", "🕐 هر ساعت", "📅 روزی چند بار"],
                ),
            ],
        },
        "lottery": {
            "title": "🎁 ربات قرعه‌کشی و جایزه",
            "desc": "ثبت‌نام، قرعه‌کشی شفاف و اعلام برنده",
            "features": (
                "ثبت‌نام در قرعه‌کشی با یک دکمه، شرط عضویت در کانال، امتیاز اضافه با "
                "دعوت دوستان، قرعه‌کشی تصادفی و شفاف با اعلام برنده در کانال، چند "
                "برنده هم‌زمان، پنل مدیریت قرعه‌کشی‌ها، دیتابیس SQLite خودکار"
            ),
            "questions": [
                (
                    "name",
                    "اسم قرعه‌کشی",
                    "اسم ربات قرعه‌کشی‌ات چیست؟ همان را بنویس و بفرست.",
                    None,
                ),
                (
                    "prize",
                    "جایزه",
                    "جایزه قرعه‌کشی چه باشد؟",
                    [
                        "💵 پول نقد",
                        "🎁 محصول یا کالا",
                        "⭐ اشتراک یا اکانت",
                        "✍️ خودم در پنل می‌نویسم",
                    ],
                ),
                (
                    "referral",
                    "امتیاز دعوت",
                    "با دعوت هر دوست، شانس برنده‌شدن بیشتر شود؟",
                    ["✅ بله", "❌ نه، همه شانس برابر"],
                ),
                (
                    "forced_join",
                    "عضویت اجباری",
                    "شرکت‌کننده باید عضو کانال باشد؟",
                    ["✅ بله", "❌ نه"],
                ),
                (
                    "winners",
                    "تعداد برنده",
                    "چند برنده انتخاب شود؟",
                    ["🥇 یک نفر", "🏆 سه نفر", "✍️ خودم در پنل انتخاب کنم"],
                ),
            ],
        },
        "course": {
            "title": "🏫 ربات آموزشی و دوره",
            "desc": "درس، آزمون و پیشرفت دانشجو داخل تلگرام",
            "features": (
                "دسته‌بندی دوره‌ها و درس‌ها با متن و ویدیو، آزمون پایان هر درس با "
                "نمره، نمایش پیشرفت دانشجو، قفل درس بعدی تا قبولی در آزمون، پنل "
                "مدیریت برای افزودن درس و سؤال، گواهی پایان دوره به صورت متن، "
                "دیتابیس SQLite خودکار"
            ),
            "questions": [
                (
                    "name",
                    "اسم دوره",
                    "اسم دوره یا آموزشگاهت چیست؟ همان را بنویس و بفرست.",
                    None,
                ),
                (
                    "subject",
                    "موضوع آموزش",
                    "چه چیزی آموزش می‌دهی؟",
                    [
                        "💻 برنامه‌نویسی",
                        "🗣 زبان خارجی",
                        "📚 درسی و کنکور",
                        "🎨 هنر و مهارت",
                        "✍️ موضوع دیگر",
                    ],
                ),
                (
                    "exam",
                    "آزمون",
                    "پایان هر درس آزمون داشته باشد؟",
                    ["✅ بله، با نمره", "❌ نه"],
                ),
                (
                    "lock",
                    "قفل درس‌ها",
                    "درس بعدی تا تمام‌کردن درس قبلی قفل باشد؟",
                    ["✅ بله", "❌ نه، همه درس‌ها باز باشند"],
                ),
                (
                    "paid",
                    "رایگان یا پولی",
                    "دوره رایگان است یا پولی؟",
                    ["🆓 رایگان", "💳 پولی با پرداخت کارت‌به‌کارت"],
                ),
            ],
        },
        "referral": {
            "title": "👥 ربات زیرمجموعه‌گیری و امتیاز",
            "desc": "لینک دعوت، امتیاز و کیف پول کاربر",
            "features": (
                "لینک دعوت اختصاصی برای هر کاربر، امتیاز برای هر زیرمجموعه، کیف پول "
                "و موجودی، برداشت موجودی با درخواست به مدیر، جدول برترین دعوت‌کننده‌ها، "
                "پاداش روزانه ورود، پنل مدیریت و آمار، دیتابیس SQLite خودکار"
            ),
            "questions": [
                ("name", "اسم ربات", "اسم رباتت چیست؟ همان را بنویس و بفرست.", None),
                (
                    "reward",
                    "پاداش دعوت",
                    "پاداش هر دعوت موفق چه باشد؟",
                    ["⭐ امتیاز", "💵 پول به کیف پول", "🎁 هر دو"],
                ),
                (
                    "daily_bonus",
                    "پاداش روزانه",
                    "پاداش روزانه ورود داشته باشد؟",
                    ["✅ بله", "❌ نه"],
                ),
                (
                    "withdraw",
                    "برداشت",
                    "کاربر بتواند درخواست برداشت موجودی بدهد؟",
                    ["✅ بله", "❌ نه"],
                ),
                (
                    "forced_join",
                    "عضویت اجباری",
                    "عضویت اجباری در کانال داشته باشد؟",
                    ["✅ بله", "❌ نه"],
                ),
            ],
        },
        "weather": {
            "title": "🌤️ ربات آب‌وهوا",
            "desc": "هوای شهرها و پیش‌بینی چند روز آینده",
            "features": (
                "جستجوی شهر با اسم فارسی و انگلیسی، هوای الان با دما و رطوبت و باد، "
                "پیش‌بینی ۵ روز آینده، شهرهای محبوب کاربر، ارسال خودکار هوای صبحگاهی، "
                "هشدار هوای بد، دیتابیس SQLite خودکار"
            ),
            "questions": [
                (
                    "name",
                    "اسم ربات",
                    "اسم ربات آب‌وهوایت چیست؟ همان را بنویس و بفرست.",
                    None,
                ),
                (
                    "forecast",
                    "پیش‌بینی",
                    "پیش‌بینی چند روز آینده هم نشان بدهد؟",
                    ["✅ بله، ۵ روز آینده", "❌ نه، فقط هوای الان"],
                ),
                (
                    "morning",
                    "ارسال صبحگاهی",
                    "هر صبح هوای شهر محبوب کاربر را خودکار بفرستد؟",
                    ["✅ بله", "❌ نه"],
                ),
                (
                    "favorites",
                    "شهرهای محبوب",
                    "کاربر شهرهای محبوبش را ذخیره کند؟",
                    ["✅ بله", "❌ نه"],
                ),
            ],
        },
    }
)


TEMPLATES.update(
    {
        "music": {
            "title": "🎵 ربات موزیک",
            "desc": "جستجو و دانلود آهنگ با لیست علاقه‌مندی",
            "features": (
                "جستجوی آهنگ با اسم خواننده، ارسال فایل صوتی، لیست "
                "علاقه‌مندی هر کاربر، آهنگ‌های پرطرفدار، پنل مدیریت و آمار"
            ),
            "questions": [
                ("name", "اسم ربات", "اسم ربات موزیکت چیست؟ بنویس و بفرست.", None),
                (
                    "source",
                    "منبع آهنگ",
                    "آهنگ‌ها از کجا بیایند؟",
                    ["📁 فایل‌هایی که مدیر آپلود می‌کند", "🌐 جستجو در اینترنت"],
                ),
                (
                    "favorites",
                    "علاقه‌مندی",
                    "لیست علاقه‌مندی برای هر کاربر داشته باشد؟",
                    ["✅ بله", "❌ نه"],
                ),
                (
                    "forced_join",
                    "عضویت اجباری",
                    "عضویت اجباری در کانال داشته باشد؟",
                    ["✅ بله", "❌ نه"],
                ),
            ],
        },
        "finance": {
            "title": "💰 ربات حسابداری شخصی",
            "desc": "ثبت درآمد و هزینه با گزارش ماهانه",
            "features": (
                "ثبت درآمد و هزینه با دسته‌بندی، گزارش روزانه و ماهانه، "
                "بودجه ماهانه و هشدار خرج زیاد، نمودار متنی و خروجی اکسل"
            ),
            "questions": [
                ("name", "اسم ربات", "اسم ربات حسابداری‌ات چیست؟ بنویس و بفرست.", None),
                (
                    "currency",
                    "واحد پول",
                    "واحد پول چه باشد؟",
                    ["🇮🇷 تومان", "💵 دلار", "🔀 هر دو"],
                ),
                (
                    "report",
                    "گزارش خودکار",
                    "گزارش خودکار بفرستد؟",
                    ["📅 روزانه", "🗓 ماهانه", "❌ نه"],
                ),
                (
                    "budget",
                    "بودجه",
                    "سقف بودجه ماهانه و هشدار داشته باشد؟",
                    ["✅ بله", "❌ نه"],
                ),
            ],
        },
        "fitness": {
            "title": "🏋️ ربات ورزش و رژیم",
            "desc": "برنامه تمرین، رژیم غذایی و یادآوری روزانه",
            "features": (
                "برنامه تمرین هفتگی بر اساس هدف، رژیم غذایی، ثبت وزن و "
                "پیشرفت، یادآوری تمرین و نوشیدن آب، چالش روزانه"
            ),
            "questions": [
                ("name", "اسم ربات", "اسم ربات ورزشی‌ات چیست؟ بنویس و بفرست.", None),
                (
                    "goal",
                    "هدف اصلی",
                    "هدف اصلی کاربران چیست؟",
                    ["🔥 کاهش وزن", "💪 عضله‌سازی", "🏃 تناسب اندام"],
                ),
                (
                    "place",
                    "محل تمرین",
                    "تمرین‌ها کجا انجام می‌شوند؟",
                    ["🏠 خانه", "🏋️ باشگاه", "🔀 هر دو"],
                ),
                (
                    "reminder",
                    "یادآوری",
                    "یادآوری روزانه تمرین داشته باشد؟",
                    ["✅ بله", "❌ نه"],
                ),
            ],
        },
        "exam": {
            "title": "🎓 ربات آزمون و تست",
            "desc": "آزمون چهارگزینه‌ای با نمره و رتبه‌بندی",
            "features": (
                "بانک سؤال چهارگزینه‌ای با دسته‌بندی درس، آزمون زمان‌دار، "
                "نمره و پاسخ‌نامه، جدول رتبه‌بندی، پنل مدیریت سؤال‌ها"
            ),
            "questions": [
                ("name", "اسم ربات", "اسم ربات آزمونت چیست؟ بنویس و بفرست.", None),
                (
                    "subject",
                    "موضوع آزمون",
                    "آزمون‌ها درباره چیست؟",
                    ["📚 درسی و کنکور", "🌍 زبان", "🧠 عمومی"],
                ),
                (
                    "timer",
                    "زمان آزمون",
                    "آزمون زمان‌دار باشد؟",
                    ["⏱ بله", "❌ نه"],
                ),
                (
                    "ranking",
                    "رتبه‌بندی",
                    "جدول رتبه‌بندی کاربران داشته باشد؟",
                    ["✅ بله", "❌ نه"],
                ),
            ],
        },
        "book": {
            "title": "📚 ربات کتابخانه",
            "desc": "جستجو و دانلود کتاب با دسته‌بندی",
            "features": (
                "جستجوی کتاب با اسم و نویسنده، دسته‌بندی موضوعی، ارسال فایل "
                "PDF، کتاب‌های پرطرفدار، درخواست کتاب و پنل مدیریت"
            ),
            "questions": [
                ("name", "اسم ربات", "اسم ربات کتابخانه‌ات چیست؟ بنویس و بفرست.", None),
                (
                    "genre",
                    "موضوع کتاب‌ها",
                    "کتاب‌ها بیشتر چه موضوعی باشند؟",
                    ["📖 رمان و داستان", "🧠 روانشناسی و موفقیت", "📚 همه موضوع‌ها"],
                ),
                (
                    "request",
                    "درخواست کتاب",
                    "کاربر بتواند کتاب درخواست کند؟",
                    ["✅ بله", "❌ نه"],
                ),
                (
                    "forced_join",
                    "عضویت اجباری",
                    "عضویت اجباری در کانال داشته باشد؟",
                    ["✅ بله", "❌ نه"],
                ),
            ],
        },
        "file_shop": {
            "title": "💾 ربات فروش فایل",
            "desc": "فروش فایل دیجیتال با تحویل خودکار",
            "features": (
                "لیست فایل‌ها با توضیح و قیمت، پرداخت کارت‌به‌کارت با تأیید "
                "مدیر، تحویل خودکار فایل بعد از پرداخت، کد تخفیف و آمار فروش"
            ),
            "questions": [
                ("name", "اسم فروشگاه", "اسم فروشگاه فایلت چیست؟ بنویس و بفرست.", None),
                (
                    "file_type",
                    "نوع فایل",
                    "چه فایلی می‌فروشی؟",
                    ["🎓 دوره و آموزش", "💻 سورس و قالب", "📄 جزوه و کتاب"],
                ),
                (
                    "payment",
                    "روش پرداخت",
                    "پرداخت چطور باشد؟",
                    ["💳 کارت‌به‌کارت", "🏦 درگاه زرین‌پال", "🔀 هر دو"],
                ),
                (
                    "discount",
                    "کد تخفیف",
                    "کد تخفیف داشته باشد؟",
                    ["✅ بله", "❌ نه"],
                ),
            ],
        },
    }
)


def start_template_flow(key: str) -> dict:
    return {"template": key, "step": 0, "answers": {}}


def current_template_question(flow: dict):
    template = TEMPLATES[flow["template"]]
    if flow["step"] >= len(template["questions"]):
        return None
    return template["questions"][flow["step"]]


def answer_template(flow: dict, value: str) -> bool:
    """پاسخ سؤال فعلی را ثبت می‌کند؛ True یعنی سؤال‌ها تمام شده‌اند."""
    question = current_template_question(flow)
    if question is None:
        return True
    flow["answers"][question[0]] = value.strip()
    flow["step"] += 1
    return current_template_question(flow) is None


def template_summary(flow: dict) -> str:
    template = TEMPLATES[flow["template"]]
    lines = [f"{template['title']}", "━━━━━━━━━━━━━━"]
    for key, label, _text, _options in template["questions"]:
        lines.append(f"• {label}: {flow['answers'].get(key, '—')}")
    return "\n".join(lines)


def build_template_prompt(flow: dict) -> str:
    template = TEMPLATES[flow["template"]]
    answers = "\n".join(
        f"- {label}: {flow['answers'].get(key, '—')}"
        for key, label, _text, _options in template["questions"]
    )
    return (
        f"یک {template['title']} کامل و آماده اجرا با پایتون و کتابخانه "
        "python-telegram-bot بساز.\n\n"
        f"مشخصات انتخاب‌شده توسط کاربر:\n{answers}\n\n"
        f"قابلیت‌های لازم: {template['features']}.\n\n"
        "شرایط ساخت:\n"
        "- همه متن‌های ربات فارسی و ساده باشند و همه‌چیز دکمه‌ای باشد؛ "
        "دکمه‌های شیشه‌ای رنگی با style های primary و success و danger.\n"
        "- در بالای main.py فقط دو مقدار BOT_TOKEN و ADMIN_ID برای ویرایش باشد "
        "و بقیه تنظیم‌ها (مثل آیدی کانال یا شماره کارت) هم همان بالا با توضیح فارسی بیاید.\n"
        "- دیتابیس SQLite هنگام اولین اجرا خودکار ساخته شود.\n"
        "- پنل مدیریت فقط برای ADMIN_ID باز شود.\n"
        "- کد کامل و بدون TODO و جای خالی باشد و خطاها مدیریت شوند تا ربات کرش نکند.\n"
        "- کیفیت حرفه‌ای و خفن:\n"
        "  • پیام خوش‌آمد زیبا و مرتب با دکمه‌های شیشه‌ای هم‌اندازه و یکدست\n"
        "  • دکمه بازگشت و منوی اصلی در همه صفحه‌ها، صفحه‌بندی لیست‌های طولانی\n"
        "  • تأیید قبل از حذف و قبل از کارهای مهم، جلوگیری از اسپم و کلیک پشت سر هم\n"
        "  • ذخیره کاربران، پیام همگانی مدیر، آمار کامل در پنل مدیریت "
        "(کاربران، فعالیت امروز، درآمد یا سفارش اگر دارد)\n"
        "  • پنل مدیریت کامل: مدیریت همه بخش‌ها با دکمه، بدون نیاز به دست‌کاری کد\n"
        "  • امنیت: فقط مدیر به پنل برسد، ورودی‌ها بررسی شوند، خطاها لاگ شوند "
        "و هندلر خطای سراسری نگذارد ربات کرش کند\n"
        "  • سرعت: پاسخ سریع، کوئری‌های سبک دیتابیس و کش کردن چیزهای ثابت\n"
        "  • کد تمیز و بخش‌بندی‌شده با تابع‌های جدا برای هر بخش و کامنت فارسی کوتاه\n"
        "  • بکاپ دیتابیس از پنل مدیریت و بازیابی آن\n"
        "- فایل‌ها: `main.py` و `requirements.txt` و `README.md` آموزشی فارسی "
        "برای راه‌اندازی روی Wispbyte.\n"
        "- در پایان کوتاه بگو چطور توکن بگیرد، کجا وارد کند و چطور روشنش کند."
    )


def templates_text() -> str:
    return (
        "🧩 قالب‌های آماده ربات\n━━━━━━━━━━━━━━\n"
        f"{len(TEMPLATES)} قالب آماده هست. یکی را انتخاب کن؛ چند سؤال ساده "
        "دکمه‌ای می‌پرسم و بعد پروژه کامل و آماده آپلود در Wispbyte را "
        "تحویل می‌دهم 👇"
    )


def templates_kb() -> InlineKeyboardMarkup:
    rows, row = [], []
    for key, template in TEMPLATES.items():
        row.append(btn(template["title"], f"template:start:{key}", "primary"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([btn("🏠 منوی اصلی", "menu", "success")])
    return InlineKeyboardMarkup(rows)


def template_question_view(flow: dict) -> tuple[str, InlineKeyboardMarkup]:
    template = TEMPLATES[flow["template"]]
    question = current_template_question(flow)
    total = len(template["questions"])
    text = (
        f"{template['title']}\n━━━━━━━━━━━━━━\n"
        f"سؤال {flow['step'] + 1} از {total}:\n{question[2]}"
    )
    rows = []
    if question[3]:
        for index, option in enumerate(question[3]):
            rows.append(
                [
                    btn(
                        option,
                        f"template:answer:{index}",
                        "success" if index == 0 else "primary",
                    )
                ]
            )
    rows.append([btn("❌ انصراف", "templates", "danger")])
    return text, InlineKeyboardMarkup(rows)


def template_summary_view(flow: dict) -> tuple[str, InlineKeyboardMarkup]:
    text = template_summary(flow) + "\n\nهمه‌چیز آماده است؛ بسازمش؟"
    kb = InlineKeyboardMarkup(
        [
            [btn("🚀 بله، بسازش", "template:build", "success")],
            [
                btn("🔁 از اول", f"template:start:{flow['template']}", "primary"),
                btn("❌ انصراف", "templates", "danger"),
            ],
        ]
    )
    return text, kb


HELP_TEXT = (
    "ℹ️ راهنمای LOGIX AI\n"
    "━━━━━━━━━━━━━━\n"
    "💻 نوشتن کد: بگو چه برنامه یا رباتی می‌خواهی؛ کد کامل را می‌نویسم، "
    "تست می‌کنم و به صورت فایل می‌فرستم.\n\n"
    "🐞 تست و رفع باگ: کدت را بفرست (متن یا فایل)؛ اول خودم تستش می‌کنم، "
    "بعد باگ‌هایش را پیدا و نسخه اصلاح‌شده می‌دهم.\n\n"
    "💬 چت کدنویسی: هر سؤال برنامه‌نویسی داری بپرس.\n\n"
    "📎 ارسال فایل: همه فرمت‌ها پشتیبانی می‌شوند؛ کد، زیپ، PDF، ورد، اکسل، "
    "عکس و هر فایل دیگری.\n\n"
    "👑 پنل مدیریت: مدل‌های هوش مصنوعی خودت را با کلید API از سایت‌های مختلف "
    "اضافه، تست، فعال یا حذف کن.\n\n"
    "📁 پروژه‌های من: هر کدی که ساخته شود خودکار ذخیره می‌شود و می‌توانی "
    "دوباره فایل یا زیپ آن را دانلود کنی.\n\n"
    "📊 آمار مصرف: تعداد درخواست و توکن مصرفی هر مدل را نشان می‌دهد.\n\n"
    "🔄 اگر مدل فعال خطا بدهد، ربات خودش مدل بعدی را امتحان می‌کند و پاسخ را زنده "
    "همان‌طور که نوشته می‌شود نشان می‌دهد.\n\n"
    "🗂 ادامه و ساده‌کردن هر پروژه به صورت نسخه جدید زیر همان پروژه ذخیره می‌شود.\n\n"
    "💾 از پنل مدیریت می‌توانی بکاپ دیتابیس بگیری؛ برای بازگردانی، همان فایل "
    "بکاپ را برای ربات بفرست.\n\n"
    "✨ قابلیت‌ها: قالب‌های آماده، جستجوی وب، ساخت عکس، یادآوری‌ها، "
    "پاسخ صوتی فارسی، خروجی PDF و پاک‌کردن حافظه در بخش قابلیت‌ها هستند.\n\n"
    "🧩 قالب‌های آماده: ۲۵ قالب آماده ربات؛ چند سؤال دکمه‌ای جواب بده و "
    "پروژه کامل را تحویل بگیر.\n\n"
    "🎙️ پاسخ صوتی: از قابلیت‌ها روشنش کن تا کنار هر پاسخ ویس فارسی هم بیاید.\n\n"
    "📄 خروجی PDF: آخرین پاسخ را از قابلیت‌ها به فایل PDF زیبا تبدیل کن.\n\n"
    "🧠 حافظه بلندمدت: بگو «یادت باشه ...» تا همیشه یادش بماند؛ از دکمه "
    "«حافظه من» می‌توانی ببینی و حذفش کنی.\n\n"
    "⏰ یادآوری: بگو «فردا ساعت ۹ یادم بنداز سرور را چک کنم» یا "
    "«۳۰ دقیقه دیگه یادم بنداز ...».\n\n"
    "🌐 جستجوی وب: از دکمه جستجوی وب سؤالت را بپرس تا با اطلاعات روز و منبع جواب بدهم.\n\n"
    "🎨 ساخت عکس: توضیح عکس را بفرست؛ اگر سایتت مدل ساخت عکس داشته باشد، عکس را می‌سازم. "
    "نام مدل عکس را از پنل مدیریت می‌توانی تنظیم کنی.\n\n"
    "✏️ ویرایش پروژه: روی هر پروژه ذخیره‌شده دکمه ویرایش هست؛ تغییرت را بگو تا نسخه جدیدش ساخته شود.\n\n"
    "🔔 نگهبان مدل‌ها: ربات هر چند ساعت مدل‌ها را تست می‌کند و اگر مدلی خراب شد خبرت می‌کند.\n\n"
    "❌ هنگام فکر کردن ربات، با دکمه قرمز می‌توانی درخواست را لغو کنی."
)


# ============================================================
# حافظه بلندمدت، یادآوری، جستجوی وب، ساخت عکس و نگهبان مدل‌ها
# ============================================================
TEHRAN_TZ = ZoneInfo("Asia/Tehran")


def add_memory(text: str) -> int:
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO memories (text, created_at) VALUES (?, ?)",
            (text.strip()[:500], datetime.now().strftime("%Y-%m-%d %H:%M")),
        )
        return int(cur.lastrowid)


def list_memories() -> list[sqlite3.Row]:
    with db() as conn:
        return conn.execute("SELECT * FROM memories ORDER BY id").fetchall()


def delete_memory(memory_id: int) -> None:
    with db() as conn:
        conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))


def memories_text() -> str:
    rows = list_memories()
    if not rows:
        return (
            "🧠 حافظه بلندمدت\n━━━━━━━━━━━━━━\n"
            "هنوز چیزی یادم نیست.\n\n"
            "هر وقت گفتی «یادت باشه ...» آن را اینجا نگه می‌دارم و در همه "
            "پاسخ‌ها رعایتش می‌کنم."
        )
    lines = "\n".join(f"{i}. {row['text']}" for i, row in enumerate(rows, 1))
    return f"🧠 حافظه بلندمدت\n━━━━━━━━━━━━━━\n{lines}\n\nبرای حذف، روی دکمه‌اش بزن 👇"


def memories_kb() -> InlineKeyboardMarkup:
    rows = []
    for i, row in enumerate(list_memories(), 1):
        rows.append([btn(f"🗑 حذف حافظه {i}", f"memory:delete:{row['id']}", "danger")])
    rows.append([btn("🏠 منوی اصلی", "menu", "primary")])
    return InlineKeyboardMarkup(rows)


def add_reminder(text: str, remind_at: float) -> int:
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO reminders (text, remind_at, created_at) VALUES (?, ?, ?)",
            (
                text.strip()[:500],
                remind_at,
                datetime.now().strftime("%Y-%m-%d %H:%M"),
            ),
        )
        return int(cur.lastrowid)


def list_reminders() -> list[sqlite3.Row]:
    with db() as conn:
        return conn.execute(
            "SELECT * FROM reminders WHERE done = 0 ORDER BY remind_at"
        ).fetchall()


def delete_reminder(reminder_id: int) -> None:
    with db() as conn:
        conn.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))


def reminder_when_text(remind_at: float) -> str:
    when = datetime.fromtimestamp(remind_at, TEHRAN_TZ)
    return fa_digits(when.strftime("%Y/%m/%d ساعت %H:%M"))


def reminders_text() -> str:
    rows = list_reminders()
    if not rows:
        return (
            "⏰ یادآوری‌ها\n━━━━━━━━━━━━━━\n"
            "یادآوری فعالی نداری.\n\n"
            "مثال: «فردا ساعت ۹ یادم بنداز سرور را چک کنم» یا "
            "«۳۰ دقیقه دیگه یادم بنداز به علی زنگ بزنم»"
        )
    lines = "\n".join(
        f"{i}. {row['text']} — {reminder_when_text(row['remind_at'])}"
        for i, row in enumerate(rows, 1)
    )
    return f"⏰ یادآوری‌ها\n━━━━━━━━━━━━━━\n{lines}\n\nبرای حذف، روی دکمه‌اش بزن 👇"


def reminders_kb() -> InlineKeyboardMarkup:
    rows = []
    for i, row in enumerate(list_reminders(), 1):
        rows.append(
            [btn(f"🗑 حذف یادآوری {i}", f"reminder:delete:{row['id']}", "danger")]
        )
    rows.append([btn("🏠 منوی اصلی", "menu", "primary")])
    return InlineKeyboardMarkup(rows)


def parse_reminder(text: str) -> tuple[str, float] | None:
    """«فردا ساعت ۹ یادم بنداز X» یا «۳۰ دقیقه دیگه یادم بنداز X» را می‌فهمد."""
    normalized = text.translate(
        str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    )
    if "یادم بنداز" not in normalized and "یادآوری کن" not in normalized:
        return None
    body = re.split(r"یادم بنداز|یادآوری کن", normalized, maxsplit=1)[-1]
    body = body.strip(" :،.-")
    now = datetime.now(TEHRAN_TZ)
    relative = re.search(r"(\d+)\s*(دقیقه|ساعت|روز)\s*(دیگه|دیگر|بعد)", normalized)
    if relative:
        amount = int(relative.group(1))
        unit = {"دقیقه": 60, "ساعت": 3600, "روز": 86400}[relative.group(2)]
        when = now + timedelta(seconds=amount * unit)
        return (body or "یادآوری", when.timestamp())
    day_offset = 0
    if "پس‌فردا" in normalized or "پس فردا" in normalized:
        day_offset = 2
    elif "فردا" in normalized:
        day_offset = 1
    hour_match = re.search(r"ساعت\s*(\d{1,2})(?:[:٫](\d{1,2}))?", normalized)
    if hour_match:
        hour = int(hour_match.group(1))
        minute = int(hour_match.group(2) or 0)
        if hour < 12 and (
            "عصر" in normalized or "بعدازظهر" in normalized or "شب" in normalized
        ):
            hour += 12
        if hour > 23 or minute > 59:
            return None
        when = (now + timedelta(days=day_offset)).replace(
            hour=hour, minute=minute, second=0, microsecond=0
        )
        if when <= now and day_offset == 0:
            when += timedelta(days=1)
        return (body or "یادآوری", when.timestamp())
    if day_offset:
        when = (now + timedelta(days=day_offset)).replace(
            hour=9, minute=0, second=0, microsecond=0
        )
        return (body or "یادآوری", when.timestamp())
    return None


async def web_search(query: str, limit: int = 5) -> list[dict]:
    """جستجو در DuckDuckGo بدون نیاز به کلید API."""
    headers = {"User-Agent": "Mozilla/5.0 (compatible; LOGIX-AI/1.0)"}
    async with httpx.AsyncClient(
        timeout=20, headers=headers, trust_env=False
    ) as client:
        resp = await client.get(
            "https://html.duckduckgo.com/html/?q=" + quote_plus(query)
        )
        resp.raise_for_status()
        page = resp.text
    results = []
    pattern = re.compile(
        r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>'
        r'(?:.*?class="result__snippet"[^>]*>(.*?)</a>)?',
        re.DOTALL,
    )
    for match in pattern.finditer(page):
        url = html.unescape(match.group(1))
        if "uddg=" in url:
            url = unquote(url.split("uddg=", 1)[1].split("&", 1)[0])
        title = re.sub(r"<[^>]+>", "", html.unescape(match.group(2))).strip()
        snippet = re.sub(r"<[^>]+>", "", html.unescape(match.group(3) or "")).strip()
        if title and url.startswith("http"):
            results.append({"title": title, "url": url, "snippet": snippet})
        if len(results) >= limit:
            break
    return results


IMAGE_MODEL_PATTERNS = (
    "gpt-image",
    "dall-e",
    "dalle",
    "flux",
    "imagen",
    "stable-diffusion",
    "stable_diffusion",
    "sdxl",
    "sd3",
    "midjourney",
    "ideogram",
    "recraft",
    "seedream",
    "qwen-image",
    "nano-banana",
    "image-generation",
    "text-to-image",
    "txt2img",
    "playground-v",
    "kandinsky",
    "hidream",
    "wan2",
    "kolors",
)


def is_image_model_entry(entry: dict) -> bool:
    """از روی نام و مشخصات مدل در فهرست سایت تشخیص می‌دهد عکس می‌سازد یا نه."""
    model_id = str(entry.get("id") or "").lower()
    if any(pattern in model_id for pattern in IMAGE_MODEL_PATTERNS):
        return True
    if re.search(r"(^|[-_/])image($|[-_/0-9])", model_id):
        return True
    architecture = entry.get("architecture") or {}
    modality = str(architecture.get("modality") or "").lower()
    if "image" in modality.split("->")[-1]:
        return True
    for key in ("output_modalities", "modalities", "capabilities", "type"):
        value = entry.get(key)
        text = json.dumps(value, ensure_ascii=False).lower() if value else ""
        if "image" in text and ("output" in key or "generation" in text):
            return True
    return False


async def fetch_provider_models(model) -> list[dict]:
    """فهرست مدل‌های سایت را از مسیر /models می‌گیرد."""
    base_url = normalize_base_url(model["base_url"])
    async with httpx.AsyncClient(timeout=30, trust_env=False) as client:
        resp = await client.get(f"{base_url}/models", headers=ai_headers(model))
    if resp.status_code != 200:
        raise AIError(
            friendly_http_error(resp.status_code, resp.text),
            status=resp.status_code,
        )
    data = resp.json()
    items = data.get("data") if isinstance(data, dict) else data
    return [item for item in (items or []) if isinstance(item, dict)]


async def scan_image_models() -> tuple[list[dict], list[str]]:
    """مدل‌های اضافه‌شده به ربات و فهرست مدل‌های سایت‌ها را برای ساخت عکس چک می‌کند."""
    found: list[dict] = []
    errors: list[str] = []

    def add_found(image_model: str, provider: str, db_id: int) -> None:
        if not any(item["image_model"] == image_model for item in found):
            found.append(
                {"image_model": image_model, "provider": provider, "db_id": db_id}
            )

    # اول خود مدل‌هایی که به ربات اضافه شده‌اند
    for model in list_models():
        if is_image_model_entry({"id": model["model_id"]}):
            add_found(model["model_id"], model["provider"], model["id"])

    # بعد فهرست کامل مدل‌های هر سایت
    seen_providers = set()
    for model in list_models():
        provider_key = (normalize_base_url(model["base_url"]), model["api_key"])
        if provider_key in seen_providers or not model.get("api_key"):
            continue
        seen_providers.add(provider_key)
        try:
            entries = await fetch_provider_models(model)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{model['provider']}: {exc}")
            continue
        for entry in entries:
            if is_image_model_entry(entry):
                add_found(str(entry.get("id")), model["provider"], model["id"])
    return found, errors


def added_models_image_report() -> str:
    """می‌گوید هر مدل اضافه‌شده به ربات عکس می‌سازد یا نه."""
    lines = []
    for model in list_models():
        mark = (
            "🎨 عکس می‌سازد"
            if is_image_model_entry({"id": model["model_id"]})
            else "▫️ مدل متنی"
        )
        lines.append(f"• {model['name']} ({model['model_id']}): {mark}")
    return "\n".join(lines)


async def generate_image(prompt: str) -> bytes:
    """ساخت عکس با مدل تصویری سایت فعال (سازگار با OpenAI)."""
    image_model = get_setting("image_model").strip()
    db_id = get_setting("image_model_db_id").strip()
    model = get_model(int(db_id)) if db_id.isdigit() else None
    if model is None:
        model = active_model()
    if model is None:
        raise AIError("هنوز مدلی اضافه نشده است.", status=400)
    if not image_model:
        found, _errors = await scan_image_models()
        if not found:
            raise AIError(
                "در سایت‌هایی که اضافه کرده‌ای مدل ساخت عکس پیدا نشد. "
                "از پنل مدیریت ← «🎨 مدل ساخت عکس» دکمه تشخیص خودکار را بزن "
                "تا نتیجه را ببینی.",
                status=404,
            )
        image_model = found[0]["image_model"]
        set_setting("image_model", image_model)
        set_setting("image_model_db_id", str(found[0]["db_id"]))
        model = get_model(found[0]["db_id"]) or model
    if not (model.get("api_key") or "").strip():
        raise AIError("کلید API مدل ساخت عکس خوانده نمی‌شود.", status=401)
    base_url = normalize_base_url(model["base_url"])
    async with httpx.AsyncClient(timeout=180, trust_env=False) as client:
        resp = await client.post(
            f"{base_url}/images/generations",
            headers=ai_headers(model),
            json={"model": image_model, "prompt": prompt, "n": 1},
        )
    if resp.status_code != 200:
        raise AIError(
            friendly_http_error(resp.status_code, resp.text),
            status=resp.status_code,
        )
    data = resp.json()
    items = data.get("data") or []
    if not items:
        raise AIError("سایت عکسی برنگرداند.", status=502)
    first = items[0]
    if first.get("b64_json"):
        return base64.b64decode(first["b64_json"])
    if first.get("url"):
        async with httpx.AsyncClient(timeout=60, trust_env=False) as client:
            img = await client.get(first["url"])
            img.raise_for_status()
            return img.content
    raise AIError("سایت عکسی برنگرداند.", status=502)


async def text_to_voice(text: str) -> bytes:
    """متن فارسی را با صدای طبیعی به ویس تبدیل می‌کند."""
    import edge_tts

    clean = CODE_BLOCK_RE.sub("", format_answer(text))
    clean = re.sub(r"[\U0001F000-\U0001FAFF☀-➿━▰▱◐◓◑◒]", "", clean)
    clean = re.sub(r"https?://\S+", "", clean).strip()[:900]
    if not clean:
        raise AIError("متنی برای خواندن نیست.", status=400)
    communicate = edge_tts.Communicate(clean, "fa-IR-DilaraNeural")
    audio = bytearray()
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio.extend(chunk["data"])
    if not audio:
        raise AIError("ساخت صدا ناموفق بود.", status=502)
    return bytes(audio)


FONT_URL = (
    "https://github.com/rastikerdar/vazirmatn/raw/master/"
    "fonts/ttf/Vazirmatn-Regular.ttf"
)


async def _ensure_pdf_font() -> Path:
    font_path = Path(DB_PATH).resolve().parent / "Vazirmatn-Regular.ttf"
    if not font_path.exists() or font_path.stat().st_size < 10_000:
        async with httpx.AsyncClient(
            timeout=60, trust_env=False, follow_redirects=True
        ) as client:
            resp = await client.get(FONT_URL)
            resp.raise_for_status()
            font_path.write_bytes(resp.content)
    return font_path


async def make_pdf(title: str, text: str) -> bytes:
    """از متن فارسی یک PDF زیبا و راست‌چین می‌سازد."""
    import arabic_reshaper
    from bidi.algorithm import get_display
    from fpdf import FPDF

    font_path = await _ensure_pdf_font()

    def shape(line: str) -> str:
        line = re.sub(r"[\U0001F000-\U0001FAFF☀-➿━▰▱◐◓◑◒]", "", line)
        line = line.replace("1️⃣", "۱.").replace("2️⃣", "۲.").replace("3️⃣", "۳.")
        return get_display(arabic_reshaper.reshape(line.strip()))

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_font("vazir", "", str(font_path))
    pdf.add_page()
    pdf.set_font("vazir", size=16)
    pdf.multi_cell(pdf.epw, 10, shape(title), align="R")
    pdf.ln(4)
    pdf.set_font("vazir", size=12)
    for line in format_answer(text).split("\n"):
        if line.strip():
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(pdf.epw, 8, shape(line), align="R")
        else:
            pdf.ln(4)
    return bytes(pdf.output())


def cache_key(mode: str, prompt: str) -> str:
    return hashlib.sha256(f"{mode}\n{prompt.strip()}".encode()).hexdigest()


def cache_get(key: str, max_age: float = 6 * 3600) -> str:
    with db() as conn:
        row = conn.execute(
            "SELECT answer, created_at FROM answer_cache WHERE cache_key = ?",
            (key,),
        ).fetchone()
    if row and time.time() - row["created_at"] < max_age:
        return row["answer"]
    return ""


def cache_put(key: str, answer: str) -> None:
    with db() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO answer_cache VALUES (?, ?, ?)",
            (key, answer[:20000], time.time()),
        )
        conn.execute(
            "DELETE FROM answer_cache WHERE created_at < ?",
            (time.time() - 24 * 3600,),
        )


async def summarize_history(user_id: int) -> None:
    """خلاصه گفتگوی قدیمی را می‌سازد تا ربات موضوع‌های قبلی را یادش بماند."""
    try:
        history = load_history(user_id, limit=30)
        if len(history) < 20:
            return
        model = active_model()
        if not model:
            return
        text = "\n".join(f"{m['role']}: {m['content'][:500]}" for m in history[:-8])
        summary = await call_ai(
            model,
            [
                {
                    "role": "system",
                    "content": "خلاصه‌نویس فارسی هستی؛ کوتاه و دقیق خلاصه کن.",
                },
                {
                    "role": "user",
                    "content": "این گفتگو را در حداکثر ۵ خط فارسی خلاصه کن؛ "
                    f"موضوع‌ها، تصمیم‌ها و نکته‌های مهم کاربر را نگه دار:\n{text}",
                },
            ],
        )
        if summary.strip():
            set_setting("chat_summary", summary.strip()[:1500])
        profile = await call_ai(
            model,
            [
                {
                    "role": "system",
                    "content": "از گفتگو، سلیقه و سبک کاربر را یاد می‌گیری.",
                },
                {
                    "role": "user",
                    "content": "از این گفتگو در حداکثر ۵ خط فارسی بنویس کاربر "
                    "چه سبک پاسخی دوست دارد، چه چیزهایی می‌سازد و چه "
                    f"ترجیح‌هایی دارد:\n{text}",
                },
            ],
        )
        if profile.strip():
            set_setting("user_profile", profile.strip()[:1200])
    except Exception:
        logger.exception("History summary failed")


async def fetch_page_text(url: str, limit: int = 1800) -> str:
    """متن اصلی یک صفحه وب را برای پاسخ دقیق‌تر می‌خواند."""
    try:
        if not is_safe_public_url(url):
            return ""
        headers = {"User-Agent": "Mozilla/5.0 (compatible; LOGIX-AI/1.0)"}
        async with httpx.AsyncClient(
            timeout=15, headers=headers, trust_env=False, follow_redirects=True
        ) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            page = resp.text[:300_000]
        page = re.sub(
            r"<(script|style|nav|header|footer)[^>]*>.*?</\1>",
            " ",
            page,
            flags=re.DOTALL | re.IGNORECASE,
        )
        text = re.sub(r"<[^>]+>", " ", page)
        text = html.unescape(re.sub(r"\s+", " ", text)).strip()
        return text[:limit]
    except Exception:  # noqa: BLE001
        return ""


def health_text() -> str:
    models = list_models()
    broken = [m for m in models if not m.get("api_key")]
    uptime_min = int((time.time() - START_TIME) // 60)
    db_size = (
        human_size(Path(DB_PATH).stat().st_size) if Path(DB_PATH).exists() else "—"
    )
    with db() as conn:
        reminders = conn.execute(
            "SELECT COUNT(*) AS c FROM reminders WHERE done = 0"
        ).fetchone()["c"]
        cached = conn.execute("SELECT COUNT(*) AS c FROM answer_cache").fetchone()["c"]
    return (
        "🩺 سلامت ربات LOGIX AI\n"
        "━━━━━━━━━━━━━━\n"
        f"✅ وضعیت: روشن و سالم\n"
        f"⏱ زمان روشن‌بودن: {fa_digits(uptime_min)} دقیقه\n"
        f"🤖 مدل‌ها: {fa_digits(len(models))} مدل"
        + (f" (⚠️ {fa_digits(len(broken))} کلید خوانده نمی‌شود)" if broken else " ✅")
        + "\n"
        f"📁 پروژه‌ها: {fa_digits(len(list_projects(1000)))}\n"
        f"⏰ یادآوری فعال: {fa_digits(reminders)}\n"
        f"⚡ پاسخ کش‌شده: {fa_digits(cached)}\n"
        f"💾 دیتابیس: {db_size}\n"
        f"💾 آخرین بکاپ: {get_setting('last_backup') or '—'}\n"
        "🔔 نگهبان مدل‌ها: "
        + ("روشن ✅" if get_setting("watchdog") != "off" else "خاموش ⛔")
        + "\n💾 بکاپ خودکار هفتگی: "
        + ("روشن ✅" if get_setting("auto_backup") == "on" else "خاموش")
    )


async def auto_backup_loop(bot) -> None:
    """هر هفته خودش فایل بکاپ را برای مالک می‌فرستد."""
    while True:
        await asyncio.sleep(3600)
        try:
            if get_setting("auto_backup") != "on":
                continue
            last = float(get_setting("auto_backup_at") or 0)
            if time.time() - last < 7 * 24 * 3600:
                continue
            data = make_backup_bytes()
            await bot.send_document(
                chat_id=ADMIN_ID,
                document=io.BytesIO(data),
                filename="logix-backup.db",
                caption="💾 بکاپ خودکار هفتگی LOGIX AI",
            )
            set_setting("auto_backup_at", str(time.time()))
            set_setting("last_backup", datetime.now().strftime("%Y-%m-%d %H:%M"))
        except Exception:
            logger.exception("Auto backup failed")


def is_safe_public_url(url: str) -> bool:
    host = (urlparse(url or "").hostname or "").lower()
    if host in ("localhost", "127.0.0.1", "::1"):
        return False
    return validate_base_url(url) is None


async def agent_team(prompt: str, progress=None) -> tuple[str, str]:
    """تیم حرفه‌ای ایجنت‌ها: مدیر، معمار، طراح، کدنویس، امنیت، تست و بازبین."""

    async def stage(text: str) -> None:
        if progress:
            try:
                await progress(text)
            except Exception:  # noqa: BLE001
                logger.debug("Agent progress update failed")

    model = active_model()
    if not model:
        raise AIError("اول از پنل مدیریت یک مدل اضافه کن.", status=400)

    async def ask(role: str, task: str) -> str:
        return await call_ai(
            model,
            [
                {"role": "system", "content": role},
                {"role": "user", "content": task},
            ],
        )

    await stage("👔 مدیر پروژه در حال تحلیل درخواست و تقسیم کار است...")
    plan = await ask(
        "مدیر ارشد پروژه نرم‌افزاری هستی. فارسی، دقیق و ساخت‌یافته بنویس.",
        "برای این درخواست سند ساخت بده: هدف، قابلیت‌های اصلی، فایل‌ها، "
        f"دیتابیس، دکمه‌ها و قدم‌های ساخت.\n\nدرخواست: {prompt}",
    )
    await stage("🏗️ معمار و 🎨 طراح رابط هم‌زمان در حال کارند...")
    architecture, design = await asyncio.gather(
        ask(
            "معمار نرم‌افزار هستی. فارسی و کوتاه بنویس.",
            f"بر اساس این برنامه، معماری فنی بده: ساختار کد، دیتابیس، "
            f"امنیت و کارایی.\n\n{plan}",
        ),
        ask(
            "طراح رابط کاربری تلگرام هستی. فارسی و کوتاه بنویس.",
            f"بر اساس این برنامه، طراحی پیام‌ها و دکمه‌های شیشه‌ای و "
            f"تجربه کاربری را بده.\n\n{plan}",
        ),
    )
    await stage("💻 کدنویس ارشد در حال ساخت پروژه کامل است...")
    draft = await ask(
        SYSTEM_PROMPT,
        f"درخواست: {prompt}\n\nبرنامه مدیر:\n{plan}\n\n"
        f"معماری:\n{architecture}\n\nطراحی رابط:\n{design}\n\n"
        "حالا پروژه کامل و حرفه‌ای را دقیقاً طبق این سندها بساز؛ "
        "همه فایل‌ها با نام واقعی داخل بلوک کد باشند.",
    )
    await stage("🧪 تست خودکار و 🛡️ بازبینی امنیتی در حال انجام است...")
    blocks = extract_code_blocks(draft)
    test_ok = True
    if blocks:
        test_ok, report = await asyncio.to_thread(test_all_blocks, blocks)
        if not test_ok:
            await stage("🔧 باگ پیدا شد؛ کدنویس در حال اصلاح است...")
            draft = await ask(
                SYSTEM_PROMPT,
                "این پاسخ در تست خودکار خطا داد:\n"
                f"{report}\n\nپاسخ قبلی:\n{draft[:12000]}\n\n"
                "نسخه کامل اصلاح‌شده را بده.",
            )
            blocks = extract_code_blocks(draft)
            if blocks:
                test_ok, _report = await asyncio.to_thread(test_all_blocks, blocks)
    security = await ask(
        "متخصص امنیت نرم‌افزار هستی. فارسی و کوتاه بنویس.",
        "این پروژه را از نظر امنیت بررسی کن و در حداکثر ۴ خط نتیجه را بگو "
        f"(نکته مهم یا تأیید امنیت):\n{draft[:8000]}",
    )
    await stage("🔍 بازبین نهایی در حال نمره‌دادن به پروژه است...")
    review = await ask(
        "بازبین ارشد کیفیت هستی. فارسی، کوتاه و صادقانه نظر بده.",
        "این پروژه ساخته شده است. اول یک نمره کیفیت از ۱۰۰ بده "
        "(به شکل: ⭐ نمره کیفیت: ۹۰ از ۱۰۰)، بعد در حداکثر ۴ خط بگو "
        f"چه ساخته شد و قدم بعدی کاربر چیست:\n{draft[:6000]}",
    )
    summary = (
        "🤖 تیم ایجنت‌ها پروژه را تحویل داد\n"
        "━━━━━━━━━━━━━━\n"
        f"👔 مدیر پروژه:\n{format_answer(plan)}\n\n"
        f"🏗️ معمار:\n{format_answer(architecture)}\n\n"
        f"🎨 طراح رابط:\n{format_answer(design)}\n\n"
        f"🧪 تست خودکار: {'✅ سالم' if test_ok else '⚠️ با هشدار تحویل شد'}\n\n"
        f"🛡️ امنیت:\n{format_answer(security)}\n\n"
        f"🔍 بازبین نهایی:\n{format_answer(review)}"
    )
    return summary, draft


async def build_website(prompt: str) -> str:
    """از یک جمله، یک سایت کامل تک‌فایل HTML می‌سازد."""
    model = active_model()
    if not model:
        raise AIError("اول از پنل مدیریت یک مدل اضافه کن.", status=400)
    answer = await call_ai(
        model,
        [
            {
                "role": "system",
                "content": "طراح و برنامه‌نویس وب حرفه‌ای هستی. فقط کد بده.",
            },
            {
                "role": "user",
                "content": "یک سایت کامل و زیبا به صورت یک فایل HTML تنها بساز "
                "(CSS و JavaScript داخل همان فایل، راست‌چین و فارسی، واکنش‌گرا "
                "برای موبایل، رنگ‌بندی شیک و مدرن، بدون نیاز به اینترنت).\n"
                f"موضوع سایت: {prompt}\n"
                "فقط یک بلوک کد html بده و هیچ توضیحی ننویس.",
            },
        ],
    )
    blocks = extract_code_blocks(answer)
    for lang, code in blocks:
        if lang.lower() in ("html", "") and "<html" in code.lower():
            return code
    if "<html" in answer.lower():
        return answer[
            answer.lower().index("<!doctype")
            if "<!doctype" in answer.lower()
            else answer.lower().index("<html") :
        ]
    raise AIError("مدل سایت معتبر نساخت؛ دوباره تلاش کن.", status=502)


async def github_push_project(project) -> str:
    """فایل‌های پروژه را داخل ریپازیتوری GitHub کاربر ذخیره می‌کند."""
    token = decrypt_secret(get_setting("github_token") or "")
    repo = (get_setting("github_repo") or "").strip()
    if not token or "/" not in repo:
        raise AIError(
            "اول از بخش قابلیت‌ها ← اتصال GitHub، توکن و ریپازیتوری را تنظیم کن.",
            status=400,
        )
    files = project_files(project)
    if not files:
        raise AIError("این پروژه فایلی ندارد.", status=400)
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }
    pushed = []
    async with httpx.AsyncClient(timeout=60, trust_env=False) as client:
        for item in files:
            name = item.get("filename") or "code.txt"
            content = item.get("code") or ""
            url = f"https://api.github.com/repos/{repo}/contents/{quote(name)}"
            sha = None
            existing = await client.get(url, headers=headers)
            if existing.status_code == 200:
                sha = existing.json().get("sha")
            payload = {
                "message": f"LOGIX AI: {project['title']}",
                "content": base64.b64encode(content.encode()).decode(),
            }
            if sha:
                payload["sha"] = sha
            resp = await client.put(url, headers=headers, json=payload)
            if resp.status_code not in (200, 201):
                raise AIError(
                    f"GitHub خطا داد ({resp.status_code}): {resp.text[:200]}",
                    status=resp.status_code,
                )
            pushed.append(name)
    return (
        f"🐙 پروژه به GitHub ارسال شد\n━━━━━━━━━━━━━━\n"
        f"📦 ریپازیتوری: {repo}\n"
        f"📁 فایل‌ها: {fa_digits(len(pushed))} فایل\n"
        + "\n".join(f"▫️ {name}" for name in pushed)
        + f"\n\n🌐 مشاهده (https://github.com/{repo})"
    )


async def deploy_prepare(project, bot_token: str) -> str:
    """ربات پروژه را در تلگرام آماده انتشار می‌کند: بررسی توکن و تنظیم پروفایل."""
    base = f"https://api.telegram.org/bot{bot_token}"
    async with httpx.AsyncClient(timeout=30, trust_env=False) as client:
        me = await client.get(f"{base}/getMe")
        data = (
            me.json()
            if me.headers.get("content-type", "").startswith("application/json")
            else {}
        )
        if not data.get("ok"):
            raise AIError("توکن ربات معتبر نیست؛ از BotFather دوباره بگیر.", status=400)
        username = data["result"].get("username", "")
        await client.post(
            f"{base}/setMyCommands",
            json={
                "commands": [
                    {"command": "start", "description": "شروع ربات"},
                    {"command": "help", "description": "راهنما"},
                ]
            },
        )
        await client.post(
            f"{base}/setMyDescription",
            json={"description": f"🤖 {project['title']} — ساخته‌شده با LOGIX AI ✨"},
        )
        await client.post(
            f"{base}/setMyShortDescription",
            json={"short_description": f"🤖 {project['title']}"[:120]},
        )
    return (
        "🚀 ربات آماده انتشار شد\n"
        "━━━━━━━━━━━━━━\n"
        f"🤖 ربات: @{username}\n"
        "✅ توکن بررسی شد و پروفایل و دستورهای ربات تنظیم شد.\n\n"
        "📌 قدم آخر: زیپ همین پروژه را در Wispbyte آپلود کن، توکن و آیدی "
        "خودت را در main.py بگذار و سرور را روشن کن؛ رباتت آنلاین می‌شود."
    )


async def reminder_loop(bot) -> None:
    """هر ۳۰ ثانیه یادآوری‌های رسیده را می‌فرستد."""
    while True:
        try:
            now = time.time()
            with db() as conn:
                due = conn.execute(
                    "SELECT * FROM reminders WHERE done = 0 AND remind_at <= ?",
                    (now,),
                ).fetchall()
                for row in due:
                    conn.execute(
                        "UPDATE reminders SET done = 1 WHERE id = ?", (row["id"],)
                    )
            for row in due:
                await bot.send_message(ADMIN_ID, f"⏰ یادآوری:\n\n{row['text']}")
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Reminder loop failed")
        await asyncio.sleep(30)


async def watchdog_loop(bot) -> None:
    """هر ۶ ساعت مدل‌ها را تست می‌کند و خرابی جدید را خبر می‌دهد."""
    await asyncio.sleep(600)
    while True:
        try:
            if get_setting("watchdog") != "off":
                for model in list_models():
                    ok, _report = await test_model_connection(model)
                    key = f"watchdog_ok_{model['id']}"
                    previous = get_setting(key)
                    set_setting(key, "1" if ok else "0")
                    if not ok and previous != "0":
                        await bot.send_message(
                            ADMIN_ID,
                            f"🔔 نگهبان مدل‌ها\n\n⚠️ مدل «{model['name']}» "
                            f"({model['model_id']}) الان پاسخ نمی‌دهد.\n"
                            "از پنل مدیریت تستش کن؛ تا درست شدنش ربات از "
                            "مدل‌های دیگر استفاده می‌کند.",
                        )
                    elif ok and previous == "0":
                        await bot.send_message(
                            ADMIN_ID,
                            f"🔔 نگهبان مدل‌ها\n\n✅ مدل «{model['name']}» "
                            "دوباره سالم شد.",
                        )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Watchdog loop failed")
        await asyncio.sleep(6 * 3600)


def _callback_id(data: str) -> int:
    """شناسه عددی انتهای کال‌بک را امن می‌خواند؛ نامعتبر یعنی صفر."""
    try:
        return max(int(data.rsplit(":", 1)[-1]), 0)
    except (ValueError, IndexError):
        return 0


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update):
        return await deny(update)
    query = update.callback_query
    data = query.data or ""
    await query.answer()

    try:
        if data == "menu":
            await show_menu(update, context)

        elif data == "features":
            context.user_data.pop("flow", None)
            await query.edit_message_text(features_text(), reply_markup=features_kb())

        elif data.startswith("mode:"):
            mode = data.split(":", 1)[1]
            context.user_data["mode"] = mode
            context.user_data.pop("flow", None)
            prompts = {
                "write": "💻 چه کدی برایت بنویسم؟\n\n"
                "به زبان ساده بگو برنامه یا رباتت قرار است چه کاری انجام دهد.\n"
                "مثال: «یک ربات تلگرامی پایتون بساز که هر روز قیمت دلار را بفرستد»",
                "debug": "🐞 کدت را بفرست تا تست و اصلاحش کنم.\n\n"
                "می‌توانی کد را همین‌جا پیست کنی یا فایلش را ارسال کنی.",
                "chat": "💬 سؤال کدنویسی‌ات را بپرس.",
                "file": "📎 فایلت را بفرست؛ هر فرمتی باشد قبول است.\n\n"
                "اگر توضیحی داری، زیر فایل (کپشن) بنویس.",
            }
            await query.edit_message_text(
                prompts.get(mode, prompts["chat"]),
                reply_markup=InlineKeyboardMarkup(
                    [[btn("🏠 منوی اصلی", "menu", "primary")]]
                ),
            )

        elif data == "admin":
            context.user_data.pop("flow", None)
            await query.edit_message_text(admin_text(), reply_markup=admin_kb())

        elif data == "models":
            context.user_data.pop("flow", None)
            models = list_models()
            text = (
                "🤖 مدل‌های من\n━━━━━━━━━━━━━━\n"
                + (
                    "\n".join(
                        f"{'✅' if m['is_active'] else '▫️'} {m['name']} | {m['model_id']}"
                        for m in models
                    )
                    if models
                    else "هنوز مدلی اضافه نشده است."
                )
                + "\n\nروی هر مدل بزن تا ویرایش، تست، فعال یا حذفش کنی 👇"
            )
            await query.edit_message_text(text, reply_markup=models_kb())

        elif data == "model:add":
            await start_add_model(query, context)

        elif data.startswith("provider:"):
            key = data.split(":", 1)[1]
            name, url = PROVIDERS.get(key, PROVIDERS["custom"])
            flow = {
                "step": "name",
                "provider_key": key,
                "provider": name,
                "base_url": url,
            }
            context.user_data["flow"] = flow
            await query.edit_message_text(
                f"➕ افزودن مدل از {name}\n━━━━━━━━━━━━━━\n"
                "۱) یک اسم برای این مدل بنویس و بفرست.\n"
                "مثال: مدل اصلی من",
                reply_markup=InlineKeyboardMarkup(
                    [[btn("❌ انصراف", "admin", "danger")]]
                ),
            )

        elif data == "model:retest_pending":
            await finish_add_model(update, context)

        elif data == "model:save_pending":
            await finish_add_model(update, context, save_anyway=True)

        elif data == "model:test_active":
            model = active_model()
            if not model:
                await query.edit_message_text(
                    "⚠️ هنوز مدلی اضافه نشده است.", reply_markup=admin_kb()
                )
            else:
                await query.edit_message_text(f"🧪 در حال تست مدل «{model['name']}»...")
                ok, report = await test_model_connection(model)
                await query.edit_message_text(
                    f"🤖 {model['name']} | {model['model_id']}\n\n{report}",
                    reply_markup=model_detail_kb(model["id"]),
                    link_preview_options=NO_PREVIEW,
                )

        elif data == "model:delete_list":
            if not list_models():
                await query.edit_message_text(
                    "⚠️ مدلی برای حذف وجود ندارد.", reply_markup=admin_kb()
                )
            else:
                await query.edit_message_text(
                    "🗑 کدام مدل حذف شود؟", reply_markup=models_kb(action="delete")
                )

        elif data.startswith("model:editfield:"):
            parts = data.split(":")
            model_id = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
            field = parts[3] if len(parts) > 3 else ""
            model = get_model(model_id)
            if not model or field not in EDIT_FIELD_INFO:
                await query.edit_message_text(
                    "⚠️ این مدل پیدا نشد.", reply_markup=models_kb()
                )
            elif field == "provider":
                rows, row = [], []
                for key, (name, _url) in PROVIDERS.items():
                    row.append(
                        btn(
                            name,
                            f"model:setprovider:{model_id}:{key}",
                            "success" if key == "custom" else "primary",
                        )
                    )
                    if len(row) == 2:
                        rows.append(row)
                        row = []
                if row:
                    rows.append(row)
                rows.append(
                    [btn("↩️ برگشت به ویرایش", f"model:edit:{model_id}", "danger")]
                )
                await query.edit_message_text(
                    "🏢 سرویس‌دهنده جدید مدل را انتخاب کن:\n\n"
                    "با انتخاب هر سایت، آدرس API مدل هم خودکار آدرس همان سایت می‌شود؛ "
                    "«سایت دیگر» آدرس فعلی را نگه می‌دارد تا خودت عوضش کنی.",
                    reply_markup=InlineKeyboardMarkup(rows),
                )
            else:
                label, prompt = EDIT_FIELD_INFO[field]
                current = (
                    mask_key(model["api_key"])
                    if field == "api_key"
                    else str(model.get(field, ""))
                )
                context.user_data["flow"] = {
                    "step": "edit_field",
                    "model_id": model_id,
                    "field": field,
                }
                await query.edit_message_text(
                    f"{label}\n━━━━━━━━━━━━━━\nمقدار فعلی: {current}\n\n{prompt}",
                    reply_markup=InlineKeyboardMarkup(
                        [[btn("❌ انصراف", f"model:edit:{model_id}", "danger")]]
                    ),
                )

        elif data.startswith("model:setprovider:"):
            parts = data.split(":")
            model_id = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
            key = parts[3] if len(parts) > 3 else "custom"
            model = get_model(model_id)
            if not model:
                await query.edit_message_text(
                    "⚠️ این مدل پیدا نشد.", reply_markup=models_kb()
                )
            else:
                name, url = PROVIDERS.get(key, PROVIDERS["custom"])
                update_model_field(model_id, "provider", name)
                if url:
                    update_model_field(model_id, "base_url", url)
                model = get_model(model_id)
                await query.edit_message_text(
                    f"✅ سرویس‌دهنده مدل به «{name}» تغییر کرد.\n\n"
                    + edit_model_text(model),
                    reply_markup=edit_model_kb(model_id),
                )

        elif data.startswith("model:edit:"):
            context.user_data.pop("flow", None)
            model = get_model(_callback_id(data))
            if model:
                await query.edit_message_text(
                    edit_model_text(model), reply_markup=edit_model_kb(model["id"])
                )
            else:
                await query.edit_message_text(
                    "⚠️ این مدل پیدا نشد.", reply_markup=models_kb()
                )

        elif data.startswith("model:view:"):
            model = get_model(_callback_id(data))
            if model:
                await query.edit_message_text(
                    model_detail_text(model), reply_markup=model_detail_kb(model["id"])
                )
            else:
                await query.edit_message_text(
                    "⚠️ این مدل پیدا نشد.", reply_markup=models_kb()
                )

        elif data.startswith("model:test:"):
            model = get_model(_callback_id(data))
            if not model:
                await query.edit_message_text(
                    "⚠️ این مدل پیدا نشد.", reply_markup=models_kb()
                )
            else:
                await query.edit_message_text(f"🧪 در حال تست مدل «{model['name']}»...")
                _ok, report = await test_model_connection(model)
                await query.edit_message_text(
                    f"🤖 {model['name']} | {model['model_id']}\n\n{report}",
                    reply_markup=model_detail_kb(model["id"]),
                    link_preview_options=NO_PREVIEW,
                )

        elif data.startswith("model:activate:"):
            model_id = _callback_id(data)
            activate_model(model_id)
            model = get_model(model_id)
            await query.edit_message_text(
                f"✅ مدل «{model['name']}» فعال شد و از این به بعد پاسخ‌ها با همین مدل است.",
                reply_markup=model_detail_kb(model_id),
            )

        elif data.startswith("model:delete_confirm:"):
            model_id = _callback_id(data)
            model = get_model(model_id)
            name = model["name"] if model else ""
            delete_model(model_id)
            await query.edit_message_text(
                f"🗑 مدل «{name}» حذف شد.",
                reply_markup=models_kb() if list_models() else admin_kb(),
            )

        elif data.startswith("model:delete:"):
            model_id = _callback_id(data)
            model = get_model(model_id)
            if not model:
                await query.edit_message_text(
                    "⚠️ این مدل پیدا نشد.", reply_markup=models_kb()
                )
            else:
                await query.edit_message_text(
                    f"⚠️ مطمئنی مدل «{model['name']}» حذف شود؟\n"
                    "کلید API آن هم از ربات پاک می‌شود.",
                    reply_markup=InlineKeyboardMarkup(
                        [
                            [
                                btn(
                                    "🗑 بله، حذف کن",
                                    f"model:delete_confirm:{model_id}",
                                    "danger",
                                ),
                                btn("↩️ نه، برگرد", f"model:view:{model_id}", "success"),
                            ]
                        ]
                    ),
                )

        elif data.startswith("project:versions:"):
            root_id = _callback_id(data)
            versions = project_versions(root_id)
            if not versions:
                await query.edit_message_text(
                    "⚠️ این پروژه پیدا نشد.", reply_markup=projects_kb()
                )
            else:
                rows = [
                    [
                        btn(
                            f"🗂 نسخه {v['version']} | {v['created_at']}",
                            f"project:view:{v['id']}",
                            "success" if v is versions[-1] else "primary",
                        )
                    ]
                    for v in versions
                ]
                rows.append(
                    [
                        btn("📁 همه پروژه‌ها", "projects", "primary"),
                        btn("🏠 منوی اصلی", "menu", "primary"),
                    ]
                )
                await query.edit_message_text(
                    f"🗂 نسخه‌های «{versions[0]['title']}»\n"
                    "روی هر نسخه بزن تا ببینی یا دانلودش کنی 👇",
                    reply_markup=InlineKeyboardMarkup(rows),
                )

        elif data == "backup":
            data_bytes = await asyncio.to_thread(make_backup_bytes)
            stamp = datetime.now().strftime("%Y%m%d-%H%M")
            await query.message.chat.send_document(
                document=io.BytesIO(data_bytes),
                filename=f"logix-backup-{stamp}.db",
                caption=(
                    "💾 بکاپ دیتابیس LOGIX AI\n"
                    "مدل‌ها، پروژه‌ها و آمار داخل این فایل است و کلیدهای API "
                    "به صورت رمزنگاری‌شده ذخیره شده‌اند؛ با این حال فایل را "
                    "جای امن نگه دار و برای کسی نفرست.\n"
                    "برای بازگردانی، از پنل مدیریت دکمه «📥 افزودن بکاپ» را بزن و همین فایل را بفرست."
                ),
            )

        elif data == "backup:restore_start":
            context.user_data["flow"] = {"step": "awaiting_backup"}
            await query.edit_message_text(
                "📥 افزودن بکاپ\n━━━━━━━━━━━━━━\n"
                "فایل بکاپی که قبلاً از ربات گرفتی (با پسوند .db) را همین‌جا "
                "به صورت فایل بفرست.\n\n"
                "⚠️ بعد از تأیید تو، مدل‌ها، پروژه‌ها، حافظه و آمار فعلی با "
                "محتوای بکاپ جایگزین می‌شوند.",
                reply_markup=InlineKeyboardMarkup(
                    [[btn("❌ انصراف", "admin", "danger")]]
                ),
            )

        elif data == "backup:restore_confirm":
            pending = context.user_data.pop("pending_restore", None)
            if not pending:
                await query.edit_message_text(
                    "⚠️ فایل بکاپی در انتظار نیست؛ آن را دوباره بفرست.",
                    reply_markup=admin_kb(),
                )
            else:
                ok, message = await asyncio.to_thread(restore_database, pending)
                await query.edit_message_text(
                    ("✅ " if ok else "❌ ") + message, reply_markup=admin_kb()
                )

        elif data == "backup:restore_cancel":
            context.user_data.pop("pending_restore", None)
            await query.edit_message_text(
                "↩️ بازگردانی لغو شد؛ دیتابیس فعلی دست نخورده ماند.",
                reply_markup=admin_kb(),
            )

        elif data == "templates":
            context.user_data.pop("flow", None)
            context.user_data.pop("template_flow", None)
            await query.edit_message_text(templates_text(), reply_markup=templates_kb())

        elif data.startswith("template:start:"):
            key = data.rsplit(":", 1)[1]
            if key not in TEMPLATES:
                await query.edit_message_text(
                    templates_text(), reply_markup=templates_kb()
                )
            else:
                flow = start_template_flow(key)
                context.user_data["template_flow"] = flow
                text, kb = template_question_view(flow)
                await query.edit_message_text(text, reply_markup=kb)

        elif data.startswith("template:answer:"):
            flow = context.user_data.get("template_flow")
            question = current_template_question(flow) if flow else None
            if not flow or not question or not question[3]:
                await query.edit_message_text(
                    templates_text(), reply_markup=templates_kb()
                )
            else:
                index = _callback_id(data)
                value = question[3][index] if 0 <= index < len(question[3]) else ""
                if answer_template(flow, value):
                    text, kb = template_summary_view(flow)
                else:
                    text, kb = template_question_view(flow)
                await query.edit_message_text(text, reply_markup=kb)

        elif data == "template:build":
            flow = context.user_data.pop("template_flow", None)
            if not flow:
                await query.edit_message_text(
                    templates_text(), reply_markup=templates_kb()
                )
            else:
                template = TEMPLATES[flow["template"]]
                name = flow["answers"].get("name", "")
                context.user_data["mode"] = "write"
                await process_ai_request(
                    update,
                    context,
                    build_template_prompt(flow),
                    "write",
                    project_title=f"{template['title']} {name}".strip()[:60],
                    history_prompt=f"ساخت {template['title']} {name}".strip(),
                )

        elif data == "stats":
            context.user_data.pop("flow", None)
            await query.edit_message_text(
                stats_text(),
                reply_markup=InlineKeyboardMarkup(
                    [
                        [
                            btn("👑 پنل مدیریت", "admin", "primary"),
                            btn("🏠 منوی اصلی", "menu", "success"),
                        ]
                    ]
                ),
            )

        elif data == "projects":
            context.user_data.pop("flow", None)
            await query.edit_message_text(projects_text(), reply_markup=projects_kb())

        elif data.startswith("project:view:"):
            project = get_project(_callback_id(data))
            if project:
                await query.edit_message_text(
                    project_detail_text(project),
                    reply_markup=project_detail_kb(project["id"]),
                )
            else:
                await query.edit_message_text(
                    "⚠️ این پروژه پیدا نشد.", reply_markup=projects_kb()
                )

        elif data.startswith("project:download:"):
            project = get_project(_callback_id(data))
            if not project:
                await query.edit_message_text(
                    "⚠️ این پروژه پیدا نشد.", reply_markup=projects_kb()
                )
            else:
                for item in project_files(project):
                    await query.message.chat.send_document(
                        document=io.BytesIO((item.get("code") or "").encode("utf-8")),
                        filename=item.get("filename") or "code.txt",
                        caption=f"💻 {item.get('filename')} | {project['title'][:60]}",
                    )

        elif data.startswith("project:zip:"):
            project = get_project(_callback_id(data))
            if not project:
                await query.edit_message_text(
                    "⚠️ این پروژه پیدا نشد.", reply_markup=projects_kb()
                )
            else:
                await query.message.chat.send_document(
                    document=io.BytesIO(make_project_zip(project)),
                    filename=f"logix-project-{project['id']}.zip",
                    caption=f"🗜 {project['title'][:80]}",
                )

        elif data.startswith("project:delete_confirm:"):
            project_id = _callback_id(data)
            project = get_project(project_id)
            title = project["title"] if project else ""
            delete_project(project_id)
            await query.edit_message_text(
                f"🗑 پروژه «{title}» حذف شد.", reply_markup=projects_kb()
            )

        elif data.startswith("project:delete:"):
            project = get_project(_callback_id(data))
            if not project:
                await query.edit_message_text(
                    "⚠️ این پروژه پیدا نشد.", reply_markup=projects_kb()
                )
            else:
                family = len(project_versions(project_root_id(project)))
                extra = (
                    f"\nهر {family} نسخه آن هم حذف می‌شود."
                    if project["parent_id"] is None and family > 1
                    else ""
                )
                await query.edit_message_text(
                    f"⚠️ مطمئنی پروژه «{project['title']}» حذف شود؟{extra}",
                    reply_markup=InlineKeyboardMarkup(
                        [
                            [
                                btn(
                                    "🗑 بله، حذف کن",
                                    f"project:delete_confirm:{project['id']}",
                                    "danger",
                                ),
                                btn(
                                    "↩️ نه، برگرد",
                                    f"project:view:{project['id']}",
                                    "success",
                                ),
                            ]
                        ]
                    ),
                )

        elif data == "agents":
            context.user_data["flow"] = {"step": "agents_prompt"}
            await query.edit_message_text(
                "🤖 تیم ایجنت‌های هوش مصنوعی\n━━━━━━━━━━━━━━\n"
                "چه پروژه‌ای می‌خواهی؟ بگو تا تیم حرفه‌ای شروع کند:\n"
                "👔 مدیر پروژه کار را تقسیم می‌کند\n"
                "🏗️ معمار و 🎨 طراح هم‌زمان کار می‌کنند\n"
                "💻 کدنویس ارشد پروژه را می‌سازد\n"
                "🧪 تست خودکار و 🛡️ بازبینی امنیتی\n"
                "🔍 بازبین نهایی نمره کیفیت می‌دهد",
                reply_markup=InlineKeyboardMarkup(
                    [[btn("❌ انصراف", "features", "danger")]]
                ),
            )

        elif data == "website":
            context.user_data["flow"] = {"step": "website_prompt"}
            await query.edit_message_text(
                "🌐 ساخت سایت از یک جمله\n━━━━━━━━━━━━━━\n"
                "بگو چه سایتی می‌خواهی؛ مثلاً:\n"
                "«سایت فروش کفش با صفحه محصولات و سبد خرید»\n\n"
                "سایت کامل را به صورت فایل آماده تحویل می‌گیری.",
                reply_markup=InlineKeyboardMarkup(
                    [[btn("❌ انصراف", "features", "danger")]]
                ),
            )

        elif data == "voicechat:toggle":
            new_value = "off" if get_setting("voice_chat") == "on" else "on"
            set_setting("voice_chat", new_value)
            if new_value == "on":
                set_setting("voice_reply", "on")
            await query.edit_message_text(
                "🎙️ مکالمه صوتی "
                + (
                    "روشن شد؛ ویس بفرست تا متن صدایت را بفهمم و با ویس فارسی جواب بدهم."
                    if new_value == "on"
                    else "خاموش شد."
                )
                + "\n\n"
                + features_text(),
                reply_markup=features_kb(),
            )

        elif data == "github":
            repo = get_setting("github_repo") or ""
            has_token = bool(get_setting("github_token"))
            context.user_data["flow"] = {"step": "github_token"}
            await query.edit_message_text(
                "🐙 اتصال به GitHub\n━━━━━━━━━━━━━━\n"
                + (
                    f"✅ متصل است به: {repo}\nبرای تغییر، توکن جدید بفرست.\n\n"
                    if has_token and repo
                    else ""
                )
                + "توکن GitHub را بفرست (از GitHub ← Settings ← "
                "Developer settings ← Personal access tokens).\n"
                "🔐 توکن رمزنگاری‌شده ذخیره و پیامت بلافاصله پاک می‌شود.",
                reply_markup=InlineKeyboardMarkup(
                    [[btn("❌ انصراف", "features", "danger")]]
                ),
            )

        elif data.startswith("project:deploy:"):
            project_id = int(data.rsplit(":", 1)[1])
            context.user_data["flow"] = {
                "step": "deploy_token",
                "project_id": project_id,
            }
            await query.edit_message_text(
                "🚀 آماده‌سازی انتشار\n━━━━━━━━━━━━━━\n"
                "توکن رباتی را که از BotFather گرفته‌ای بفرست تا بررسی کنم "
                "و پروفایل و دستورهایش را تنظیم کنم.\n"
                "🔐 پیام حاوی توکن بلافاصله پاک می‌شود و توکن ذخیره نمی‌شود.",
                reply_markup=InlineKeyboardMarkup(
                    [[btn("❌ انصراف", "projects", "danger")]]
                ),
            )

        elif data.startswith("project:github:"):
            project_id = int(data.rsplit(":", 1)[1])
            project = get_project(project_id)
            await query.edit_message_text("🐙 در حال ارسال پروژه به GitHub...")
            try:
                result = await github_push_project(project)
            except Exception as exc:  # noqa: BLE001
                await query.edit_message_text(
                    f"❌ ارسال به GitHub ناموفق بود: {exc}",
                    reply_markup=project_detail_kb(project_id),
                )
            else:
                await query.edit_message_text(
                    result, reply_markup=project_detail_kb(project_id)
                )

        elif data == "dashboard":
            await query.edit_message_text(
                dashboard_text(),
                reply_markup=InlineKeyboardMarkup(
                    [
                        [btn("📊 آمار کامل مصرف", "stats", "success")],
                        [btn("👑 پنل مدیریت", "admin", "primary")],
                    ]
                ),
            )

        elif data == "cache:clear":
            with db() as conn:
                conn.execute("DELETE FROM answer_cache")
            await query.edit_message_text(
                "🧹 حافظه سریع (کش پاسخ‌ها) پاک شد.\n\n" + admin_text(),
                reply_markup=admin_kb(),
            )

        elif data == "health":
            await query.edit_message_text(
                health_text(),
                reply_markup=InlineKeyboardMarkup(
                    [[btn("👑 پنل مدیریت", "admin", "primary")]]
                ),
            )

        elif data == "autobackup:toggle":
            new_value = "off" if get_setting("auto_backup") == "on" else "on"
            set_setting("auto_backup", new_value)
            if new_value == "on":
                set_setting("auto_backup_at", str(time.time()))
            await query.edit_message_text(
                "💾 بکاپ خودکار هفتگی "
                + (
                    "روشن شد؛ هر هفته خودش فایل بکاپ را برایت می‌فرستد."
                    if new_value == "on"
                    else "خاموش شد."
                )
                + "\n\n"
                + admin_text(),
                reply_markup=admin_kb(),
            )

        elif data == "voice:toggle":
            new_value = "off" if get_setting("voice_reply") == "on" else "on"
            set_setting("voice_reply", new_value)
            await query.edit_message_text(
                "🎙️ پاسخ صوتی "
                + (
                    "روشن شد؛ از این به بعد کنار هر پاسخ، ویس فارسی آن را هم می‌فرستم."
                    if new_value == "on"
                    else "خاموش شد."
                )
                + "\n\n"
                + features_text(),
                reply_markup=features_kb(),
            )

        elif data == "pdf:last":
            answer = context.user_data.get("last_answer") or ""
            if not answer:
                await query.edit_message_text(
                    "📄 هنوز پاسخی نداده‌ام که PDF کنم؛ اول یک سؤال بپرس.",
                    reply_markup=features_kb(),
                )
            else:
                await query.edit_message_text("📄 در حال ساخت PDF...")
                try:
                    pdf = await make_pdf(
                        context.user_data.get("last_title") or "LOGIX AI", answer
                    )
                except Exception as exc:  # noqa: BLE001
                    await query.edit_message_text(
                        f"❌ ساخت PDF ناموفق بود: {exc}",
                        reply_markup=features_kb(),
                    )
                else:
                    await query.message.chat.send_document(
                        document=io.BytesIO(pdf),
                        filename="logix-answer.pdf",
                        caption="📄 خروجی PDF آخرین پاسخ",
                    )
                    await query.edit_message_text(
                        features_text(), reply_markup=features_kb()
                    )

        elif data == "memories":
            context.user_data.pop("flow", None)
            await query.edit_message_text(memories_text(), reply_markup=memories_kb())

        elif data.startswith("memory:delete:"):
            delete_memory(_callback_id(data))
            await query.edit_message_text(memories_text(), reply_markup=memories_kb())

        elif data == "reminders":
            context.user_data.pop("flow", None)
            await query.edit_message_text(reminders_text(), reply_markup=reminders_kb())

        elif data.startswith("reminder:delete:"):
            delete_reminder(_callback_id(data))
            await query.edit_message_text(reminders_text(), reply_markup=reminders_kb())

        elif data == "websearch":
            context.user_data["flow"] = {"step": "web_search"}
            await query.edit_message_text(
                "🌐 جستجوی وب\n━━━━━━━━━━━━━━\n"
                "سؤالت را بفرست؛ اول در اینترنت جستجو می‌کنم و بعد با منبع جواب می‌دهم.\n\n"
                "مثال: «آخرین نسخه پایتون چنده؟» یا «قیمت امروز دلار»",
                reply_markup=InlineKeyboardMarkup(
                    [[btn("❌ انصراف", "menu", "danger")]]
                ),
            )

        elif data == "imagegen":
            context.user_data["flow"] = {"step": "image_prompt"}
            await query.edit_message_text(
                "🎨 ساخت عکس\n━━━━━━━━━━━━━━\n"
                "توضیح عکسی که می‌خواهی را بفرست.\n"
                "مثال: «یک ربات بامزه که پشت کامپیوتر کد می‌نویسد، نور بنفش»\n\n"
                "اگر سایتت مدل ساخت عکس نداشته باشد، خطا را واضح می‌گویم؛ "
                "نام مدل عکس از پنل مدیریت قابل تنظیم است.",
                reply_markup=InlineKeyboardMarkup(
                    [[btn("❌ انصراف", "menu", "danger")]]
                ),
            )

        elif data == "imagegen:model":
            current = get_setting("image_model").strip()
            await query.edit_message_text(
                "🎨 مدل ساخت عکس\n━━━━━━━━━━━━━━\n"
                + (
                    f"مدل فعلی: {current}\n\n"
                    if current
                    else "هنوز مدل ساخت عکسی انتخاب نشده است.\n\n"
                )
                + "دکمه «🔍 تشخیص خودکار» را بزن تا خودم سایت‌هایی که اضافه "
                "کرده‌ای را بگردم و بگویم کدام مدل‌ها عکس می‌سازند.",
                reply_markup=InlineKeyboardMarkup(
                    [
                        [btn("🔍 تشخیص خودکار مدل‌های عکس", "imagegen:scan", "success")],
                        [btn("✏️ وارد کردن دستی نام مدل", "imagegen:manual", "primary")],
                        [btn("👑 پنل مدیریت", "admin", "primary")],
                    ]
                ),
            )

        elif data == "imagegen:manual":
            current = get_setting("image_model").strip() or "gpt-image-1"
            context.user_data["flow"] = {"step": "image_model"}
            await query.edit_message_text(
                "🎨 مدل ساخت عکس\n━━━━━━━━━━━━━━\n"
                f"مدل فعلی: {current}\n\n"
                "نام دقیق مدل ساخت عکس سایتت را بفرست.\n"
                "مثال: gpt-image-1 یا dall-e-3 یا flux",
                reply_markup=InlineKeyboardMarkup(
                    [[btn("❌ انصراف", "admin", "danger")]]
                ),
            )

        elif data == "imagegen:scan":
            await query.edit_message_text(
                "🔍 در حال گشتن سایت‌هایت برای پیدا کردن مدل‌های ساخت عکس..."
            )
            found, errors = await scan_image_models()
            context.user_data["image_candidates"] = found
            if found:
                rows = [
                    [
                        btn(
                            f"🎨 {item['image_model']} ({item['provider']})",
                            f"imagegen:pick:{i}",
                            "success",
                        )
                    ]
                    for i, item in enumerate(found[:20])
                ]
                rows.append([btn("👑 پنل مدیریت", "admin", "primary")])
                text = (
                    "🎨 مدل‌های ساخت عکس پیدا شد\n━━━━━━━━━━━━━━\n"
                    "🤖 مدل‌های خود ربات:\n"
                    + added_models_image_report()
                    + "\n\n🔍 مدل‌های تصویری سایت‌ها:\n"
                    + "\n".join(
                        f"✅ {item['image_model']} — سایت {item['provider']}"
                        for item in found[:20]
                    )
                    + "\n\nروی مدلی که می‌خواهی بزن تا مدل ساخت عکس ربات شود 👇"
                )
                await query.edit_message_text(
                    text, reply_markup=InlineKeyboardMarkup(rows)
                )
            else:
                error_text = (
                    "\n\n⚠️ بعضی سایت‌ها فهرست مدل ندادند:\n" + "\n".join(errors[:3])
                    if errors
                    else ""
                )
                await query.edit_message_text(
                    "🎨 مدل ساخت عکس\n━━━━━━━━━━━━━━\n"
                    "🤖 مدل‌های خود ربات:\n"
                    + added_models_image_report()
                    + "\n\nدر سایت‌هایی که اضافه کرده‌ای مدل ساخت عکسی پیدا نشد؛ "
                    "یعنی این سایت‌ها یا مدل عکس ندارند یا فهرست مدل‌هایشان "
                    "را نشان نمی‌دهند." + error_text,
                    reply_markup=InlineKeyboardMarkup(
                        [
                            [
                                btn(
                                    "✏️ وارد کردن دستی نام مدل",
                                    "imagegen:manual",
                                    "primary",
                                )
                            ],
                            [btn("👑 پنل مدیریت", "admin", "primary")],
                        ]
                    ),
                )

        elif data.startswith("imagegen:pick:"):
            candidates = context.user_data.get("image_candidates") or []
            index = _callback_id(data)
            if index >= len(candidates):
                await query.edit_message_text(
                    "⚠️ این مدل دیگر در دسترس نیست؛ دوباره تشخیص خودکار را بزن.",
                    reply_markup=admin_kb(),
                )
            else:
                chosen = candidates[index]
                set_setting("image_model", chosen["image_model"])
                set_setting("image_model_db_id", str(chosen["db_id"]))
                await query.edit_message_text(
                    f"✅ مدل ساخت عکس انتخاب شد:\n🎨 {chosen['image_model']} "
                    f"(سایت {chosen['provider']})\n\n"
                    "حالا از منوی اصلی دکمه «🎨 ساخت عکس» را بزن و توضیحت را بفرست.",
                    reply_markup=admin_kb(),
                )

        elif data == "watchdog:toggle":
            new_value = "off" if get_setting("watchdog") != "off" else "on"
            set_setting("watchdog", new_value)
            await query.edit_message_text(
                "🔔 نگهبان مدل‌ها "
                + (
                    "روشن شد؛ هر ۶ ساعت مدل‌ها را تست می‌کنم و اگر مدلی خراب شد خبرت می‌کنم."
                    if new_value == "on"
                    else "خاموش شد؛ دیگر مدل‌ها خودکار تست نمی‌شوند."
                )
                + "\n\n"
                + admin_text(),
                reply_markup=admin_kb(),
            )

        elif data.startswith("project:edit:"):
            project = get_project(_callback_id(data))
            if not project:
                await query.edit_message_text(
                    "⚠️ این پروژه پیدا نشد.", reply_markup=back_kb()
                )
            else:
                context.user_data["flow"] = {
                    "step": "project_edit",
                    "project_id": project["id"],
                }
                await query.edit_message_text(
                    f"✏️ ویرایش پروژه «{project['title']}»\n━━━━━━━━━━━━━━\n"
                    "بگو چه تغییری می‌خواهی؛ نسخه جدید پروژه را می‌سازم و تست می‌کنم.\n\n"
                    "مثال: «دکمه بازگشت به همه منوها اضافه کن»",
                    reply_markup=InlineKeyboardMarkup(
                        [
                            [
                                btn(
                                    "❌ انصراف",
                                    f"project:view:{project['id']}",
                                    "danger",
                                )
                            ]
                        ]
                    ),
                )

        elif data == "clear":
            clear_history(update.effective_user.id)
            await query.edit_message_text(
                "🧹 حافظه گفتگو پاک شد؛ از نو شروع می‌کنیم.",
                reply_markup=back_kb(),
            )

        elif data == "help":
            await query.edit_message_text(HELP_TEXT, reply_markup=back_kb())

        elif data == "cancel":
            task = context.user_data.get("active_task")
            if task and not task.done():
                task.cancel()
            else:
                context.user_data.pop("flow", None)
                await query.edit_message_text(
                    "❌ درخواست لغو شد.", reply_markup=back_kb()
                )

    except BadRequest as exc:
        if "not modified" not in str(exc).lower():
            logger.warning("Callback edit failed: %s", exc)


# ============================================================
# دریافت متن (مراحل افزودن مدل + درخواست کدنویسی)
# ============================================================
async def handle_flow_text(
    update: Update, context: ContextTypes.DEFAULT_TYPE, text: str
) -> bool:
    """اگر کاربر وسط مراحل افزودن مدل است، متن را همان‌جا مصرف می‌کند."""
    flow = context.user_data.get("flow")
    if not flow:
        return False
    step = flow.get("step")
    chat = update.effective_chat
    cancel_row = InlineKeyboardMarkup([[btn("❌ انصراف", "admin", "danger")]])

    if step == "agents_prompt":
        context.user_data.pop("flow", None)
        status = await chat.send_message(
            "🤖 تیم ایجنت‌ها شروع کرد...\n👔 مدیر پروژه در حال تحلیل است"
        )

        async def show_progress(stage_text: str) -> None:
            await status.edit_text(f"🤖 تیم ایجنت‌ها در حال کار است\n{stage_text}")

        try:
            summary, draft = await agent_team(text, progress=show_progress)
        except Exception as exc:  # noqa: BLE001
            await status.edit_text(
                f"❌ تیم ایجنت‌ها ناموفق بود: {exc}", reply_markup=back_kb()
            )
            return True
        await status.delete()
        for chunk in split_text(summary):
            await chat.send_message(chunk)
        files = ensure_project_files(
            code_files(extract_named_blocks(draft)), make_project_title(text, "write")
        )
        project_id = save_project(
            make_project_title(text, "write"),
            "write",
            text,
            draft,
            files,
            "",
            (active_model() or {}).get("name", ""),
        )
        context.user_data["last_answer"] = draft
        context.user_data["last_title"] = make_project_title(text, "write")
        await deliver_answer(chat, draft, "", project_id, files=files)
        return True

    if step == "website_prompt":
        context.user_data.pop("flow", None)
        status = await chat.send_message("🌐 در حال ساخت سایت...")
        try:
            site_html = await build_website(text)
        except Exception as exc:  # noqa: BLE001
            await status.edit_text(
                f"❌ ساخت سایت ناموفق بود: {exc}", reply_markup=back_kb()
            )
            return True
        await status.delete()
        project_id = save_project(
            make_project_title(text, "write"),
            "write",
            text,
            site_html,
            [{"filename": "index.html", "code": site_html}],
            "",
            (active_model() or {}).get("name", ""),
        )
        await chat.send_document(
            document=io.BytesIO(site_html.encode()),
            filename="index.html",
            caption=(
                "🌐 سایتت آماده است\n"
                "📱 فایل را باز کن تا سایت را ببینی؛ در پروژه‌های من هم ذخیره شد."
            ),
            reply_markup=project_detail_kb(project_id),
        )
        return True

    if step == "github_token":
        token = text.strip()
        if len(token) < 20:
            await chat.send_message(
                "⚠️ این شبیه توکن GitHub نیست؛ توکن کامل را بفرست.",
                reply_markup=InlineKeyboardMarkup(
                    [[btn("❌ انصراف", "features", "danger")]]
                ),
            )
            return True
        set_setting("github_token", encrypt_secret(token))
        context.user_data["flow"] = {"step": "github_repo"}
        await chat.send_message(
            "✅ توکن ذخیره شد.\n\nحالا اسم ریپازیتوری را به شکل "
            "username/repo بفرست؛ مثلاً: wpjydedvj/logix-ai-bot"
        )
        return True

    if step == "github_repo":
        repo = text.strip().strip("/")
        if "/" not in repo or " " in repo:
            await chat.send_message("⚠️ قالب درست این است: username/repo\nدوباره بفرست.")
            return True
        context.user_data.pop("flow", None)
        set_setting("github_repo", repo)
        await chat.send_message(
            f"🐙 GitHub متصل شد به {repo}\n"
            "حالا از جزئیات هر پروژه با دکمه «🐙 ارسال به GitHub» "
            "فایل‌هایش را مستقیم آنجا ذخیره کن.",
            reply_markup=features_kb(),
        )
        return True

    if step == "deploy_token":
        project_id = flow.get("project_id")
        context.user_data.pop("flow", None)
        project = get_project(project_id) if project_id else None
        status = await chat.send_message("🚀 در حال آماده‌سازی انتشار...")
        try:
            result = await deploy_prepare(project, text.strip())
        except Exception as exc:  # noqa: BLE001
            await status.edit_text(
                f"❌ آماده‌سازی انتشار ناموفق بود: {exc}",
                reply_markup=project_detail_kb(project_id),
            )
            return True
        await status.edit_text(result, reply_markup=project_detail_kb(project_id))
        return True

    if step == "web_search":
        context.user_data.pop("flow", None)
        await chat.send_message("🌐 در حال جستجو در اینترنت...")
        try:
            results = await web_search(text)
            pages = await asyncio.gather(
                *(fetch_page_text(r["url"]) for r in results[:3])
            )
            for result, page_text in zip(results, pages, strict=False):
                if page_text:
                    result["snippet"] = (result["snippet"] + "\n" + page_text)[:2200]
        except Exception as exc:  # noqa: BLE001
            await chat.send_message(
                f"❌ جستجو ناموفق بود: {exc}", reply_markup=back_kb()
            )
            return True
        if not results:
            await chat.send_message(
                "🔍 نتیجه‌ای پیدا نشد؛ سؤال را جور دیگری بپرس.",
                reply_markup=back_kb(),
            )
            return True
        sources = "\n\n".join(
            f"[{i}] {r['title']}\n{r['snippet']}\n{r['url']}"
            for i, r in enumerate(results, 1)
        )
        prompt = (
            f"سؤال کاربر: {text}\n\n"
            "نتایج جستجوی وب:\n"
            f"{sources}\n\n"
            "با تکیه بر همین نتایج به فارسی و دقیقاً با این قالب زیبا جواب بده:\n"
            "خط اول: ایموجی مناسب + عنوان کوتاه\n"
            "بعد: 📊 خلاصه یک‌دو خطی جواب\n"
            "بعد: 🔹 جزئیات به صورت فهرست شماره‌دار 1️⃣ 2️⃣ 3️⃣ و زیر هر مورد "
            "جزئیاتش با ایموجی جدا\n"
            "بعد: خط ━━━━━━━━━━━━━━\n"
            "بعد: ⚠️ نکته یا هشدار اگر لازم بود\n"
            "در پایان: 🔗 منابع و هر منبع در یک خط جدا به شکل 🌐 عنوان (آدرس کامل)\n"
            "از مارک‌داون استفاده نکن. اگر نتایج جواب قطعی نمی‌دهند، صادقانه بگو."
        )
        await process_ai_request(update, context, prompt, "chat", history_prompt=text)
        return True

    if step == "image_prompt":
        context.user_data.pop("flow", None)
        status = await chat.send_message("🎨 در حال ساخت عکس...")
        try:
            image = await generate_image(text)
        except Exception as exc:  # noqa: BLE001
            await status.edit_text(
                f"❌ ساخت عکس ناموفق بود.\n{exc}\n\n"
                "اگر سایتت مدل ساخت عکس دارد، نام دقیقش را از پنل مدیریت "
                "← «🎨 مدل ساخت عکس» تنظیم کن.",
                reply_markup=back_kb(),
            )
            return True
        await status.delete()
        await chat.send_photo(
            io.BytesIO(image),
            caption=f"🎨 {text[:900]}",
            reply_markup=back_kb(),
        )
        return True

    if step == "image_model":
        value = text.strip()
        if not value or len(value) > 200 or any(c.isspace() for c in value):
            await chat.send_message(
                "⚠️ نام مدل معتبر نیست؛ آن را دقیق و بدون فاصله بفرست:",
                reply_markup=InlineKeyboardMarkup(
                    [[btn("❌ انصراف", "admin", "danger")]]
                ),
            )
            return True
        set_setting("image_model", value)
        context.user_data.pop("flow", None)
        await chat.send_message(
            f"✅ مدل ساخت عکس شد: {value}\n\n" + admin_text(),
            reply_markup=admin_kb(),
        )
        return True

    if step == "project_edit":
        project_id = int(flow.get("project_id") or 0)
        project = get_project(project_id)
        context.user_data.pop("flow", None)
        if not project:
            await chat.send_message("⚠️ این پروژه پیدا نشد.", reply_markup=back_kb())
            return True
        prompt = (
            f"این پروژه قبلی کاربر است با عنوان «{project['title']}»:\n\n"
            f"درخواست اولیه:\n{project['prompt'][:3000]}\n\n"
            f"پاسخ و کد فعلی:\n{project['answer'][:30000]}\n\n"
            f"تغییر خواسته‌شده:\n{text}\n\n"
            "نسخه کامل و به‌روز پروژه را با همین تغییر تحویل بده؛ "
            "همه فایل‌ها را کامل بنویس، نه فقط بخش تغییرکرده را."
        )
        await process_ai_request(
            update,
            context,
            prompt,
            "write",
            project_title=project["title"],
            history_prompt=f"ویرایش پروژه «{project['title']}»: {text}",
            parent_project_id=project_id,
        )
        return True

    if step == "edit_field":
        model_id = int(flow.get("model_id") or 0)
        field = str(flow.get("field") or "")
        model = get_model(model_id)
        back_row = InlineKeyboardMarkup(
            [[btn("❌ انصراف", f"model:edit:{model_id}", "danger")]]
        )
        if not model or field not in EDIT_FIELD_INFO:
            context.user_data.pop("flow", None)
            await chat.send_message("⚠️ این مدل پیدا نشد.", reply_markup=models_kb())
            return True
        value = None
        error = ""
        if field == "name":
            value = text.strip()[:60]
            if not value:
                error = "اسم مدل نمی‌تواند خالی باشد؛ دوباره بفرست:"
        elif field == "model_id":
            value = text.strip()
            if not value or len(value) > 200 or any(c.isspace() for c in value):
                error = "نام مدل معتبر نیست؛ آن را دقیق و بدون فاصله بفرست:"
        elif field == "base_url":
            value = normalize_base_url(text)
            if "." not in value or (url_error := validate_base_url(value)):
                error = (
                    f"{url_error or 'آدرس API معتبر نیست.'}\n"
                    "مثال: https://api.example.com/v1\nدوباره بفرست:"
                )
        elif field == "api_key":
            value = text.strip()
            try:
                await update.effective_message.delete()
            except TelegramError:
                pass
            if len(value) < 8 or len(value) > 500 or any(c.isspace() for c in value):
                error = "کلید API معتبر به نظر نمی‌رسد؛ آن را دقیق و بدون فاصله بفرست:"
        elif field == "temperature":
            try:
                value = float(parse_number_text(text))
                if not 0 <= value <= 2:
                    raise ValueError
            except ValueError:
                error = "دما باید عددی بین ۰ تا ۲ باشد؛ مثال: ۰٫۳\nدوباره بفرست:"
        elif field == "max_tokens":
            try:
                value = int(float(parse_number_text(text)))
                if not 256 <= value <= 65536:
                    raise ValueError
            except ValueError:
                error = "حداکثر توکن باید عددی بین ۲۵۶ تا ۶۵۵۳۶ باشد؛ دوباره بفرست:"
        if error:
            await chat.send_message(f"⚠️ {error}", reply_markup=back_row)
            return True
        update_model_field(model_id, field, value)
        context.user_data.pop("flow", None)
        model = get_model(model_id)
        label = EDIT_FIELD_INFO[field][0]
        await chat.send_message(
            f"✅ {label} مدل «{model['name']}» تغییر کرد.\n"
            "برای اطمینان، دکمه «تست این مدل» را بزن.\n\n" + model_detail_text(model),
            reply_markup=model_detail_kb(model_id),
        )
        return True

    if step == "name":
        flow["name"] = text[:60]
        if flow.get("provider_key") == "custom":
            flow["step"] = "base_url"
            await chat.send_message(
                "۲) آدرس API سایت را بفرست (Base URL).\n"
                "مثال: https://api.example.com/v1",
                reply_markup=cancel_row,
            )
        else:
            flow["step"] = "api_key"
            await chat.send_message(
                "۲) کلید API خودت را بفرست.\n"
                "🔒 پیام حاوی کلید بلافاصله از چت پاک می‌شود و کلید فقط داخل ربات می‌ماند.",
                reply_markup=cancel_row,
            )
        return True

    if step == "base_url":
        url = normalize_base_url(text)
        if "." not in url or (error := validate_base_url(url)):
            await chat.send_message(
                f"⚠️ {error or 'آدرس API معتبر نیست.'}\n"
                "مثال: https://api.example.com/v1\nدوباره بفرست:",
                reply_markup=cancel_row,
            )
            return True
        flow["base_url"] = url
        flow["step"] = "api_key"
        await chat.send_message(
            "۳) کلید API خودت را بفرست.\n🔒 پیام حاوی کلید بلافاصله از چت پاک می‌شود.",
            reply_markup=cancel_row,
        )
        return True

    if step == "api_key":
        api_key = text.strip()
        if len(api_key) < 8 or len(api_key) > 500 or any(c.isspace() for c in api_key):
            try:
                await update.effective_message.delete()
            except TelegramError:
                pass
            await chat.send_message(
                "⚠️ کلید API معتبر به نظر نمی‌رسد؛ آن را دقیق و بدون فاصله بفرست:",
                reply_markup=cancel_row,
            )
            return True
        flow["api_key"] = api_key
        try:
            await update.effective_message.delete()
        except TelegramError:
            pass
        flow["step"] = "model_id"
        await chat.send_message(
            "🔑 کلید API دریافت و پیامش پاک شد.\n\n"
            "حالا نام دقیق مدل را بفرست (همان اسمی که سایت داده).\n"
            "مثال: gpt-4o-mini یا llama-3.3-70b-versatile",
            reply_markup=cancel_row,
        )
        return True

    if step == "model_id":
        model_name = text.strip()
        if (
            not model_name
            or len(model_name) > 200
            or any(c.isspace() for c in model_name)
        ):
            await chat.send_message(
                "⚠️ نام مدل معتبر نیست؛ آن را دقیق و بدون فاصله بفرست:",
                reply_markup=cancel_row,
            )
            return True
        flow["pending"] = {
            "name": flow["name"],
            "provider": flow["provider"],
            "base_url": normalize_base_url(flow["base_url"]),
            "api_key": flow["api_key"],
            "model_id": model_name,
        }
        flow["step"] = "testing"
        await finish_add_model(update, context)
        return True

    # مراحل testing / confirm_save با دکمه ادامه پیدا می‌کنند.
    await chat.send_message("⏳ لطفاً از دکمه‌های پیام قبلی استفاده کن.")
    return True


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update):
        return await deny(update)
    text = (update.effective_message.text or "").strip()
    if not text:
        return
    flow_step = (context.user_data.get("flow") or {}).get("step")
    if flow_step in ("github_token", "deploy_token"):
        try:
            await update.effective_message.delete()
        except TelegramError:
            pass
    if await handle_flow_text(update, context, text):
        return

    template_flow = context.user_data.get("template_flow")
    if template_flow:
        question = current_template_question(template_flow)
        if question and not question[3]:  # سؤال متن آزاد قالب
            if answer_template(template_flow, text):
                view_text, kb = template_summary_view(template_flow)
            else:
                view_text, kb = template_question_view(template_flow)
            await update.effective_message.reply_text(view_text, reply_markup=kb)
            return

    memory_match = re.match(
        r"^(?:یادت باشه|یاد بماند|به خاطر بسپار|یادداشت کن)[:،\s]*(.+)$",
        text,
        re.DOTALL,
    )
    if memory_match:
        note = memory_match.group(1).strip()
        if note:
            add_memory(note)
            await update.effective_message.reply_text(
                f"🧠 یادم ماند:\n{note}\n\n"
                "از دکمه «🧠 حافظه من» در منوی اصلی می‌توانی ببینیش یا حذفش کنی.",
                reply_markup=back_kb(),
            )
            return

    reminder = parse_reminder(text)
    if reminder:
        body, when = reminder
        add_reminder(body, when)
        await update.effective_message.reply_text(
            f"⏰ چشم، یادآوری ثبت شد:\n{body}\n📅 {reminder_when_text(when)}",
            reply_markup=back_kb(),
        )
        return
    if "یادم بنداز" in text or "یادآوری کن" in text:
        await update.effective_message.reply_text(
            "⏰ زمان یادآوری را نفهمیدم. این‌طوری بگو:\n"
            "«فردا ساعت ۹ یادم بنداز سرور را چک کنم»\n"
            "«۳۰ دقیقه دیگه یادم بنداز به علی زنگ بزنم»\n"
            "«امروز ساعت ۱۸ یادم بنداز بکاپ بگیرم»",
            reply_markup=back_kb(),
        )
        return

    mode = context.user_data.get("mode", "write")
    pre_test = ""
    # اگر کاربر کد فرستاده، قبل از ارسال به مدل خودمان تستش می‌کنیم.
    blocks = extract_code_blocks(text)
    looks_like_code = bool(blocks) or bool(
        re.search(
            r"^\s*(def |class |import |from \w+ import|function |const |let |var )",
            text,
            re.MULTILINE,
        )
    )
    if mode == "debug" or looks_like_code:
        if blocks:
            _ok, pre_test = await asyncio.to_thread(test_all_blocks, blocks)
        else:
            lang = (
                "python"
                if re.search(r"^\s*(def |class |import |from )", text, re.MULTILINE)
                else "text"
            )
            result = await asyncio.to_thread(test_code, lang, text)
            pre_test = "🧪 گزارش تست خودکار کد تو:\n" + result["report"]
        if mode != "debug" and looks_like_code:
            mode = "debug"

    await process_ai_request(update, context, text, mode, pre_test_report=pre_test)


# ============================================================
# دریافت فایل با هر فرمتی
# ============================================================
async def on_file(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update):
        return await deny(update)
    message = update.effective_message
    chat = update.effective_chat

    filename, file_id, file_size = "file", None, 0
    if message.document:
        filename = message.document.file_name or "file"
        file_id, file_size = message.document.file_id, message.document.file_size or 0
    elif message.photo:
        photo = message.photo[-1]
        filename, file_id, file_size = "photo.jpg", photo.file_id, photo.file_size or 0
    elif message.audio:
        filename = message.audio.file_name or "audio.mp3"
        file_id, file_size = message.audio.file_id, message.audio.file_size or 0
    elif message.voice:
        filename, file_id, file_size = (
            "voice.ogg",
            message.voice.file_id,
            message.voice.file_size or 0,
        )
    elif message.video:
        filename = message.video.file_name or "video.mp4"
        file_id, file_size = message.video.file_id, message.video.file_size or 0
    elif message.animation:
        filename = message.animation.file_name or "animation.gif"
        file_id, file_size = message.animation.file_id, message.animation.file_size or 0
    elif message.sticker:
        filename = "sticker.webp"
        file_id, file_size = message.sticker.file_id, message.sticker.file_size or 0

    if not file_id:
        await message.reply_text(
            "⚠️ این نوع پیام پشتیبانی نمی‌شود؛ فایل را به صورت سند بفرست."
        )
        return
    if file_size > MAX_FILE_SIZE:
        await message.reply_text(
            f"⚠️ حجم فایل {human_size(file_size)} است و ربات‌های تلگرام حداکثر "
            "۲۰ مگابایت را دانلود می‌کنند. فایل کوچک‌تری بفرست."
        )
        return

    caption = (message.caption or "").strip()
    status = await chat.send_message(
        f"📎 فایل «{filename}» دریافت شد؛ در حال خواندن..."
    )
    try:
        tg_file = await context.bot.get_file(file_id)
        data = bytes(await tg_file.download_as_bytearray())
    except TelegramError as exc:
        await status.edit_text(f"❌ دانلود فایل ناموفق بود: {exc}")
        return

    awaiting_backup = (context.user_data.get("flow") or {}).get(
        "step"
    ) == "awaiting_backup"
    if awaiting_backup and not data.startswith(b"SQLite format 3"):
        await status.edit_text(
            "⚠️ این فایل بکاپ معتبر LOGIX AI نیست.\n"
            "فایل بکاپ درست را که از ربات گرفتی (پسوند .db) دوباره بفرست، "
            "یا از دکمه انصراف برگرد.",
            reply_markup=InlineKeyboardMarkup([[btn("❌ انصراف", "admin", "danger")]]),
        )
        return
    if awaiting_backup or filename.lower().endswith((".db", ".sqlite", ".sqlite3")):
        context.user_data.pop("flow", None)
        context.user_data["pending_restore"] = data
        await status.edit_text(
            "💾 این فایل شبیه بکاپ دیتابیس LOGIX AI است.\n\n"
            "اگر بازگردانی کنی، مدل‌ها و پروژه‌های فعلی با محتوای این بکاپ "
            "جایگزین می‌شوند. ادامه بدهم؟",
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        btn(
                            "✅ بله، بازگردانی کن", "backup:restore_confirm", "success"
                        ),
                        btn("❌ نه، لغو کن", "backup:restore_cancel", "danger"),
                    ]
                ]
            ),
        )
        return

    if len(data) > MAX_FILE_SIZE:
        await status.edit_text("⚠️ حجم فایل بیش از حد مجاز است.")
        return
    kind, extracted = await asyncio.to_thread(extract_file_content, filename, data)
    # فایل صوتی/ویس: اگر مدل فعال Whisper داشته باشد، متن صدا استخراج می‌شود.
    if Path(filename).suffix.lower() in (
        ".ogg",
        ".oga",
        ".mp3",
        ".wav",
        ".m4a",
        ".flac",
    ):
        model = active_model()
        if model:
            transcript = await transcribe_audio(model, filename, data)
            if transcript:
                kind, extracted = "text", f"متن تبدیل‌شده از صدا:\n{transcript}"
    try:
        await status.delete()
    except TelegramError:
        pass

    mode = context.user_data.get("mode", "file")
    if mode not in ("debug", "file", "write", "chat"):
        mode = "file"

    if kind == "image":
        mime = mimetypes.guess_type(filename)[0] or "image/jpeg"
        data_uri = f"data:{mime};base64," + base64.b64encode(data).decode()
        prompt = caption or (
            "این عکس را دقیق بررسی کن. اگر داخلش کد، خطا یا متن هست، "
            "آن را بخوان، باگش را پیدا کن و راه‌حل یا کد اصلاح‌شده بده."
        )
        await process_ai_request(update, context, prompt, mode, image_data_uri=data_uri)
        return

    pre_test = ""
    lang = guess_code_lang(filename)
    if lang and extracted.strip():
        result = await asyncio.to_thread(test_code, lang, extracted)
        pre_test = f"🧪 گزارش تست خودکار فایل «{filename}»:\n{result['report']}"
        if mode == "file":
            mode = "debug"

    content = extracted[:MAX_TEXT_CHARS]
    truncated = (
        "\n[متن فایل طولانی بود و ادامه‌اش بریده شد]"
        if len(extracted) > MAX_TEXT_CHARS
        else ""
    )
    sha = hashlib.sha256(data).hexdigest()[:16]
    instruction = caption or (
        "این فایل را تحلیل کن؛ اگر کد است باگ‌هایش را پیدا کن و نسخه کامل اصلاح‌شده بده، "
        "اگر سند است خلاصه و نکات مهمش را بگو."
    )
    prompt = (
        f"{instruction}\n\n"
        f"مشخصات فایل: نام={filename} | حجم={human_size(len(data))} | "
        f"نوع محتوا={kind} | SHA256={sha}...\n\n"
        f"محتوای فایل:\n```\n{content}\n```{truncated}"
    )
    await process_ai_request(update, context, prompt, mode, pre_test_report=pre_test)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.exception("Unhandled error", exc_info=context.error)


async def post_init(app: Application) -> None:
    """نام و توضیح ربات را خودکار LOGIX AI می‌کند."""
    try:
        await app.bot.set_my_name(BOT_NAME)
        await app.bot.set_my_short_description(BOT_BIO)
        await app.bot.set_my_description(BOT_DESCRIPTION)
        await app.bot.set_my_commands([])
    except TelegramError as exc:
        logger.warning("Could not set bot profile: %s", exc)
    asyncio.create_task(reminder_loop(app.bot))
    asyncio.create_task(watchdog_loop(app.bot))
    asyncio.create_task(auto_backup_loop(app.bot))
    logger.info("LOGIX AI is running. Admin ID: %s", ADMIN_ID)


def build_app() -> Application:
    request_kwargs = {"httpx_kwargs": {"trust_env": False}}
    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .concurrent_updates(True)
        .request(
            HTTPXRequest(
                read_timeout=30,
                write_timeout=30,
                media_write_timeout=60,
                **request_kwargs,
            )
        )
        .get_updates_request(HTTPXRequest(read_timeout=40, **request_kwargs))
        .post_init(post_init)
        .build()
    )

    async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not is_admin(update):
            return await deny(update)
        await update.effective_message.reply_text(admin_text(), reply_markup=admin_kb())

    app.add_handler(CommandHandler(["start", "menu"], start))
    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.add_handler(
        MessageHandler(
            filters.Document.ALL
            | filters.PHOTO
            | filters.AUDIO
            | filters.VOICE
            | filters.VIDEO
            | filters.ANIMATION
            | filters.Sticker.ALL,
            on_file,
        )
    )
    app.add_error_handler(on_error)
    return app


def main() -> None:
    if not re.fullmatch(r"\d+:[A-Za-z0-9_-]{30,}", BOT_TOKEN or ""):
        print("❌ اول توکن ربات را در خط BOT_TOKEN بالای فایل main.py بگذار.")
        sys.exit(1)
    if not ADMIN_ID:
        print("❌ اول آیدی عددی خودت را در خط ADMIN_ID بالای فایل main.py بگذار.")
        sys.exit(1)
    init_db()
    print("🤖 LOGIX AI در حال روشن شدن است...")
    build_app().run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
