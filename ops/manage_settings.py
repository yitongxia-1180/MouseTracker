import sqlite3
import os
import json
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')


def get_setting(key: str, default=None):
    """Return the value for a settings key, or default if not found."""
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("SELECT value FROM settings WHERE key = ?", (key,))
        row = cursor.fetchone()
        conn.close()
        if row is None:
            return default
        return row[0]
    except Exception:
        return default


def set_setting(key: str, value) -> dict:
    """Upsert a setting. Value is stored as string; pass JSON-encoded strings for complex types."""
    if not isinstance(value, str):
        value = str(value)
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO settings(key, value, updated_at) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (key, value, datetime.now().isoformat())
        )
        conn.commit()
        conn.close()
        return {"success": True, "message": f"设置已保存：{key}"}
    except Exception as e:
        return {"success": False, "message": f"保存设置失败：{e}"}


def get_setting_int(key: str, default: int = 0) -> int:
    val = get_setting(key)
    try:
        return int(val) if val is not None else default
    except (ValueError, TypeError):
        return default


def get_setting_json(key: str, default=None):
    """Get a setting stored as JSON. Returns parsed object or default."""
    val = get_setting(key)
    if val is None:
        return default if default is not None else []
    try:
        return json.loads(val)
    except (json.JSONDecodeError, TypeError):
        return default if default is not None else []


def set_setting_json(key: str, obj) -> dict:
    """Store a Python object as JSON in settings."""
    try:
        return set_setting(key, json.dumps(obj, ensure_ascii=False))
    except (TypeError, ValueError) as e:
        return {"success": False, "message": f"JSON 序列化失败：{e}"}


def push_autocomplete(key: str, value: str, max_items: int = 5) -> None:
    """Add value to an autocomplete list, keeping only the last max_items unique entries."""
    if not value or not value.strip():
        return
    value = value.strip()
    current = get_setting_json(key, [])
    if not isinstance(current, list):
        current = []
    # Remove duplicates (keep most recent), then prepend
    current = [v for v in current if v != value]
    current.insert(0, value)
    current = current[:max_items]
    set_setting_json(key, current)
