"""
LOGIX AI - ربات تلگرامی شخصی کدنویسی
فقط دو مورد زیر را ویرایش کن: توکن ربات و آیدی عددی خودت.
"""

from __future__ import annotations

import ast
import asyncio
import base64
import hashlib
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
from datetime import datetime
from pathlib import Path
from typing import ClassVar
from urllib.parse import urlparse
from xml.etree import ElementTree

import httpx
from cryptography.fernet import Fernet, InvalidToken
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputProfilePhotoStatic,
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
    "🧩 ۱۴ قالب آماده ساخت ربات تلگرامی\n"
    "📁 ذخیره پروژه‌ها با نسخه‌بندی\n"
    "📎 تحلیل همه فرمت‌های فایل و عکس\n"
    "⚡ پاسخ زنده و مدل جایگزین خودکار\n"
    "👑 پنل مدیریت مدل‌های هوش مصنوعی\n"
    "🔒 امن و شخصی؛ فقط برای مالک ربات\n"
    "━━━━━━━━━━━━━━\n"
    "👇 برای شروع، دکمه شروع را بزن"
)


# عکس پروفایل ربات (داخل خود فایل جاسازی شده تا فایل اضافه‌ای لازم نباشد)
PROFILE_PHOTO_ID = "8725347d7672a8e5"
PROFILE_PHOTO_B64 = (
    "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"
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


def _get_fernet() -> Fernet:
    global _fernet
    if _fernet is not None:
        return _fernet
    env_key = os.getenv("SECRET_KEY", "").strip()
    if env_key:
        key = base64.urlsafe_b64encode(hashlib.sha256(env_key.encode()).digest())
    elif SECRET_KEY_PATH.exists():
        key = SECRET_KEY_PATH.read_bytes().strip()
    else:
        key = Fernet.generate_key()
        SECRET_KEY_PATH.write_bytes(key)
        try:
            SECRET_KEY_PATH.chmod(0o600)
        except OSError:
            pass
    _fernet = Fernet(key)
    return _fernet


def encrypt_secret(value: str) -> str:
    if not value or value.startswith("enc:v1:"):
        return value
    return "enc:v1:" + _get_fernet().encrypt(value.encode()).decode()


def decrypt_secret(value: str) -> str:
    if not value or not value.startswith("enc:v1:"):
        return value or ""
    try:
        return _get_fernet().decrypt(value[7:].encode()).decode()
    except (InvalidToken, ValueError):
        logger.warning("رمزگشایی یک کلید API ناموفق بود؛ کلید رمزنگاری عوض شده است.")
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
        # کلیدهای API قدیمی که متن ساده بودند رمزنگاری می‌شوند
        for row in conn.execute(
            "SELECT id, api_key FROM models WHERE api_key NOT LIKE 'enc:v1:%'"
        ).fetchall():
            conn.execute(
                "UPDATE models SET api_key = ? WHERE id = ?",
                (encrypt_secret(row[1]), row[0]),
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


def load_history(user_id: int, limit: int = 12) -> list[dict]:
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
            " COALESCE(SUM(completion_tokens),0) AS ct FROM usage_log"
        ).fetchone()
        today_row = conn.execute(
            "SELECT COUNT(*) AS req, COALESCE(SUM(total_tokens),0) AS tokens"
            " FROM usage_log WHERE created_at LIKE ?",
            (today + "%",),
        ).fetchone()
        per_model = conn.execute(
            "SELECT model_name, model_code, COUNT(*) AS req,"
            " COALESCE(SUM(success),0) AS ok,"
            " COALESCE(SUM(total_tokens),0) AS tokens,"
            " MAX(created_at) AS last_used FROM usage_log"
            " GROUP BY model_name, model_code ORDER BY req DESC"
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
                btn("🤖 مدل‌های من", "models", "primary"),
                btn("👑 پنل مدیریت", "admin", "success"),
            ],
            [
                btn("📁 پروژه‌های من", "projects", "success"),
                btn("📊 آمار مصرف", "stats", "primary"),
            ],
            [btn("🧩 قالب‌های آماده ربات", "templates", "success")],
            [
                btn("🧹 پاک‌کردن حافظه", "clear", "danger"),
                btn("ℹ️ راهنما", "help", "primary"),
            ],
        ]
    )


def back_kb(target: str = "menu", label: str = "🏠 منوی اصلی") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[btn(label, target, "primary")]])


def cancel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[btn("❌ لغو درخواست", "cancel", "danger")]])


def welcome_text() -> str:
    model = active_model()
    if model:
        model_line = f"🤖 مدل فعال: {model['name']} ({model['model_id']})"
        status_line = "🟢 وضعیت: آماده کدنویسی"
    else:
        model_line = "⚠️ هنوز مدلی اضافه نشده است"
        status_line = "🟡 وضعیت: از پنل مدیریت اولین مدل را اضافه کن"
    return (
        "✨🤖 LOGIX AI 🤖✨\n"
        "━━━━━━━━━━━━━━━━\n"
        "👋 سلام عرفان، خوش آمدی!\n\n"
        "🧠 من دستیار شخصی کدنویسی تو هستم؛\n"
        "ایده‌ات را به زبان ساده بگو، کد کاملش را می‌نویسم،\n"
        "تستش می‌کنم و آماده تحویل می‌دهم.\n\n"
        "💻 نوشتن کد   •   🐞 تست و رفع باگ\n"
        "💬 چت کدنویسی   •   📎 تحلیل هر فایل\n"
        "━━━━━━━━━━━━━━━━\n"
        f"{model_line}\n"
        f"{status_line}\n\n"
        "👇 از دکمه‌های زیر شروع کن"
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


async def call_ai(
    model,
    messages: list[dict],
    max_tokens: int | None = None,
    usage_out: dict | None = None,
) -> str:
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
            async with httpx.AsyncClient(
                timeout=AI_TIMEOUT, trust_env=False, follow_redirects=True
            ) as client:
                resp = await client.post(url, json=payload, headers=ai_headers(model))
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
                await asyncio.sleep(2 * (attempt + 1))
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
            async with (
                httpx.AsyncClient(
                    timeout=httpx.Timeout(AI_TIMEOUT, connect=15),
                    trust_env=False,
                    follow_redirects=True,
                ) as client,
                client.stream("POST", url, json=payload, headers=headers) as resp,
            ):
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
THINKING_ICONS = ["🧠", "💭", "✨", "🔮", "💡", "🧠", "✨", "💭"]
THINKING_BARS = [
    "🟦⬜⬜⬜⬜⬜⬜⬜⬜⬜",
    "🟪🟦⬜⬜⬜⬜⬜⬜⬜⬜",
    "⬜🟪🟦⬜⬜⬜⬜⬜⬜⬜",
    "⬜⬜🟪🟦⬜⬜⬜⬜⬜⬜",
    "⬜⬜⬜🟪🟦⬜⬜⬜⬜⬜",
    "⬜⬜⬜⬜🟪🟦⬜⬜⬜⬜",
    "⬜⬜⬜⬜⬜🟪🟦⬜⬜⬜",
    "⬜⬜⬜⬜⬜⬜🟪🟦⬜⬜",
    "⬜⬜⬜⬜⬜⬜⬜🟪🟦⬜",
    "⬜⬜⬜⬜⬜⬜⬜⬜🟪🟦",
    "🟦⬜⬜⬜⬜⬜⬜⬜⬜🟪",
    "🟪🟦⬜⬜⬜⬜⬜⬜⬜⬜",
]


def fa_digits(value) -> str:
    """عددها را فارسی نشان می‌دهد."""
    return str(value).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


def thinking_frame(frame: int, phase: str, elapsed: int) -> str:
    """یک فریم از متن انیمیشنی زیبای «در حال فکر کردن»."""
    icon = THINKING_ICONS[frame % len(THINKING_ICONS)]
    bar = THINKING_BARS[frame % len(THINKING_BARS)]
    dots = "●" * (1 + frame % 3) + "○" * (2 - frame % 3)
    return (
        f"{icon} ✨ LOGIX AI در حال فکر کردن {dots}\n"
        "━━━━━━━━━━━━━━\n"
        f"{bar}\n"
        f"▸ {phase}\n"
        f"⏱ {fa_digits(elapsed)} ثانیه"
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
        await asyncio.sleep(1.2)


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
    explanation = CODE_BLOCK_RE.sub("📄 کد در فایل زیر ارسال شد.", answer).strip()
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
    return (
        "👑 پنل مدیریت LOGIX AI\n"
        "━━━━━━━━━━━━━━\n"
        f"🤖 مدل فعال: {model['name'] if model else '—'}\n"
        f"📦 تعداد مدل‌ها: {len(models)} | 📁 پروژه‌ها: {len(list_projects(1000))}\n"
        f"💬 درخواست‌های انجام‌شده: {get_stat('total_requests')}\n"
        f"💾 حجم دیتابیس: {db_size} | آخرین بکاپ: {get_setting('last_backup') or '—'}\n"
        f"⏱ مدت روشن بودن ربات: {uptime_min} دقیقه\n\n"
        "از دکمه‌های زیر مدل‌های خودت را اضافه، تست یا حذف کن 👇"
    )


def admin_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                btn("➕ افزودن مدل جدید", "model:add", "success"),
                btn("📋 لیست مدل‌ها", "models", "primary"),
            ],
            [
                btn("🧪 تست مدل فعال", "model:test_active", "primary"),
                btn("🗑 حذف مدل", "model:delete_list", "danger"),
            ],
            [
                btn("📊 آمار مصرف مدل‌ها", "stats", "success"),
                btn("📁 پروژه‌های من", "projects", "primary"),
            ],
            [btn("💾 گرفتن بکاپ دیتابیس", "backup", "success")],
            [btn("🏠 منوی اصلی", "menu", "primary")],
        ]
    )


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
        f"🔑 کلید API: {mask_key(model['api_key'])}\n"
        f"🌡️ دمای پاسخ: {model_temperature(model):g} | "
        f"🔢 حداکثر توکن پاسخ: {model_max_tokens(model)}\n"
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


def stats_text() -> str:
    summary = usage_summary()
    total, today = summary["total"], summary["today"]
    lines = [
        "📊 آمار مصرف مدل‌ها",
        "━━━━━━━━━━━━━━",
        (
            f"💬 کل درخواست‌ها: {fmt_number(total['req'])}"
            f" (موفق: {fmt_number(total['ok'])}، ناموفق: {fmt_number(total['req'] - total['ok'])})"
        ),
        (
            f"🔢 کل توکن‌ها: {fmt_number(total['tokens'])}"
            f" (ورودی: {fmt_number(total['pt'])}، خروجی: {fmt_number(total['ct'])})"
        ),
        (
            f"📅 امروز: {fmt_number(today['req'])} درخواست،"
            f" {fmt_number(today['tokens'])} توکن"
        ),
        "",
    ]
    if summary["per_model"]:
        lines.append("🤖 مصرف هر مدل:")
        for row in summary["per_model"]:
            tokens = (
                f"{fmt_number(row['tokens'])} توکن"
                if row["tokens"]
                else "توکن ثبت نشده"
            )
            lines.append(
                f"• {row['model_name']} ({row['model_code']}):"
                f" {fmt_number(row['req'])} درخواست، {tokens}"
                f" | آخرین استفاده: {row['last_used'] or '—'}"
            )
    else:
        lines.append("هنوز درخواستی ثبت نشده است؛ آمار از این نسخه به بعد ثبت می‌شود.")
    lines.append(
        "\nℹ️ بعضی سرویس‌ها تعداد توکن را گزارش نمی‌کنند؛"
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
        "- کیفیت حرفه‌ای: پیام خوش‌آمد زیبا، دکمه بازگشت در همه صفحه‌ها، "
        "صفحه‌بندی لیست‌های طولانی، تأیید قبل از حذف، جلوگیری از اسپم و کلیک "
        "پشت سر هم، ذخیره کاربران و پیام همگانی مدیر، آمار کلی در پنل مدیریت، "
        "لاگ خطاها و هندلر خطای سراسری.\n"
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
    "🧩 قالب‌های آماده: فروشگاهی، مدیریت گروه، دانلودر، کانال، پشتیبانی، "
    "قیمت ارز، چت هوش مصنوعی، بازی و مسابقه، یادآوری، خبر، قرعه‌کشی، آموزشی، "
    "زیرمجموعه‌گیری و آب‌وهوا؛ چند سؤال دکمه‌ای جواب بده و پروژه کامل را تحویل بگیر.\n\n"
    "❌ هنگام فکر کردن ربات، با دکمه قرمز می‌توانی درخواست را لغو کنی."
)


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
                    "برای بازگردانی، همین فایل را برای ربات بفرست."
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

    if filename.lower().endswith((".db", ".sqlite", ".sqlite3")):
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
        # عکس پروفایل فقط وقتی عوض شده باشد تنظیم می‌شود
        if get_setting("profile_photo_id") != PROFILE_PHOTO_ID:
            await app.bot.set_my_profile_photo(
                InputProfilePhotoStatic(base64.b64decode(PROFILE_PHOTO_B64))
            )
            set_setting("profile_photo_id", PROFILE_PHOTO_ID)
    except TelegramError as exc:
        logger.warning("Could not set bot profile: %s", exc)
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
